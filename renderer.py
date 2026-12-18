"""
renderer.py — Viewport rendering (world view panel)
Handles camera transform, grid, object drawing, and selection overlays.
"""

import pygame
import math

from avatar import find_player_object, render_avatar, render_name_tag


# ─── Colors ──────────────────────────────────────────────────────────────────
GRID_COLOR       = (45, 45, 45)
GRID_COLOR_MAJOR = (60, 60, 60)
BG_COLOR         = (30, 30, 30)
SELECT_COLOR     = (0, 120, 212)
SELECT_ALPHA     = 80
CAMERA_COLOR     = (255, 220, 50)
HANDLE_COLOR     = (255, 255, 255)
HANDLE_BG        = (0, 120, 212)
HANDLE_SIZE      = 8


def _has_script(obj):
    """True when an object carries any script code — the legacy F2 field
    or at least one enabled/blank Script component with content."""
    if (getattr(obj, "script", "") or "").strip():
        return True
    return any(c.comp_type == "Script" and c.enabled
               for c in getattr(obj, "components", []))


class Renderer:
    """Draws the 2D game world into a given surface region."""
    
    def __init__(self):
        # Camera/pan state
        self.cam_x = 0.0        # world-space origin of viewport top-left
        self.cam_y = 0.0
        self.zoom = 1.0
        self.min_zoom = 0.1
        self.max_zoom = 8.0
        from avatar import load_avatar
        self.avatar_profile = load_avatar()
        self._avatar_walk_phase = 0.0
        self._avatar_anim_name = None
        self._avatar_anim_time = 0.0
        self._avatar_directions = {}
        self._avatar_last_pos = {}
        # Name tags are part of the in-game avatar look. The Studio keeps
        # them hidden while editing and enables them during Play; the
        # standalone Player enables them for its whole lifetime.
        self.show_avatar_names = False

    # ─── Camera Helpers ───────────────────────────────────────────────────────

    def world_to_screen(self, wx, wy, vp_rect):
        """Convert world coords → screen coords within viewport rect."""
        sx = (wx - self.cam_x) * self.zoom + vp_rect.x
        sy = (wy - self.cam_y) * self.zoom + vp_rect.y
        return sx, sy

    def screen_to_world(self, sx, sy, vp_rect):
        """Convert screen coords within viewport → world coords."""
        wx = (sx - vp_rect.x) / self.zoom + self.cam_x
        wy = (sy - vp_rect.y) / self.zoom + self.cam_y
        return wx, wy

    def pan(self, dx, dy):
        """Pan camera by screen-space delta."""
        self.cam_x -= dx / self.zoom
        self.cam_y -= dy / self.zoom

    def zoom_at(self, sx, sy, vp_rect, factor):
        """Zoom centered on a screen point."""
        # World point under cursor before zoom
        wx, wy = self.screen_to_world(sx, sy, vp_rect)
        self.zoom = max(self.min_zoom, min(self.max_zoom, self.zoom * factor))
        # Adjust cam so same world point stays under cursor
        self.cam_x = wx - (sx - vp_rect.x) / self.zoom
        self.cam_y = wy - (sy - vp_rect.y) / self.zoom

    def center_on(self, wx, wy, vp_rect):
        self.cam_x = wx - vp_rect.width / (2 * self.zoom)
        self.cam_y = wy - vp_rect.height / (2 * self.zoom)

    # ─── Grid ─────────────────────────────────────────────────────────────────

    def draw_grid(self, surface, vp_rect, grid_size=20):
        """Draw a reference grid in the viewport."""
        # Clip drawing to viewport
        surface.set_clip(vp_rect)
        pygame.draw.rect(surface, BG_COLOR, vp_rect)

        # Compute world bounds visible in viewport
        x0, y0 = self.screen_to_world(vp_rect.left, vp_rect.top, vp_rect)
        x1, y1 = self.screen_to_world(vp_rect.right, vp_rect.bottom, vp_rect)

        # Minor grid lines
        gs = grid_size
        start_x = int(x0 / gs) * gs
        start_y = int(y0 / gs) * gs

        x = start_x
        while x <= x1 + gs:
            sx, _ = self.world_to_screen(x, 0, vp_rect)
            major = (x % (gs * 5) == 0)
            color = GRID_COLOR_MAJOR if major else GRID_COLOR
            pygame.draw.line(surface, color, (int(sx), vp_rect.top), (int(sx), vp_rect.bottom))
            x += gs

        y = start_y
        while y <= y1 + gs:
            _, sy = self.world_to_screen(0, y, vp_rect)
            major = (y % (gs * 5) == 0)
            color = GRID_COLOR_MAJOR if major else GRID_COLOR
            pygame.draw.line(surface, color, (vp_rect.left, int(sy)), (vp_rect.right, int(sy)))
            y += gs

        # World origin crosshair
        ox, oy = self.world_to_screen(0, 0, vp_rect)
        if vp_rect.collidepoint(ox, oy):
            pygame.draw.line(surface, (80, 80, 80), (int(ox) - 10, int(oy)), (int(ox) + 10, int(oy)), 1)
            pygame.draw.line(surface, (80, 80, 80), (int(ox), int(oy) - 10), (int(ox), int(oy) + 10), 1)

        surface.set_clip(None)

    # ─── Object Drawing ───────────────────────────────────────────────────────

    def draw_objects(self, surface, vp_rect, world, selected=None, dt=0.0,
                     selected_comp=None, editor_mode=False):
        """Render all visible world objects, then UI objects in screen space."""
        surface.set_clip(vp_rect)

        # Resolve the player once per frame instead of scanning the whole
        # world for every object. Avatar use is opt-in per project.
        avatar_target = None
        if (self.avatar_profile is not None
                and getattr(world, "use_player_avatar", None) is not False):
            # An avatar is used when the project opted in, or — the common
            # case — when the scene simply has a player object (the creator
            # named or tagged one). ``None`` means automatic; an explicit
            # ``False`` opts the project out.
            avatar_target = find_player_object(world)

        for obj in world.sorted_objects():
            if not world.is_effectively_visible(obj):
                continue

            # UI objects are drawn separately below
            from ui_objects import is_ui_type
            if is_ui_type(obj.object_type):
                continue

            # Groups are purely organizational (like Roblox's Model) — no
            # visual of their own, select/move them via the Explorer or
            # Properties panel instead. Still draw a selection outline
            # when selected, though, so its bounding box (what Resize
            # actually scales children against) is visible and usable.
            if obj.object_type == "Group":
                if editor_mode and obj is selected:
                    gsx, gsy = self.world_to_screen(obj.x, obj.y, vp_rect)
                    gsw, gsh = obj.width * self.zoom, obj.height * self.zoom
                    self._draw_selection(surface, gsx, gsy, gsw, gsh, getattr(obj, "rotation", 0.0))
                continue

            # Tick sprite animations every frame
            if obj.object_type == "Sprite" and hasattr(obj, "update_animation"):
                obj.update_animation(dt)

            sw = obj.width * self.zoom
            sh = obj.height * self.zoom
            sx, sy = self.world_to_screen(obj.x, obj.y, vp_rect)

            if sx + sw < vp_rect.left or sx > vp_rect.right:
                continue
            if sy + sh < vp_rect.top or sy > vp_rect.bottom:
                continue

            if obj is avatar_target:
                self._draw_player_avatar(surface, obj, world, sx, sy, sw, sh,
                                         vp_rect, dt)
            elif obj.object_type == "Camera":
                self._draw_camera_icon(surface, sx, sy, sw, sh)
            elif obj.object_type == "Sprite":
                self._draw_sprite(surface, obj, sx, sy, sw, sh)
            elif obj.object_type == "Tilemap":
                self._draw_tilemap(surface, obj, vp_rect)
            else:
                self._draw_part(surface, obj, sx, sy, sw, sh)

            # Draw Light components
            for comp in getattr(obj, "components", []):
                if comp.comp_type == "Light" and comp.enabled:
                    comp.draw(surface, sx + sw/2, sy + sh/2, self.zoom)

            # Draw Particle components (emitted in world space, so give them
            # the live world->screen transform rather than a fixed point)
            for comp in getattr(obj, "components", []):
                if comp.comp_type == "Particles" and comp.enabled:
                    comp.draw(surface,
                              lambda wx, wy: self.world_to_screen(wx, wy, vp_rect),
                              self.zoom)

            if editor_mode and obj is selected:
                self._draw_selection(surface, sx, sy, sw, sh, getattr(obj, "rotation", 0.0))
                # Script badge — a small scroll icon pinned to the selection
                # so a scripted object is recognizable at a glance, even when
                # the Explorer/Properties panels are tucked away.
                if _has_script(obj):
                    self._draw_script_badge(surface, sx, sy, sw, vp_rect)

            # Collider gizmo — dashed outline of every enabled collider's
            # effective rect so size/offset edits (offset_x/offset_y,
            # col_width/col_height, is_trigger) are visible in the viewport.
            if editor_mode:
                for comp in getattr(obj, "components", []):
                    if comp.comp_type != "Collider" or not comp.enabled:
                        continue
                    self._draw_collider_rect(
                        surface, comp.get_rect(obj), vp_rect,
                        highlight=(selected is obj and selected_comp is comp))

        surface.set_clip(None)

        # ── Draw UI objects in screen space ──────────────────────────────────
        # World-attached UI (health bars, name tags, dialogue boxes, ...)
        # gets repositioned FIRST so it draws (and later hit-tests) at
        # this frame's tracked position — works in both editor and Play.
        for ui_obj in world.ui_objects_only():
            if getattr(ui_obj, "follow_target", ""):
                ui_obj.update_follow(world, self, vp_rect)

        ui_objs = world.ui_objects_only()
        # UI layout and hit-testing use the original logical canvas. The
        # render surface is supersampled, so resolve UI rectangles in logical
        # coordinates first, then scale the finished rectangles for drawing.
        # This keeps visual button bounds aligned with the unscaled mouse hits.
        from ui_objects import get_ui_render_scale
        ui_scale = get_ui_render_scale()
        logical_vp = pygame.Rect(
            int(round(vp_rect.x / ui_scale)),
            int(round(vp_rect.y / ui_scale)),
            max(1, int(round(vp_rect.width / ui_scale))),
            max(1, int(round(vp_rect.height / ui_scale))),
        )

        def _ui_draw_rect(rect, obj=None):
            # Follow-target rectangles are already produced by the renderer's
            # supersampled world transform; ordinary UI rectangles are logical.
            if obj is not None and getattr(obj, "follow_target", "") \
                    and getattr(obj, "_follow_rect", None) is not None:
                return rect
            return pygame.Rect(
                int(round(rect.x * ui_scale)),
                int(round(rect.y * ui_scale)),
                max(1, int(round(rect.width * ui_scale))),
                max(1, int(round(rect.height * ui_scale))),
            )

        ui_objs = world.ui_objects_only()
        panels  = [o for o in ui_objs if o.object_type == "UIPanel"]
        others  = [o for o in ui_objs if o.object_type != "UIPanel"]

        # Sort by z_index within each group
        panels.sort(key=lambda o: o.z_index)
        others.sort(key=lambda o: o.z_index)

        # Build a name→object map for child lookups
        ui_by_name = {o.name: o for o in ui_objs}

        for panel in panels:
            if not panel.visible:
                continue

            # Resolve panel absolute rect
            panel_rect = panel.get_screen_rect(logical_vp)
            panel_draw_rect = _ui_draw_rect(panel_rect, panel)
            panel.draw(surface, panel_draw_rect)

            # Get layout rects for children
            child_objs = [ui_by_name[n] for n in panel.children
                          if n in ui_by_name]
            child_rects = panel.layout_children(child_objs, panel_rect)

            # Clip children to the correspondingly scaled inner area.
            inner = panel.get_inner_rect(panel_rect)
            if panel.clip_children:
                surface.set_clip(_ui_draw_rect(inner))

            for child in child_objs:
                if not child.visible: continue
                crect = child_rects.get(child.name)
                if crect is None:
                    # fallback: position relative to inner
                    crect = pygame.Rect(
                        inner.x + int(child.x), inner.y + int(child.y),
                        max(1,int(child.width)), max(1,int(child.height)))
                child_draw_rect = _ui_draw_rect(crect, child)
                child.draw(surface, child_draw_rect)
                if child is selected:
                    pygame.draw.rect(surface, (0,120,212), child_draw_rect, 2,
                                     border_radius=getattr(child,'border_radius',0))

            if panel.clip_children:
                surface.set_clip(None)

            if panel is selected:
                pygame.draw.rect(surface, (0,120,212), panel_draw_rect, 2,
                                 border_radius=int(getattr(panel,'border_radius',0) * ui_scale))

        # Draw orphan UI objects (not children of any panel)
        child_names = set()
        for p in panels:
            child_names.update(p.children)

        for obj in others:
            if obj.name in child_names:
                continue   # drawn inside panel above
            if not obj.visible: continue
            obj_rect = obj.get_screen_rect(logical_vp)
            obj_draw_rect = _ui_draw_rect(obj_rect, obj)
            obj.draw(surface, obj_draw_rect)
            if obj is selected:
                pygame.draw.rect(surface, (0,120,212), obj_draw_rect, 2,
                                 border_radius=int(getattr(obj,'border_radius',0) * ui_scale))

        # Open dropdown menus are popovers: redraw them above sibling rows
        # and other UI controls so following text/widgets cannot cover the
        # option list. Their click targets are refreshed by this same draw.
        panel_by_child = {name: panel for panel in panels for name in panel.children}
        old_clip = surface.get_clip()
        surface.set_clip(vp_rect)
        for obj in others:
            if obj.object_type != "UIDropdown" or not obj.visible or not obj._open:
                continue
            panel = panel_by_child.get(obj.name)
            if panel is not None:
                if not panel.visible:
                    continue
                panel_rect = panel.get_screen_rect(logical_vp)
                rects = panel.layout_children(
                    [ui_by_name[n] for n in panel.children if n in ui_by_name],
                    panel_rect)
                obj_rect = rects.get(obj.name, obj.get_screen_rect(logical_vp))
            else:
                obj_rect = obj.get_screen_rect(logical_vp)
            obj.draw(surface, _ui_draw_rect(obj_rect, obj))
        surface.set_clip(old_clip)

    # ─── Player Avatar ────────────────────────────────────────────────────────

    def _draw_player_avatar(self, surface, obj, world, sx, sy, sw, sh,
                            vp_rect, dt):
        """Draw the user's persistent avatar in place of the player object.

        The object's physics/collision box is untouched; only the visual is
        swapped. Facing and walk animation come from the object's velocity,
        falling back to per-frame movement when scripts move it directly.
        """
        key = getattr(obj, "id", id(obj))
        vx = float(getattr(obj, "velocity_x", 0.0) or 0.0)
        vy = float(getattr(obj, "velocity_y", 0.0) or 0.0)

        previous = self._avatar_last_pos.get(key)
        if previous is not None and dt > 0:
            dx = (obj.x - previous[0]) / dt
            dy = (obj.y - previous[1]) / dt
            if abs(vx) <= 2:
                vx = dx
            if abs(vy) <= 2:
                vy = dy
        self._avatar_last_pos[key] = (obj.x, obj.y)

        # A zero-gravity scene is top-down: vertical movement is real
        # walking, so the avatar can face away from the camera too.
        top_down = abs(float(getattr(world, "gravity", 800.0) or 0.0)) < 1
        walking = abs(vx) > 2 or (top_down and abs(vy) > 2)

        direction = self._avatar_directions.get(key, "front")
        if top_down:
            if abs(vx) >= abs(vy) and abs(vx) > 2:
                direction = "right" if vx > 0 else "left"
            elif abs(vy) > 2:
                direction = "front" if vy > 0 else "back"
        elif abs(vx) > 2:
            direction = "right" if vx > 0 else "left"
        self._avatar_directions[key] = direction

        running = abs(vx) > 60.0 or (top_down and abs(vy) > 60.0)
        phase_rate = 18.0 if running else (9.0 if walking else 1.6)
        # Keep the phase alive while idle too, for a quiet breathing/sway
        # motion instead of freezing in the last frame of the walk cycle.
        self._avatar_walk_phase += max(0.0, dt) * phase_rate

        pose = self._avatar_pose(world, walking, dt)
        if (pose is None and not walking
                and abs(float(getattr(obj, "velocity_y", 0.0) or 0.0)) > 25.0
                and abs(float(getattr(world, "gravity", 800.0) or 0.0)) > 1):
            # Jumping pose: legs tucked, arms braced forward.
            pose = {"head": 0.0, "torso": 6.0, "left_arm": 40.0,
                    "right_arm": 40.0, "left_leg": -50.0, "right_leg": -50.0}

        bob = (math.sin(self._avatar_walk_phase * 2.0) * sh *
               (0.012 if walking else 0.004)) if pose is None else 0.0
        avatar_rect = pygame.Rect(int(sx), int(sy + bob),
                                  max(1, int(sw)), max(1, int(sh)))
        render_avatar(surface, self.avatar_profile, avatar_rect,
                      facing=-1 if vx < 0 else 1,
                      walk_phase=self._avatar_walk_phase, walking=walking,
                      pose=pose, direction=direction, run=running)
        if self.show_avatar_names:
            render_name_tag(surface, self.avatar_profile.name,
                            sx + sw / 2, sy, vp_rect, self.zoom)

    def _avatar_pose(self, world, walking, dt):
        """Sample the project's rig clip that matches the current state."""
        clips = getattr(world, "avatar_animations", []) or []
        forced_name = getattr(world, "avatar_animation_override", "")
        if forced_name:
            clip = next((c for c in clips
                         if str(c.get("name", "")) == forced_name), None)
            loop_override = getattr(world, "avatar_animation_loop", None)
            anim_key = (forced_name, getattr(world, "avatar_animation_play_id", 0))
        else:
            wanted = ("walk", "run", "running") if walking else ("idle",)
            clip = next((c for c in clips
                         if str(c.get("name", "")).lower() in wanted), None)
            # When standing still, a project's first custom clip is a nice
            # default; while walking, only a dedicated walk clip overrides
            # the procedural leg/arm swing.
            if clip is None and not walking and clips:
                clip = clips[0]
            loop_override = None
            anim_key = (str(clip.get("name", "Animation")), "automatic") if clip else None
        if clip is None:
            self._avatar_anim_name = None
            return None

        from avatar_animation_ui import sample_avatar_clip
        name = str(clip.get("name", "Animation"))
        if anim_key != self._avatar_anim_name:
            self._avatar_anim_name = anim_key
            self._avatar_anim_time = 0.0
        duration = max(0.01, float(clip.get("duration", 1.0)))
        self._avatar_anim_time += max(0.0, dt)
        should_loop = clip.get("loop", True) if loop_override is None else loop_override
        if should_loop:
            self._avatar_anim_time %= duration
        else:
            self._avatar_anim_time = min(duration, self._avatar_anim_time)
        return sample_avatar_clip(clip, self._avatar_anim_time)

    def reset_avatar_state(self):
        """Forget per-play movement/pose state (call when Play starts/stops)."""
        self._avatar_walk_phase = 0.0
        self._avatar_anim_name = None
        self._avatar_anim_time = 0.0
        self._avatar_directions.clear()
        self._avatar_last_pos.clear()

    def _draw_part(self, surface, obj, sx, sy, sw, sh):
        """Draw a Part in its chosen shape — rectangle (default), circle,
        triangle, or hexagon — with rotation support for all of them.
        Collision always uses the rectangular bounding box regardless of
        the visual shape; only how it LOOKS changes."""
        try:
            color = tuple(int(c) for c in obj.color[:3])
        except (TypeError, ValueError, IndexError):
            color = (66, 135, 245)  # fallback blue

        shape = getattr(obj, "shape", "rectangle")
        w = max(1, int(sw))
        h = max(1, int(sh))
        border = (min(255, color[0]+40), min(255, color[1]+40), min(255, color[2]+40))

        if shape == "rectangle" and obj.rotation == 0.0:
            rect = pygame.Rect(int(sx), int(sy), w, h)
            pygame.draw.rect(surface, color, rect)
            pygame.draw.rect(surface, border, rect, 1)
            return

        # Every other case (any non-rectangle shape, or a rotated
        # rectangle) draws into a small transparent surface first so
        # rotation is just one pygame.transform.rotate() call.
        shape_surf = pygame.Surface((w, h), pygame.SRCALPHA)
        if shape == "circle":
            pygame.draw.ellipse(shape_surf, (*color, 255), (0, 0, w, h))
            pygame.draw.ellipse(shape_surf, (*border, 255), (0, 0, w, h), 1)
        elif shape == "triangle":
            pts = [(w/2, 0), (w, h), (0, h)]
            pygame.draw.polygon(shape_surf, (*color, 255), pts)
            pygame.draw.polygon(shape_surf, (*border, 255), pts, 1)
        elif shape == "hexagon":
            pts = self._hexagon_points(w, h)
            pygame.draw.polygon(shape_surf, (*color, 255), pts)
            pygame.draw.polygon(shape_surf, (*border, 255), pts, 1)
        else:
            shape_surf.fill((*color, 255))
            pygame.draw.rect(shape_surf, border, (0, 0, w, h), 1)

        if obj.rotation != 0.0:
            shape_surf = pygame.transform.rotate(shape_surf, -obj.rotation)

        blit_x = sx + sw/2 - shape_surf.get_width()/2
        blit_y = sy + sh/2 - shape_surf.get_height()/2
        surface.blit(shape_surf, (int(blit_x), int(blit_y)))

    def _hexagon_points(self, w, h):
        """6 points for a hexagon inscribed in a w x h bounding box."""
        cx, cy = w / 2, h / 2
        rx, ry = w / 2, h / 2
        pts = []
        for i in range(6):
            angle = math.radians(60 * i - 90)
            pts.append((cx + rx * math.cos(angle), cy + ry * math.sin(angle)))
        return pts

    def _draw_sprite(self, surface, obj, sx, sy, sw, sh):
        """Draw a Sprite, trimming transparent frame padding before fitting it."""
        img_surf = obj.get_surface()
        if img_surf:
            target_w = max(1, int(sw))
            target_h = max(1, int(sh))
            # Sprite sheets often have transparent margins around the artwork.
            # Scaling the whole cell makes the visible character much smaller
            # than its physics bounds, so it appears to float above platforms.
            # Trim those margins, preserve the art's aspect ratio, and anchor
            # its feet to the bottom of the object's bounds.
            content_rect = img_surf.get_bounding_rect(min_alpha=1)
            if content_rect.width > 0 and content_rect.height > 0:
                img_surf = img_surf.subsurface(content_rect)
            src_w, src_h = img_surf.get_size()
            scale = min(target_w / src_w, target_h / src_h)
            draw_w = max(1, int(round(src_w * scale)))
            draw_h = max(1, int(round(src_h * scale)))
            if img_surf.get_size() != (draw_w, draw_h):
                img_surf = pygame.transform.scale(img_surf, (draw_w, draw_h))
            if obj.rotation != 0.0:
                img_surf = pygame.transform.rotate(img_surf, -obj.rotation)
                # Keep rotation centered on the Sprite object.
                draw_x = sx + (sw - img_surf.get_width()) / 2
                draw_y = sy + (sh - img_surf.get_height()) / 2
            else:
                draw_x = sx + (sw - draw_w) / 2
                draw_y = sy + sh - draw_h
            surface.blit(img_surf, (int(draw_x), int(draw_y)))
        else:
            # No image yet — draw placeholder
            rect = pygame.Rect(int(sx), int(sy), max(1, int(sw)), max(1, int(sh)))
            pygame.draw.rect(surface, obj.color, rect)
            pygame.draw.rect(surface, (200, 200, 200), rect, 1)
            font = pygame.font.SysFont("Arial", max(10, int(min(sw, sh) * 0.4)))
            label = font.render("S", True, (255, 255, 255))
            surface.blit(label, (int(sx + sw / 2 - label.get_width() / 2),
                                  int(sy + sh / 2 - label.get_height() / 2)))

    def _draw_tilemap(self, surface, obj, vp_rect):
        """Draw only the tiles currently visible in the viewport — a
        1000x1000 tile map only costs as much as what's on screen.
        Layers are drawn in order (layers[0] = bottom, last = top);
        hidden layers (layer["visible"] == False) are skipped."""
        ts = obj.tile_size * self.zoom
        if ts < 0.5:
            return
        ox, oy = self.world_to_screen(obj.x, obj.y, vp_rect)

        col0 = int((vp_rect.left - ox) / ts) - 1
        row0 = int((vp_rect.top - oy) / ts) - 1
        col1 = int((vp_rect.right - ox) / ts) + 2
        row1 = int((vp_rect.bottom - oy) / ts) + 2
        col0 = max(0, col0); row0 = max(0, row0)
        col1 = min(obj.columns, col1); row1 = min(obj.rows, row1)

        tile_px = max(1, int(ts))
        for layer in getattr(obj, "layers", []):
            if not layer.get("visible", True):
                continue
            tile_data = layer["tile_data"]
            for row in range(row0, row1):
                base = row * obj.columns
                for col in range(col0, col1):
                    tid = tile_data[base + col]
                    if tid < 0:
                        continue
                    tx = ox + col * ts
                    ty = oy + row * ts
                    frame = obj.get_frame(tid)
                    if frame is not None:
                        try:
                            scaled = pygame.transform.scale(frame, (tile_px, tile_px))
                            surface.blit(scaled, (int(tx), int(ty)))
                        except Exception:
                            pass
                    else:
                        pygame.draw.rect(surface, obj.color,
                                         (int(tx), int(ty), tile_px, tile_px))

    def _draw_camera_icon(self, surface, sx, sy, sw, sh):
        """Draw a camera icon marker with follow-target indicator."""
        rect = pygame.Rect(int(sx), int(sy), max(1, int(sw)), max(1, int(sh)))
        pygame.draw.rect(surface, (40, 40, 40), rect)
        pygame.draw.rect(surface, CAMERA_COLOR, rect, 2)
        cx = int(sx + sw / 2)
        cy = int(sy + sh / 2)
        r  = max(3, int(min(sw, sh) * 0.3))
        pygame.draw.circle(surface, CAMERA_COLOR, (cx, cy), r, 2)
        # Small crosshair
        pygame.draw.line(surface, CAMERA_COLOR, (cx-r-2, cy), (cx+r+2, cy), 1)
        pygame.draw.line(surface, CAMERA_COLOR, (cx, cy-r-2), (cx, cy+r+2), 1)

    def _draw_script_badge(self, surface, sx, sy, sw, vp_rect):
        """Small scroll icon pinned to the top-right of a selected object
        that has any script (legacy F2 field or a Script component)."""
        render_scale = max(1, int(round(vp_rect.width / 1020)))
        font_key = ("Segoe UI Emoji", 11 * render_scale)
        if getattr(self, "_script_badge_font_key", None) != font_key:
            self._script_badge_font = pygame.font.SysFont(font_key[0], font_key[1])
            self._script_badge_font_key = font_key
        b = self._script_badge_font.render("📜", True, (205, 228, 255))
        bw, bh = b.get_width() + 6, b.get_height() + 2
        x = int(sx + sw - bw - 2)
        y = int(sy - bh - 1)
        if y < vp_rect.top + 2:
            y = vp_rect.top + 2
        if x < vp_rect.left + 2:
            x = vp_rect.left + 2
        r = pygame.Rect(x, y, bw, bh)
        pygame.draw.rect(surface, (30, 40, 70), r, border_radius=3)
        pygame.draw.rect(surface, (100, 140, 220), r, 1, border_radius=3)
        surface.blit(b, (x + 3, y + 1))

    def _draw_collider_rect(self, surface, crect, vp_rect, highlight=False):
        """Dashed outline of a collider's effective rect in screen space,
        with a center crosshair. Highlighted (thicker/brighter) when the
        Collider component is the one selected in the Properties panel."""
        sx, sy = self.world_to_screen(crect.x, crect.y, vp_rect)
        sw, sh = max(1, crect.width * self.zoom), max(1, crect.height * self.zoom)
        col  = (130, 255, 170) if highlight else (70, 175, 115)
        wide = 2 if highlight else 1
        r    = pygame.Rect(int(sx), int(sy), int(sw), int(sh))
        if r.right < vp_rect.left or r.left > vp_rect.right:
            return
        if r.bottom < vp_rect.top or r.top > vp_rect.bottom:
            return
        dash = 4 + wide
        for x in range(r.left, r.right, dash * 2):
            pygame.draw.line(surface, col, (x, r.top), (min(x + dash, r.right), r.top), wide)
            pygame.draw.line(surface, col, (x, r.bottom), (min(x + dash, r.right), r.bottom), wide)
        for y in range(r.top, r.bottom, dash * 2):
            pygame.draw.line(surface, col, (r.left, y), (r.left, min(y + dash, r.bottom)), wide)
            pygame.draw.line(surface, col, (r.right, y), (r.right, min(y + dash, r.bottom)), wide)
        cx, cy = r.centerx, r.centery
        pygame.draw.line(surface, col, (cx - 5, cy), (cx + 5, cy), wide)
        pygame.draw.line(surface, col, (cx, cy - 5), (cx, cy + 5), wide)

    def _draw_selection(self, surface, sx, sy, sw, sh, rotation=0.0):
        """Draw selection highlight, resize handles, and a rotation handle."""
        # Semi-transparent fill
        overlay = pygame.Surface((max(1, int(sw)), max(1, int(sh))), pygame.SRCALPHA)
        overlay.fill((0, 120, 212, 50))
        surface.blit(overlay, (int(sx), int(sy)))

        # Selection border
        pygame.draw.rect(surface, SELECT_COLOR,
                         pygame.Rect(int(sx), int(sy), max(1, int(sw)), max(1, int(sh))), 2)

        # Corner handles
        corners = [
            (sx,           sy),
            (sx + sw,      sy),
            (sx,           sy + sh),
            (sx + sw,      sy + sh),
        ]
        for cx, cy in corners:
            hr = HANDLE_SIZE // 2
            pygame.draw.rect(surface, HANDLE_BG,
                             (int(cx) - hr, int(cy) - hr, HANDLE_SIZE, HANDLE_SIZE))
            pygame.draw.rect(surface, HANDLE_COLOR,
                             (int(cx) - hr, int(cy) - hr, HANDLE_SIZE, HANDLE_SIZE), 1)

        # Rotation handle — shows the object's current facing; with the
        # Rotate tool active, click-drag anywhere on the object and move
        # the mouse around it to spin it (this dot just visualizes where
        # "0 rotation offset" currently points).
        cx, cy = sx + sw / 2, sy + sh / 2
        radius = max(sw, sh) / 2 + 22
        rad = math.radians(rotation)
        hx = cx + radius * math.cos(rad)
        hy = cy + radius * math.sin(rad)
        pygame.draw.line(surface, (255, 210, 80), (cx, cy), (hx, hy), 1)
        pygame.draw.circle(surface, (255, 210, 80), (int(hx), int(hy)), 6)
        pygame.draw.circle(surface, (60, 40, 0), (int(hx), int(hy)), 6, 1)

    # ─── Play Mode Overlay ────────────────────────────────────────────────────

    def draw_play_overlay(self, surface, vp_rect):
        """Draw a subtle 'PLAYING' indicator in the viewport."""
        render_scale = max(1, int(round(vp_rect.width / 1020)))
        font = pygame.font.SysFont("Arial", 12 * render_scale)
        label = font.render("▶  PLAY MODE", True, (80, 220, 80))
        surface.blit(label, (vp_rect.left + 8 * render_scale,
                             vp_rect.top + 6 * render_scale))
