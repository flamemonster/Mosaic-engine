"""
rig_ui.py — Rig Editor: pose + keyframe object-based skeletal animation.

This is a NON-MODAL bottom-dock panel (like the Console, not a
full-screen modal like the Script/Animation editors) — deliberately, so
you can keep selecting and dragging bones in the viewport WHILE this
panel stays open, exactly like posing a rig in Roblox Studio's animation
editor.

Workflow:
  1. Select several objects that make up your character/machine.
  2. Ctrl+G to group them (these become the "bones").
  3. Select the Group, press F7 — opens this panel (auto-adds a
     RigAnimator component to the Group if it doesn't have one yet).
  4. Pose the bones by selecting/dragging/rotating/resizing them in the
     viewport as usual (Select/Move/Rotate/Resize tools all work here).
  5. Click "+ Keyframe" to capture that pose at the current time.
  6. Drag the timeline playhead, pose again, keyframe again.
  7. Trigger it from a script:
         self.get_component("RigAnimator").play("clip_name")
"""

import pygame
from ui import InputField
from rig_clip_assets import RigClipAssetManager

TRACK_BG = (16, 16, 20)
TEXT     = (210, 210, 220)
TEXT_DIM = (130, 130, 150)
ACCENT   = (0, 120, 212)


class RigEditorPanel:
    def __init__(self):
        self.visible = False
        self.group_obj = None      # the Group being edited
        self.comp = None           # its RigAnimatorComponent
        self.font = None
        self.small_font = None
        self._rect = None

        self.current_time = 0.0
        self.is_previewing = False
        self._rects = {}   # hit-test rects, rebuilt every draw()

        # Rename field for the active clip
        self._name_field = InputField((0, 0, 10, 10), "")
        self._name_field_clip = None   # which clip name it currently mirrors

        # Optional console log callback — set by the engine (self.console.log)
        # so this panel can surface warnings (e.g. a failed rename) instead
        # of failing silently.
        self._log = None

        # OFF by default: +Keyframe only records position/rotation, so
        # resizing a bone with the Resize tool afterward is never
        # silently reverted by this clip playing back. Turn it ON only
        # when you deliberately want this clip to also animate SIZE
        # (e.g. a "grow" effect) — then +Keyframe also bakes in the
        # bone's current width/height.
        self.key_scale = False

        # Reusable Rig Clip assets (save this rig's clip to disk / apply
        # a previously-saved one to this rig) — see rig_clip_assets.py.
        self.clip_assets = RigClipAssetManager()
        self._clip_asset_picker_open = False

    # ── Open / close ─────────────────────────────────────────────────────────

    def open(self, group_obj, world):
        comp = group_obj.components.get_by_type("RigAnimator")
        if comp is None:
            comp = group_obj.components.add_new("RigAnimator")
        self.group_obj = group_obj
        self.comp = comp
        self.visible = True
        self.current_time = 0.0
        self.is_previewing = False
        # Opening an empty rig should leave the user ready to animate, not
        # staring at a blank panel and needing to discover several setup
        # steps. The initial pose is captured as frame zero immediately.
        if not comp.rig.clips:
            self.new_clip(world)
            self.add_keyframe(world)
        # Give clips made by older versions (which inferred their duration
        # solely from keys) a practical first second of timeline too.
        for clip in comp.rig.clips.values():
            if clip.duration <= 0.011:
                clip.set_duration(1.0)
        if comp.rig.clips and comp.rig.current_clip is None:
            comp.rig.current_clip = next(iter(comp.rig.clips))
        self._name_field_clip = None

    def close(self):
        self.visible = False
        self.is_previewing = False
        self._name_field.focused = False

    @property
    def active_clip(self):
        if not self.comp:
            return None
        return self.comp.rig.clips.get(self.comp.rig.current_clip)

    def is_text_editing(self):
        """True while the clip-rename field has keyboard focus — the
        engine uses this to stop F-key/Ctrl shortcuts from firing while
        you're typing a name."""
        return self.visible and self._name_field.focused

    # ── Frame update (called every engine frame while visible) ────────────────

    def update(self, dt, world):
        if not self.visible or not self.is_previewing:
            return
        clip = self.active_clip
        if not clip:
            self.is_previewing = False
            return
        self.current_time += dt
        if self.current_time > clip.duration:
            if clip.loop:
                self.current_time = 0.0
            else:
                self.current_time = clip.duration
                self.is_previewing = False
        self.comp.rig.apply_pose(self.current_time, self.group_obj, world)

    def notify_manual_pose_edit(self):
        """Called by the engine the instant the user starts dragging /
        rotating / resizing something in the viewport. Preview playback
        would otherwise fight that drag (overwriting it every frame), so
        posing always takes priority — starting a manual edit auto-pauses
        preview."""
        if self.is_previewing:
            self.is_previewing = False

    # ── Actions ──────────────────────────────────────────────────────────────

    def _bone_names(self):
        return list(self.group_obj.children) if self.group_obj else []

    def add_keyframe(self, world):
        """Capture EVERY bone's current pose (position relative to the
        group's origin, rotation, AND size) into the active clip at
        current_time. Use the Resize tool before keyframing if you want
        this pose to include a scale change."""
        if not self.comp:
            return
        if self.comp.rig.current_clip is None:
            self.new_clip(world)
        clip = self.active_clip
        if not clip or not self.group_obj:
            return
        self._capture_bones(world, self._bone_names())

    def _capture_bones(self, world, bone_names):
        """Capture named rig members at the current frame. Position and
        rotation are always keyframed; width/height are ONLY keyframed
        when self.key_scale is on (see __init__) — otherwise a bone you
        resize later, outside the rig editor, would get silently
        snapped back to its captured size the next time this clip plays
        or previews, which looked like the resize just "didn't take.\""""
        clip = self.active_clip
        if not clip or not self.group_obj:
            return
        by_name = {o.name: o for o in world.objects}
        gx, gy = self.group_obj.x, self.group_obj.y
        for bone_name in bone_names:
            bone = by_name.get(bone_name)
            if bone is None:
                continue
            w = bone.width if self.key_scale else None
            h = bone.height if self.key_scale else None
            clip.add_keyframe(bone_name, self.current_time,
                              bone.x - gx, bone.y - gy, bone.rotation,
                              width=w, height=h)

    def add_selected_keyframe(self, world):
        """Key just the selected bone, leaving every other track untouched."""
        selected = getattr(world, "selected", None)
        if selected and selected.name in self._bone_names():
            if self.comp.rig.current_clip is None:
                self.new_clip(world)
            self._capture_bones(world, [selected.name])
            return True
        return False

    def delete_keyframe_at_time(self):
        clip = self.active_clip
        if not clip:
            return
        for bone_name in list(clip.tracks.keys()):
            clip.remove_keyframe(bone_name, self.current_time)

    def new_clip(self, world):
        from rig_animation import RigClip
        name = self._unique_clip_name("clip")
        clip = RigClip(name=name, duration=1.0)
        self.comp.rig.add_clip(clip)
        self.comp.rig.current_clip = name
        self.current_time = 0.0

    def delete_clip(self):
        if self.comp and self.comp.rig.current_clip:
            self.comp.rig.remove_clip(self.comp.rig.current_clip)
            remaining = list(self.comp.rig.clips.keys())
            self.comp.rig.current_clip = remaining[0] if remaining else None
            self.current_time = 0.0

    def rename_active_clip(self, new_name):
        clip = self.active_clip
        new_name = (new_name or "").strip()
        if not clip or not new_name or new_name == clip.name:
            return
        if new_name in self.comp.rig.clips:
            if self._log:
                self._log(f"A clip named '{new_name}' already exists on this "
                         f"rig — rename to '{clip.name}' kept instead.", "warn")
            return
        old_name = clip.name
        del self.comp.rig.clips[old_name]
        clip.name = new_name
        self.comp.rig.clips[new_name] = clip
        self.comp.rig.current_clip = new_name

    def change_fps(self, delta):
        clip = self.active_clip
        if clip:
            clip.fps = max(1, min(120, clip.fps + delta))

    def change_duration(self, delta):
        clip = self.active_clip
        if clip:
            # One-second steps are large enough to be useful but preserve
            # all existing poses when the clip already extends further.
            clip.set_duration(max(0.1, clip.duration + delta))
            self.current_time = min(self.current_time, clip.duration)

    def _unique_clip_name(self, base):
        existing = set(self.comp.rig.clips.keys())
        if base not in existing:
            return base
        n = 2
        while f"{base}{n}" in existing:
            n += 1
        return f"{base}{n}"

    # ── Draw ─────────────────────────────────────────────────────────────────

    def draw(self, surface, dock_rect):
        if not self.visible:
            return
        if not self.font:
            self.font = pygame.font.SysFont("Segoe UI", 12)
            self.small_font = pygame.font.SysFont("Segoe UI", 11)

        self._rect = dock_rect
        pygame.draw.rect(surface, (22, 20, 28), dock_rect)
        pygame.draw.line(surface, (150, 110, 255), (dock_rect.left, dock_rect.top),
                         (dock_rect.right, dock_rect.top), 2)

        mx, my = pygame.mouse.get_pos()
        gname = self.group_obj.name if self.group_obj else "?"
        bones = self._bone_names()
        title = self.font.render(
            f"🦴 Rig Editor — {gname}  ({len(bones)} bone{'s' if len(bones)!=1 else ''})",
            True, (200, 180, 255))
        surface.blit(title, (dock_rect.x + 8, dock_rect.y + 5))

        close_r = pygame.Rect(dock_rect.right - 26, dock_rect.y + 4, 20, 20)
        pygame.draw.rect(surface, (180, 60, 60) if close_r.collidepoint(mx, my) else (80, 40, 40),
                         close_r, border_radius=3)
        xl = self.font.render("✕", True, (255, 255, 255))
        surface.blit(xl, (close_r.centerx - xl.get_width() // 2, close_r.centery - xl.get_height() // 2))
        self._rects['close'] = close_r

        row_y = dock_rect.y + 26
        self._draw_clip_row(surface, dock_rect, row_y, mx, my)

        row2_y = row_y + 26
        self._draw_name_fps_row(surface, dock_rect, row2_y, mx, my)

        tl_y = row2_y + 28
        self._draw_timeline(surface, dock_rect, tl_y, mx, my)

        btn_y = tl_y + 30
        self._draw_action_buttons(surface, dock_rect, btn_y, mx, my)

    def _draw_clip_row(self, surface, dock_rect, y, mx, my):
        x = dock_rect.x + 8
        clips = list(self.comp.rig.clips.keys()) if self.comp else []
        lbl = self.small_font.render("Clip:", True, TEXT_DIM)
        surface.blit(lbl, (x, y + 4))
        x += 36

        self._rects['clip_items'] = {}
        for name in clips:
            w = self.font.size(name)[0] + 16
            r = pygame.Rect(x, y, w, 22)
            active = (name == self.comp.rig.current_clip)
            bg = ACCENT if active else ((60, 60, 80) if r.collidepoint(mx, my) else (40, 40, 55))
            pygame.draw.rect(surface, bg, r, border_radius=4)
            cl = self.font.render(name, True, (255, 255, 255) if active else TEXT)
            surface.blit(cl, (r.centerx - cl.get_width() // 2, r.centery - cl.get_height() // 2))
            self._rects['clip_items'][name] = r
            x += w + 4

        new_r = pygame.Rect(x, y, 60, 22)
        pygame.draw.rect(surface, (40, 110, 40) if new_r.collidepoint(mx, my) else (30, 80, 30),
                         new_r, border_radius=4)
        nl = self.small_font.render("+ New", True, (150, 255, 150))
        surface.blit(nl, (new_r.centerx - nl.get_width() // 2, new_r.centery - nl.get_height() // 2))
        self._rects['new_clip'] = new_r
        x += 64

        self._rects.pop('del_clip', None)
        self._rects.pop('loop_toggle', None)
        if self.comp and self.comp.rig.current_clip:
            del_r = pygame.Rect(x, y, 60, 22)
            pygame.draw.rect(surface, (110, 40, 40) if del_r.collidepoint(mx, my) else (80, 30, 30),
                             del_r, border_radius=4)
            dl = self.small_font.render("✕ Del", True, (255, 150, 150))
            surface.blit(dl, (del_r.centerx - dl.get_width() // 2, del_r.centery - dl.get_height() // 2))
            self._rects['del_clip'] = del_r
            x += 64

            clip = self.active_clip
            loop_r = pygame.Rect(x, y, 66, 22)
            lc = (30, 90, 30) if clip.loop else (60, 60, 60)
            pygame.draw.rect(surface, lc, loop_r, border_radius=4)
            ll = self.small_font.render("⟳ Loop" if clip.loop else "→ Once", True, TEXT)
            surface.blit(ll, (loop_r.centerx - ll.get_width() // 2, loop_r.centery - ll.get_height() // 2))
            self._rects['loop_toggle'] = loop_r
            x += 70

            if self.is_previewing:
                pv = self.small_font.render("● PREVIEWING", True, (255, 120, 120))
                surface.blit(pv, (x, y + 4))

    def _draw_name_fps_row(self, surface, dock_rect, y, mx, my):
        self._rects.pop('name_field', None)
        self._rects.pop('fps_minus', None)
        self._rects.pop('fps_plus', None)
        self._rects.pop('duration_minus', None)
        self._rects.pop('duration_plus', None)
        clip = self.active_clip
        if not clip:
            return
        x = dock_rect.x + 8
        lbl = self.small_font.render("Name:", True, TEXT_DIM)
        surface.blit(lbl, (x, y + 4))
        x += 42

        if self._name_field_clip != clip.name:
            self._name_field.value = clip.name
            self._name_field.cursor_pos = len(clip.name)
            self._name_field_clip = clip.name
        self._name_field.rect = pygame.Rect(x, y, 140, 20)
        if not self._name_field.focused:
            self._name_field.value = clip.name
        self._name_field.draw(surface, self.font)
        self._rects['name_field'] = self._name_field.rect
        x += 150

        lbl2 = self.small_font.render("FPS:", True, TEXT_DIM)
        surface.blit(lbl2, (x, y + 4))
        x += 32
        minus_r = pygame.Rect(x, y, 20, 20)
        pygame.draw.rect(surface, (60, 60, 80) if minus_r.collidepoint(mx, my) else (45, 45, 60),
                         minus_r, border_radius=3)
        ml = self.font.render("–", True, TEXT)
        surface.blit(ml, (minus_r.centerx - ml.get_width() // 2, minus_r.centery - ml.get_height() // 2))
        self._rects['fps_minus'] = minus_r
        x += 24

        fps_lbl = self.font.render(str(clip.fps), True, (255, 255, 255))
        surface.blit(fps_lbl, (x, y + 2))
        x += fps_lbl.get_width() + 6

        plus_r = pygame.Rect(x, y, 20, 20)
        pygame.draw.rect(surface, (60, 60, 80) if plus_r.collidepoint(mx, my) else (45, 45, 60),
                         plus_r, border_radius=3)
        pl = self.font.render("+", True, TEXT)
        surface.blit(pl, (plus_r.centerx - pl.get_width() // 2, plus_r.centery - pl.get_height() // 2))
        self._rects['fps_plus'] = plus_r
        x += 28

        kc = clip.keyframe_count
        info = self.small_font.render(f"{kc} keyframe{'s' if kc!=1 else ''}", True, TEXT_DIM)
        surface.blit(info, (x, y + 4))
        x += info.get_width() + 14

        dur_lbl = self.small_font.render("Length:", True, TEXT_DIM)
        surface.blit(dur_lbl, (x, y + 4))
        x += dur_lbl.get_width() + 4
        minus_r = pygame.Rect(x, y, 18, 20)
        pygame.draw.rect(surface, (60, 60, 80) if minus_r.collidepoint(mx, my) else (45, 45, 60),
                         minus_r, border_radius=3)
        surface.blit(ml, (minus_r.centerx - ml.get_width() // 2, minus_r.centery - ml.get_height() // 2))
        self._rects['duration_minus'] = minus_r
        x += 22
        duration = self.small_font.render(f"{clip.duration:.1f}s", True, TEXT)
        surface.blit(duration, (x, y + 4))
        x += duration.get_width() + 4
        plus_r = pygame.Rect(x, y, 18, 20)
        pygame.draw.rect(surface, (60, 60, 80) if plus_r.collidepoint(mx, my) else (45, 45, 60),
                         plus_r, border_radius=3)
        plus = self.font.render("+", True, TEXT)
        surface.blit(plus, (plus_r.centerx - plus.get_width() // 2, plus_r.centery - plus.get_height() // 2))
        self._rects['duration_plus'] = plus_r

    def _draw_timeline(self, surface, dock_rect, y, mx, my):
        track_r = pygame.Rect(dock_rect.x + 8, y, dock_rect.width - 96, 26)
        pygame.draw.rect(surface, TRACK_BG, track_r, border_radius=3)
        pygame.draw.rect(surface, (60, 60, 80), track_r, 1, border_radius=3)
        self._rects['timeline'] = track_r

        clip = self.active_clip
        dur = clip.duration if clip else 1.0
        fps = clip.fps if clip else 30

        # Frame tick marks — a faint tick every frame, a brighter one
        # every second, so scrubbing shows exactly where you are relative
        # to real time AND to individual animation frames.
        if clip and fps > 0:
            total_frames = int(dur * fps) + 1
            # Thin out ticks if there'd be too many to read
            step = max(1, total_frames // max(1, track_r.width // 4))
            for f in range(0, total_frames + 1, step):
                t = f / fps
                if t > dur:
                    break
                tx = track_r.x + int((t / dur) * track_r.width)
                is_second = (f % fps == 0)
                tick_h = 8 if is_second else 4
                col = (110, 110, 130) if is_second else (55, 55, 68)
                pygame.draw.line(surface, col, (tx, track_r.bottom - tick_h), (tx, track_r.bottom - 1))

        if clip:
            times = sorted({kf.time for track in clip.tracks.values() for kf in track})
            for t in times:
                tx = track_r.x + int((t / dur) * track_r.width)
                pygame.draw.polygon(surface, (255, 200, 80), [
                    (tx, track_r.centery - 6), (tx + 5, track_r.centery - 1),
                    (tx, track_r.centery + 4), (tx - 5, track_r.centery - 1)])

        px = track_r.x + int((min(self.current_time, dur) / dur) * track_r.width)
        pygame.draw.line(surface, (255, 255, 255), (px, track_r.y - 3), (px, track_r.bottom + 3), 2)

        time_lbl = self.small_font.render(
            f"{self.current_time:.2f}s (f{int(round(self.current_time*fps))}) / {dur:.2f}s",
            True, TEXT_DIM)
        surface.blit(time_lbl, (track_r.right + 8, track_r.centery - time_lbl.get_height() // 2))

        play_r = pygame.Rect(dock_rect.right - 40, y + 1, 32, 24)
        can_preview = bool(clip and clip.keyframe_count > 0)
        if not can_preview:
            pc = (40, 40, 40)
        else:
            pc = (90, 30, 30) if self.is_previewing else (30, 90, 30)
        pygame.draw.rect(surface, pc, play_r, border_radius=4)
        icon_col = TEXT_DIM if not can_preview else TEXT
        pl = self.font.render("⏸" if self.is_previewing else "▶", True, icon_col)
        surface.blit(pl, (play_r.centerx - pl.get_width() // 2, play_r.centery - pl.get_height() // 2))
        self._rects['play_preview'] = play_r
        self._can_preview = can_preview

    def _draw_action_buttons(self, surface, dock_rect, y, mx, my):
        x = dock_rect.x + 8
        btns = [
            ("Key All (K)", "add_kf", (30, 80, 30)),
            ("Key Selected", "add_selected_kf", (35, 65, 100)),
            ("Del Keys @ time", "del_kf", (80, 30, 30)),
        ]
        self._rects['action_btns'] = {}
        for label, key, col in btns:
            w = self.font.size(label)[0] + 20
            r = pygame.Rect(x, y, w, 24)
            hover = r.collidepoint(mx, my)
            c = tuple(min(255, ch + 25) for ch in col) if hover else col
            pygame.draw.rect(surface, c, r, border_radius=4)
            l = self.small_font.render(label, True, TEXT)
            surface.blit(l, (r.centerx - l.get_width() // 2, r.centery - l.get_height() // 2))
            self._rects['action_btns'][key] = r
            x += w + 8

        # Key Scale toggle — OFF (default) means +Keyframe never touches
        # width/height, so resizing a bone afterward is never silently
        # reverted by this clip playing back. See _capture_bones().
        ks_label = "Key Scale: ON" if self.key_scale else "Key Scale: OFF"
        ks_w = self.font.size(ks_label)[0] + 20
        ks_r = pygame.Rect(x, y, ks_w, 24)
        ks_col = (30, 90, 60) if self.key_scale else (55, 55, 65)
        if ks_r.collidepoint(mx, my):
            ks_col = tuple(min(255, c + 25) for c in ks_col)
        pygame.draw.rect(surface, ks_col, ks_r, border_radius=4)
        ksl = self.small_font.render(ks_label, True, (150, 255, 190) if self.key_scale else TEXT)
        surface.blit(ksl, (ks_r.centerx - ksl.get_width() // 2, ks_r.centery - ksl.get_height() // 2))
        self._rects['key_scale_toggle'] = ks_r
        x += ks_w + 8

        # Reusable Rig Clip asset buttons — save the active clip to disk,
        # or load a previously-saved one onto THIS rig (matched by bone
        # name — see rig_clip_assets.py). This is what lets a walk cycle
        # made on one character get reused on another similar one.
        for label, key, col in (("💾 Save Clip", "save_clip_asset", (45, 45, 70)),
                                ("📥 Load Clip", "load_clip_asset", (45, 45, 70))):
            w = self.font.size(label)[0] + 20
            r = pygame.Rect(x, y, w, 24)
            hover = r.collidepoint(mx, my)
            c = tuple(min(255, ch + 25) for ch in col) if hover else col
            pygame.draw.rect(surface, c, r, border_radius=4)
            l = self.small_font.render(label, True, (190, 190, 255))
            surface.blit(l, (r.centerx - l.get_width() // 2, r.centery - l.get_height() // 2))
            self._rects['action_btns'][key] = r
            x += w + 8

        if self._clip_asset_picker_open:
            self._draw_clip_asset_picker(surface, dock_rect, mx, my)

        hint = self.small_font.render(
            "Click timeline to scrub. Space previews. Select a bone + Key Selected to protect other tracks.",
            True, TEXT_DIM)
        surface.blit(hint, (dock_rect.x + 8, y + 28))

    def _draw_clip_asset_picker(self, surface, dock_rect, mx, my):
        """Small popup list of saved Rig Clip assets, shown above the
        'Load Clip' button — click one to apply it to THIS rig."""
        names = self.clip_assets.list_clips()
        row_h = 22
        w = 220
        h = min(160, max(30, len(names) * row_h + 8)) if names else 40
        pr = pygame.Rect(dock_rect.x + 8, dock_rect.bottom - h - 40, w, h)
        pygame.draw.rect(surface, (24, 24, 32), pr, border_radius=5)
        pygame.draw.rect(surface, (90, 90, 140), pr, 1, border_radius=5)
        self._rects['clip_asset_items'] = {}
        if not names:
            msg = self.small_font.render("No saved Rig Clips yet.", True, TEXT_DIM)
            surface.blit(msg, (pr.x + 8, pr.y + 8))
            return
        for i, name in enumerate(names):
            ir = pygame.Rect(pr.x + 3, pr.y + 3 + i * row_h, pr.width - 6, row_h - 2)
            hov = ir.collidepoint(mx, my)
            if hov:
                pygame.draw.rect(surface, (0, 90, 160), ir, border_radius=3)
            l = self.small_font.render(name, True, TEXT if not hov else (255, 255, 255))
            surface.blit(l, (ir.x + 6, ir.centery - l.get_height() // 2))
            self._rects['clip_asset_items'][name] = ir

    def _save_clip_asset(self):
        """Save the active clip to disk as a reusable Rig Clip asset —
        the fix for 'I made a walk cycle and can't use it anywhere
        else.' Later, open the Rig Editor on a DIFFERENT (but similarly-
        named-bones) Group and click Load Clip to reuse it there."""
        clip = self.active_clip
        if not clip:
            return
        self.clip_assets.save_clip(clip.name, clip)
        if self._log:
            self._log(f"Saved Rig Clip asset: '{clip.name}'  "
                     f"(Load Clip on any other rig to reuse it)", "info")

    def _apply_clip_asset(self, name, world):
        """Apply a previously-saved Rig Clip asset onto THIS rig,
        matching tracks by bone name against this Group's children."""
        new_clip = self.clip_assets.apply_to_group(name, self.group_obj)
        if new_clip is None:
            if self._log:
                self._log(f"Couldn't apply Rig Clip '{name}' — none of its bone "
                         f"names match this rig's members ({', '.join(self._bone_names()) or 'none'}).",
                         "warn")
            return
        self.comp.rig.current_clip = new_clip.name
        self.current_time = 0.0
        if self._log:
            self._log(f"Applied Rig Clip '{name}' → '{new_clip.name}' "
                     f"({len(new_clip.tracks)} bone(s) matched)", "info")

    # ── Events ───────────────────────────────────────────────────────────────

    def handle_event(self, event, world):
        """Returns 'close' or None. Events landing outside this panel's
        own rect are ignored (return None) so they fall through to the
        viewport — that's what makes this non-modal."""
        if not self.visible:
            return None

        # Rename field gets first look at keyboard/mouse so typing works.
        # Only engage it if it's already focused (typing, or the blur
        # click) or the click lands directly on it (to focus it) — a
        # click elsewhere that just blurs it should still fall through
        # to whatever button was actually clicked, not get swallowed.
        if event.type in (pygame.MOUSEBUTTONDOWN, pygame.KEYDOWN):
            was_focused = self._name_field.focused
            targets_field = (event.type == pygame.MOUSEBUTTONDOWN and
                             self._name_field.rect.collidepoint(event.pos))
            if was_focused or targets_field:
                self._name_field.handle_event(event)
                if was_focused and not self._name_field.focused:
                    self.rename_active_clip(self._name_field.value)
                if self._name_field.focused:
                    return None

        if event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
            mx, my = event.pos
            if not self._rect or not self._rect.collidepoint(mx, my):
                return None

            if self._rects.get('close') and self._rects['close'].collidepoint(mx, my):
                self.close()
                return "close"

            for name, r in self._rects.get('clip_items', {}).items():
                if r.collidepoint(mx, my):
                    self.comp.rig.current_clip = name
                    self.current_time = 0.0
                    self.is_previewing = False
                    return None

            if self._rects.get('new_clip') and self._rects['new_clip'].collidepoint(mx, my):
                self.new_clip(world)
                return None

            if self._rects.get('del_clip') and self._rects['del_clip'].collidepoint(mx, my):
                self.delete_clip()
                return None

            if self._rects.get('loop_toggle') and self._rects['loop_toggle'].collidepoint(mx, my):
                clip = self.active_clip
                if clip:
                    clip.loop = not clip.loop
                return None

            if self._rects.get('fps_minus') and self._rects['fps_minus'].collidepoint(mx, my):
                self.change_fps(-1)
                return None
            if self._rects.get('fps_plus') and self._rects['fps_plus'].collidepoint(mx, my):
                self.change_fps(1)
                return None
            if self._rects.get('duration_minus') and self._rects['duration_minus'].collidepoint(mx, my):
                self.change_duration(-1.0)
                return None
            if self._rects.get('duration_plus') and self._rects['duration_plus'].collidepoint(mx, my):
                self.change_duration(1.0)
                return None

            if self._rects.get('play_preview') and self._rects['play_preview'].collidepoint(mx, my):
                if getattr(self, "_can_preview", False):
                    self.is_previewing = not self.is_previewing
                return None

            tl = self._rects.get('timeline')
            if tl and tl.collidepoint(mx, my):
                clip = self.active_clip
                dur = clip.duration if clip else 1.0
                frac = max(0.0, min(1.0, (mx - tl.x) / max(1, tl.width)))
                t = frac * dur
                if clip:
                    t = clip.snap_time(t)
                self.current_time = min(t, dur)
                self.is_previewing = False
                if clip:
                    self.comp.rig.apply_pose(self.current_time, self.group_obj, world)
                return None

            if self._rects.get('key_scale_toggle') and self._rects['key_scale_toggle'].collidepoint(mx, my):
                self.key_scale = not self.key_scale
                if self._log:
                    state = "ON — +Keyframe will also bake in bone size" if self.key_scale \
                            else "OFF — resizing bones is now safe from being reverted by playback"
                    self._log(f"Rig Editor Key Scale: {state}", "info")
                return None

            if self._clip_asset_picker_open:
                for name, r in self._rects.get('clip_asset_items', {}).items():
                    if r.collidepoint(mx, my):
                        self._apply_clip_asset(name, world)
                        self._clip_asset_picker_open = False
                        return None
                # Click anywhere else closes the picker without applying.
                self._clip_asset_picker_open = False

            for key, r in self._rects.get('action_btns', {}).items():
                if r.collidepoint(mx, my):
                    if key == "add_kf":
                        self.add_keyframe(world)
                    elif key == "add_selected_kf":
                        self.add_selected_keyframe(world)
                    elif key == "del_kf":
                        self.delete_keyframe_at_time()
                    elif key == "save_clip_asset":
                        self._save_clip_asset()
                    elif key == "load_clip_asset":
                        self._clip_asset_picker_open = not self._clip_asset_picker_open
                    return None

        if event.type == pygame.KEYDOWN:
            if event.key == pygame.K_ESCAPE:
                self.close()
                return "close"
            clip = self.active_clip
            if event.key == pygame.K_SPACE and clip and clip.keyframe_count:
                self.is_previewing = not self.is_previewing
                return None
            if event.key == pygame.K_k:
                self.add_keyframe(world)
                return None
            if event.key in (pygame.K_LEFT, pygame.K_RIGHT) and clip:
                step = 1 / max(1, clip.fps)
                if event.key == pygame.K_LEFT:
                    self.current_time = max(0.0, clip.snap_time(self.current_time - step))
                else:
                    self.current_time = min(clip.duration, clip.snap_time(self.current_time + step))
                self.is_previewing = False
                self.comp.rig.apply_pose(self.current_time, self.group_obj, world)
                return None

        return None
