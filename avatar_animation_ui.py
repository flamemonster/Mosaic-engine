"""Virtual avatar rig animation editor. Clips are saved with the project."""

import pygame

from avatar import render_avatar
from tween import EASINGS

BONES = (
    "head", "upper_torso", "lower_torso",
    "left_upper_arm", "left_lower_arm", "left_hand",
    "right_upper_arm", "right_lower_arm", "right_hand",
    "left_upper_leg", "left_lower_leg", "left_foot",
    "right_upper_leg", "right_lower_leg", "right_foot",
)
ZERO_POSE = {bone: 0.0 for bone in BONES}

_OLD_BONES = {
    "torso": "upper_torso",
    "left_arm": "left_upper_arm", "right_arm": "right_upper_arm",
    "left_leg": "left_upper_leg", "right_leg": "right_upper_leg",
}


def _bone_value(pose, bone):
    if bone in pose:
        return float(pose[bone])
    old_name = next((old for old, new in _OLD_BONES.items() if new == bone), None)
    return float(pose.get(old_name, 0)) if old_name else 0.0


def sample_avatar_clip(clip, time):
    """Interpolate the virtual rig's rotation tracks at ``time``."""
    tracks = clip.get("tracks")
    if isinstance(tracks, dict):
        duration = max(0.01, float(clip.get("duration", 1.0)))
        raw_time = max(0.0, float(time))
        t = raw_time % duration if clip.get("loop", True) else min(raw_time, duration)
        pose = {}
        for bone in BONES:
            frames = sorted(tracks.get(bone, []), key=lambda f: float(f.get("time", 0)))
            if not frames:
                pose[bone] = 0.0
            elif t <= float(frames[0].get("time", 0)):
                pose[bone] = float(frames[0].get("value", 0.0))
            elif t >= float(frames[-1].get("time", 0)):
                pose[bone] = float(frames[-1].get("value", 0.0))
            else:
                for a, z in zip(frames, frames[1:]):
                    ta, tz = float(a.get("time", 0)), float(z.get("time", 0))
                    if ta <= t <= tz:
                        u = (t - ta) / max(1e-6, tz - ta)
                        ease = EASINGS.get(z.get("easing", "ease_out"), EASINGS["ease_out"])
                        u = ease(u)
                        av, zv = float(a.get("value", 0)), float(z.get("value", 0))
                        delta = (zv - av + 180) % 360 - 180
                        pose[bone] = av + delta * u
                        break
        return pose

    # Legacy clips contain complete poses per keyframe and keep their old
    # linear interpolation when loaded.
    frames = sorted(clip.get("keyframes", []), key=lambda f: float(f.get("time", 0)))
    if not frames:
        return dict(ZERO_POSE)
    duration = max(0.01, float(clip.get("duration", 1.0)))
    raw_time = max(0.0, float(time))
    t = (raw_time % duration if clip.get("loop", True)
         else min(raw_time, duration))
    if t <= float(frames[0].get("time", 0)):
        return {b: _bone_value(frames[0].get("pose", {}), b) for b in BONES}
    if t >= float(frames[-1].get("time", 0)):
        return {b: _bone_value(frames[-1].get("pose", {}), b) for b in BONES}
    for a, z in zip(frames, frames[1:]):
        ta, tz = float(a.get("time", 0)), float(z.get("time", 0))
        if ta <= t <= tz:
            u = (t - ta) / max(1e-6, tz - ta)
            ap, zp = a.get("pose", {}), z.get("pose", {})
            pose = {}
            for bone in BONES:
                av, zv = _bone_value(ap, bone), _bone_value(zp, bone)
                delta = (zv - av + 180) % 360 - 180
                pose[bone] = av + delta * u
            return pose
    return dict(ZERO_POSE)


class AvatarAnimationEditor:
    """Keyframe and preview a player avatar without a scene Player object."""

    def __init__(self):
        self.visible = False
        self.world = None
        self.profile = None
        self.time = 0.0
        self.playing = False
        self.bone_index = 3  # left upper arm, matching the old editor's default
        self._clip_index = 0
        self.fps = 30
        self.easing_index = 0
        self._buttons = {}
        self._timeline = None
        self._edited_pose = None
        self._renaming = False

    def open(self, world, profile):
        self.world, self.profile = world, profile
        if not isinstance(getattr(world, "avatar_animations", None), list):
            world.avatar_animations = []
        if not world.avatar_animations:
            world.avatar_animations.append({
                "name": "Idle", "duration": 1.0, "loop": True,
                "keyframes": [
                    {"time": 0.0, "pose": dict(ZERO_POSE)},
                    {"time": 1.0, "pose": dict(ZERO_POSE)},
                ],
            })
        self.time = 0.0
        self._clip_index = 0
        self.fps = int(self.clip.get("fps", 30)) if self.clip else 30
        self.playing = False
        self._edited_pose = None
        self.visible = True

    @property
    def clip(self):
        clips = getattr(self.world, "avatar_animations", []) if self.world else []
        if not clips:
            return None
        self._clip_index %= len(clips)
        return clips[self._clip_index]

    def update(self, dt):
        if self.visible and self.playing and self.clip:
            self.time += max(0.0, dt)
            duration = max(0.01, float(self.clip.get("duration", 1.0)))
            if self.clip.get("loop", True):
                self.time %= duration
            elif self.time >= duration:
                self.time = duration
                self.playing = False

    def draw(self, surface):
        if not self.visible:
            return
        sw, sh = surface.get_size()
        shade = pygame.Surface((sw, sh), pygame.SRCALPHA)
        shade.fill((0, 0, 0, 185))
        surface.blit(shade, (0, 0))
        box = pygame.Rect(sw // 2 - 340, sh // 2 - 250, 680, 500)
        pygame.draw.rect(surface, (28, 28, 40), box, border_radius=12)
        pygame.draw.rect(surface, (140, 100, 230), box, 2, border_radius=12)
        font = pygame.font.SysFont("Segoe UI", 15)
        small = pygame.font.SysFont("Segoe UI", 13)
        surface.blit(pygame.font.SysFont("Segoe UI", 23, bold=True).render(
            "Avatar Animation Editor", True, (245, 240, 255)), (box.x + 22, box.y + 14))
        clip = self.clip or {"name": "?", "duration": 1.0, "keyframes": []}
        rename_hint = "  (Enter when done)" if self._renaming else ""
        surface.blit(font.render(f"Clip: {clip.get('name', 'Animation')}  ({self._clip_index + 1}/{len(self.world.avatar_animations)}){rename_hint}  ·  virtual rig", True,
                                 (195, 180, 240)), (box.x + 22, box.y + 49))
        preview = pygame.Rect(box.x + 55, box.y + 90, 150, 210)
        render_avatar(surface, self.profile, preview, pose=self._pose())
        surface.blit(small.render("No scene Player needed", True, (150, 150, 170)),
                     (preview.x - 2, preview.bottom + 5))

        self._buttons = {}
        def button(key, label, x, y, width=90, color=(55, 55, 75)):
            r = pygame.Rect(x, y, width, 30)
            pygame.draw.rect(surface, color, r, border_radius=5)
            txt = small.render(label, True, (245, 245, 250))
            surface.blit(txt, (r.centerx - txt.get_width() // 2,
                               r.centery - txt.get_height() // 2))
            self._buttons[key] = r

        bx, by = box.x + 250, box.y + 100
        button("prev_clip", "‹ Clip", bx, by, 38)
        button("new", "+ New", bx + 42, by, 66, (65, 55, 90))
        button("next_clip", "Clip ›", bx + 112, by, 38)
        button("rename", "Rename", bx + 154, by, 48)
        button("delete_clip", "Del Clip" if len(self.world.avatar_animations) > 1 else "Keep 1",
               bx + 206, by, 54, (85, 40, 45) if len(self.world.avatar_animations) > 1 else (50, 50, 60))
        button("loop", "Loop: On" if clip.get("loop", True) else "Loop: Off",
               bx + 264, by, 70, (45, 80, 55) if clip.get("loop", True) else (55, 55, 65))
        button("bone_prev", "‹ Bone", bx, by + 48, 76)
        bone = BONES[self.bone_index]
        button("bone_next", "Bone ›", bx + 196, by + 48, 76)
        surface.blit(font.render(f"{bone.replace('_', ' ').title()}  {self._pose().get(bone, 0):+.0f}°",
                                 True, (230, 230, 245)), (bx + 86, by + 54))
        button("angle_down", "− 15°", bx, by + 94, 64)
        button("angle_up", "+ 15°", bx + 70, by + 94, 64)
        button("key", "Key Bone", bx + 140, by + 94, 86, (0, 120, 212))
        button("key_all", "Key All", bx + 232, by + 94, 72, (0, 100, 170))
        button("back", "− 0.1s", bx, by + 150, 70)
        button("forward", "+ 0.1s", bx + 74, by + 150, 70)
        button("play", "Pause" if self.playing else "Preview", bx + 148, by + 150, 90,
               (65, 110, 65) if self.playing else (55, 75, 100))
        button("duration_down", "Dur −", bx + 242, by + 150, 48)
        button("duration_up", "Dur +", bx + 294, by + 150, 48)

        button("delete_key", "Del Bone Key", bx, by + 190, 98, (85, 40, 45))
        easing_names = list(EASINGS)
        easing = easing_names[self.easing_index % len(easing_names)]
        button("easing", f"Ease: {easing}", bx + 104, by + 190, 112)
        button("fps_down", "FPS −", bx + 222, by + 190, 52)
        surface.blit(small.render(str(self.fps), True, (235, 235, 245)),
                     (bx + 280, by + 198))
        button("fps_up", "FPS +", bx + 300, by + 190, 42)

        timeline = pygame.Rect(box.x + 250, box.y + 330, 340, 18)
        pygame.draw.rect(surface, (50, 50, 65), timeline, border_radius=8)
        duration = max(0.01, float(clip.get("duration", 1.0)))
        total_frames = int(duration * max(1, self.fps)) + 1
        tick_step = max(1, total_frames // max(1, timeline.width // 4))
        for frame_idx in range(0, total_frames + 1, tick_step):
            tick_time = frame_idx / max(1, self.fps)
            if tick_time > duration:
                break
            tx = timeline.x + int((tick_time / duration) * timeline.width)
            tick_h = 7 if frame_idx % max(1, self.fps) == 0 else 4
            pygame.draw.line(surface, (100, 100, 120) if tick_h == 7 else (60, 60, 75),
                             (tx, timeline.bottom - tick_h), (tx, timeline.bottom - 1))
        selected_track = clip.get("tracks", {}).get(BONES[self.bone_index], [])
        if isinstance(clip.get("tracks"), dict):
            marker_times = [float(k.get("time", 0)) for k in selected_track]
        else:
            marker_times = [float(k.get("time", 0)) for k in clip.get("keyframes", [])]
        for key_time in marker_times:
            tx = timeline.x + int((key_time / duration) * timeline.width)
            pygame.draw.polygon(surface, (255, 205, 90), [
                (tx, timeline.centery - 6), (tx + 5, timeline.centery - 1),
                (tx, timeline.centery + 4), (tx - 5, timeline.centery - 1)])
        play_x = timeline.x + int(timeline.width * min(1.0, self.time / duration))
        pygame.draw.circle(surface, (180, 145, 255), (play_x, timeline.centery), 8)
        track_count = (sum(len(track) for track in clip.get("tracks", {}).values())
                       if isinstance(clip.get("tracks"), dict)
                       else len(clip.get("keyframes", [])))
        surface.blit(small.render(
            f"{self.time:.2f}s / {duration:.2f}s   ·   "
            f"{track_count} bone keys   ·   {self.fps} FPS",
            True, (185, 185, 200)), (timeline.x, timeline.bottom + 10))
        self._timeline = timeline
        tip = "Choose a bone, pose it, then key just that bone or the full pose. Timeline snaps to FPS."
        surface.blit(small.render(tip, True, (155, 155, 175)), (box.x + 22, box.bottom - 76))
        surface.blit(small.render("Clips are project data. Save the project to keep changes.",
                                  True, (155, 195, 170)), (box.x + 22, box.bottom - 53))
        button("close", "Done", box.right - 112, box.bottom - 43, 88, (70, 65, 90))

    def handle_event(self, event):
        if not self.visible:
            return False
        if event.type == pygame.KEYDOWN:
            if self._renaming and self.clip:
                if event.key in (pygame.K_RETURN, pygame.K_ESCAPE):
                    self._renaming = False
                elif event.key == pygame.K_BACKSPACE:
                    self.clip["name"] = self.clip.get("name", "")[:-1]
                elif event.unicode and event.unicode.isprintable() and len(self.clip.get("name", "")) < 24:
                    self.clip["name"] = self.clip.get("name", "") + event.unicode
                return True
            if event.key == pygame.K_ESCAPE:
                self.visible = False
                self.playing = False
            elif event.key == pygame.K_SPACE and self.clip:
                self.playing = not self.playing
            elif event.key == pygame.K_k and self.clip:
                selected = BONES[self.bone_index] if event.mod & pygame.KMOD_SHIFT else None
                self._capture(selected)
            elif event.key == pygame.K_DELETE and self.clip:
                self._delete_bone_key()
            elif event.key in (pygame.K_LEFT, pygame.K_RIGHT):
                step = 1.0 / max(1, self.fps)
                self.time = max(0.0, self._snap_time(
                    self.time + (-step if event.key == pygame.K_LEFT else step)))
                if self.clip:
                    self.time = min(self.time, float(self.clip.get("duration", 1.0)))
            elif event.key in (pygame.K_UP, pygame.K_DOWN):
                bone = BONES[self.bone_index]
                pose = self._pose()
                pose[bone] = max(-180, min(180, pose.get(bone, 0) + (15 if event.key == pygame.K_UP else -15)))
                self.playing = False
                self._edited_pose = pose
            return True
        if event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
            if self._timeline and self._timeline.collidepoint(event.pos) and self.clip:
                duration = max(0.01, float(self.clip.get("duration", 1.0)))
                raw_time = (event.pos[0] - self._timeline.x) / self._timeline.width * duration
                self.time = max(0.0, min(duration, self._snap_time(raw_time)))
                self.playing = False
                self._edited_pose = None
                return True
            for key, rect in self._buttons.items():
                if not rect.collidepoint(event.pos):
                    continue
                clips = self.world.avatar_animations
                if key == "close":
                    self.visible = False
                    self.playing = False
                elif key == "new":
                    n = len(clips) + 1
                    clips.append({"name": f"Animation {n}", "duration": 1.0,
                                  "loop": True, "fps": self.fps, "tracks": {}})
                    self._clip_index = len(clips) - 1
                    self.time = 0.0
                    self.playing = False
                    self._edited_pose = None
                elif key == "rename":
                    self._renaming = True
                elif key == "prev_clip" and len(clips) > 1:
                    self._clip_index = (self._clip_index - 1) % len(clips)
                    self.fps = int(self.clip.get("fps", self.fps))
                    self.time = 0.0
                    self.playing = False
                    self._edited_pose = None
                elif key == "next_clip" and len(clips) > 1:
                    self._clip_index = (self._clip_index + 1) % len(clips)
                    self.fps = int(self.clip.get("fps", self.fps))
                    self.time = 0.0
                    self.playing = False
                    self._edited_pose = None
                elif key == "delete_clip" and len(clips) > 1:
                    clips.pop(self._clip_index)
                    self._clip_index %= len(clips)
                    self.fps = int(self.clip.get("fps", self.fps))
                    self.time = 0.0
                    self.playing = False
                    self._edited_pose = None
                elif key == "loop":
                    self.clip["loop"] = not self.clip.get("loop", True)
                elif key == "bone_prev":
                    self.bone_index = (self.bone_index - 1) % len(BONES)
                elif key == "bone_next":
                    self.bone_index = (self.bone_index + 1) % len(BONES)
                elif key in ("angle_down", "angle_up"):
                    pose = self._pose()
                    bone = BONES[self.bone_index]
                    pose[bone] = max(-180, min(180, pose.get(bone, 0) + (-15 if key == "angle_down" else 15)))
                    self._set_pose(pose)
                elif key == "key":
                    self._capture(BONES[self.bone_index])
                elif key == "key_all":
                    self._capture()
                elif key == "delete_key":
                    self._delete_bone_key()
                elif key == "easing":
                    self.easing_index = (self.easing_index + 1) % len(EASINGS)
                elif key in ("fps_down", "fps_up"):
                    self.fps = max(1, min(120, self.fps + (-1 if key == "fps_down" else 1)))
                    self.clip["fps"] = self.fps
                elif key == "back":
                    self.playing = False
                    self.time = max(0.0, self._snap_time(self.time - 0.1))
                    self._edited_pose = None
                elif key == "forward":
                    self.playing = False
                    self.time = min(float(self.clip.get("duration", 1.0)),
                                    self._snap_time(self.time + 0.1))
                    self._edited_pose = None
                elif key == "play":
                    self.playing = not self.playing
                elif key in ("duration_down", "duration_up"):
                    all_times = ([float(k.get("time", 0))
                                  for track in self.clip.get("tracks", {}).values()
                                  for k in track] if isinstance(self.clip.get("tracks"), dict)
                                 else [float(k.get("time", 0)) for k in self.clip.get("keyframes", [])])
                    last_key = max(all_times, default=0.0)
                    change = -0.5 if key == "duration_down" else 0.5
                    self.clip["duration"] = max(0.2, last_key, float(self.clip.get("duration", 1.0)) + change)
                    self.time = min(self.time, self.clip["duration"])
                return True
        return True

    def _set_pose(self, pose):
        # Keep the edits in an editor-only overlay so scrubbing before a new
        # keyframe shows the pose currently being authored.
        self._edited_pose = dict(pose)

    def _pose(self):
        edited = getattr(self, "_edited_pose", None)
        if edited is not None:
            return dict(edited)
        return sample_avatar_clip(self.clip, self.time) if self.clip else dict(ZERO_POSE)

    def _snap_time(self, time):
        fps = max(1, int(self.fps))
        return round(float(time) * fps) / fps

    def _ensure_tracks(self, clip):
        """Upgrade old whole-pose keyframes to independent bone tracks."""
        if isinstance(clip.get("tracks"), dict):
            return clip["tracks"]
        tracks = {bone: [] for bone in BONES}
        for frame in clip.get("keyframes", []):
            pose = frame.get("pose", {})
            time = float(frame.get("time", 0.0))
            for bone in BONES:
                tracks[bone].append({"time": time,
                                     "value": _bone_value(pose, bone),
                                     "easing": "linear"})
        clip["tracks"] = tracks
        return tracks

    def _capture(self, bone=None):
        clip = self.clip
        if not clip:
            return
        pose = self._pose()
        tracks = self._ensure_tracks(clip)
        key_time = self._snap_time(self.time)
        bones = [bone] if bone else list(BONES)
        easing = list(EASINGS)[self.easing_index % len(EASINGS)]
        for bone_name in bones:
            track = tracks.setdefault(bone_name, [])
            frame = {"time": round(key_time, 4),
                     "value": float(pose.get(bone_name, 0.0)),
                     "easing": easing}
            existing = next((i for i, old in enumerate(track)
                             if abs(float(old.get("time", -10)) - key_time) < 1e-4), None)
            if existing is None:
                track.append(frame)
            else:
                track[existing] = frame
            track.sort(key=lambda f: float(f.get("time", 0)))
        clip["fps"] = self.fps
        self._edited_pose = None

    def _delete_bone_key(self):
        clip = self.clip
        if not clip:
            return
        tracks = self._ensure_tracks(clip)
        bone = BONES[self.bone_index]
        key_time = self._snap_time(self.time)
        tracks[bone] = [frame for frame in tracks.get(bone, [])
                        if abs(float(frame.get("time", -10)) - key_time) > 1e-4]
