"""
rig_animation.py — Object-based skeletal animation (Roblox-Studio style).

Unlike animation.py's Animator (which flips through sprite-sheet frames),
a Rig animates the actual x/y/rotation of a GROUP of objects over time —
build a character out of parts (torso, arm, leg, ...), pose them, and
keyframe those poses into named clips. Good for anything that isn't a
pre-drawn sprite sheet: procedural walk cycles, attack swings, doors
opening, machinery, cutscene actors, anything made of multiple parts.

Workflow (see rig_ui.py's RigEditorPanel for the editor UI):
  1. Group several objects together (Ctrl+G) — these become the "bones".
  2. Select the Group, press F7 to open the Rig Editor.
  3. Pose the bones by selecting/dragging them in the viewport as usual.
  4. Click "+ Keyframe" to capture that pose at the current time.
  5. Scrub the timeline, pose again, keyframe again.
  6. Trigger playback from a script:
         self.get_component("RigAnimator").play("clip_name")

Concepts:
  RigKeyframe  — one bone's pose (x, y, rotation) at a point in time,
                 stored as an OFFSET from the Group's own x/y (not
                 absolute world coordinates) — this is what lets the
                 same clip play correctly no matter where the rig
                 currently is in the world.
  RigClip      — a named sequence of keyframes per bone (a "track" per
                 bone name), with its own duration/loop.
  RigAnimator  — the runtime player: advances time, samples each bone's
                 track, and writes the interpolated pose onto the actual
                 member objects each frame. Wrapped as a component
                 (RigAnimatorComponent in components.py) so it can be
                 attached to a Group and reached via get_component().
"""

from tween import EASINGS


class RigKeyframe:
    __slots__ = ("time", "x", "y", "rotation", "width", "height", "easing")

    def __init__(self, time, x, y, rotation, width=None, height=None, easing="ease_out"):
        self.time = float(time)
        self.x = float(x)
        self.y = float(y)
        self.rotation = float(rotation)
        # Scale — width/height are OPTIONAL (None = "not keyframed here",
        # so old clips saved before scale support still play back
        # identically). Set them by resizing a bone with the Resize tool
        # before clicking + Keyframe.
        self.width = float(width) if width is not None else None
        self.height = float(height) if height is not None else None
        self.easing = easing

    def to_dict(self):
        d = {"time": self.time, "x": self.x, "y": self.y,
             "rotation": self.rotation, "easing": self.easing}
        if self.width is not None:
            d["width"] = self.width
        if self.height is not None:
            d["height"] = self.height
        return d

    @classmethod
    def from_dict(cls, d):
        return cls(d.get("time", 0.0), d.get("x", 0.0), d.get("y", 0.0),
                   d.get("rotation", 0.0), d.get("width"), d.get("height"),
                   d.get("easing", "ease_out"))


class RigClip:
    """
    A named animation clip. tracks: {bone_name: [RigKeyframe, ...]},
    each bone's list always kept sorted by time. fps is used by the Rig
    Editor for timeline tick marks and snapping when you scrub/keyframe
    — it does NOT limit playback smoothness (interpolation is always
    continuous, independent of fps).
    """

    def __init__(self, name="clip", loop=True, fps=30, duration=0.0):
        self.name = name
        self.loop = loop
        self.fps = fps
        # A timeline needs usable empty space before its last keyframe.  This
        # explicit length lets an artist place a later pose without first
        # fighting a 0.01-second timeline; it remains optional for old saves.
        self.duration_override = max(0.0, float(duration or 0.0))
        self.tracks = {}   # bone_name -> list[RigKeyframe]

    def add_keyframe(self, bone_name, time, x, y, rotation, width=None, height=None, easing="ease_out"):
        track = self.tracks.setdefault(bone_name, [])
        for kf in track:
            if abs(kf.time - time) < 1e-4:
                kf.x, kf.y, kf.rotation = x, y, rotation
                kf.width, kf.height, kf.easing = width, height, easing
                track.sort(key=lambda k: k.time)
                return
        track.append(RigKeyframe(time, x, y, rotation, width, height, easing))
        track.sort(key=lambda k: k.time)

    def remove_keyframe(self, bone_name, time):
        track = self.tracks.get(bone_name)
        if not track:
            return
        self.tracks[bone_name] = [kf for kf in track if abs(kf.time - time) > 1e-4]

    @property
    def duration(self):
        d = 0.0
        for track in self.tracks.values():
            if track:
                d = max(d, track[-1].time)
        return max(d, self.duration_override, 0.01)

    def set_duration(self, duration):
        """Set the editable timeline length without discarding keyframes."""
        last_key = max((track[-1].time for track in self.tracks.values() if track), default=0.0)
        self.duration_override = max(float(duration), last_key, 0.01)

    @property
    def keyframe_count(self):
        return sum(len(t) for t in self.tracks.values())

    def snap_time(self, t):
        """Round a time to the nearest frame boundary at this clip's fps."""
        if self.fps <= 0:
            return t
        return round(t * self.fps) / self.fps

    def bone_names(self):
        return list(self.tracks.keys())

    def sample(self, bone_name, t):
        """Return (x, y, rotation, width, height) — offsets from the
        Group's origin, plus optional absolute scale — for a bone at
        time t, interpolating between the surrounding keyframes with the
        later keyframe's easing curve. width/height are None if scale
        wasn't keyframed here (leaves the bone's size untouched). Returns
        None entirely if this bone has no track in this clip."""
        track = self.tracks.get(bone_name)
        if not track:
            return None
        if len(track) == 1 or t <= track[0].time:
            kf = track[0]
            return kf.x, kf.y, kf.rotation, kf.width, kf.height
        if t >= track[-1].time:
            kf = track[-1]
            return kf.x, kf.y, kf.rotation, kf.width, kf.height
        for i in range(len(track) - 1):
            a, b = track[i], track[i + 1]
            if a.time <= t <= b.time:
                span = max(1e-6, b.time - a.time)
                local_t = (t - a.time) / span
                ease_fn = EASINGS.get(b.easing, EASINGS["ease_out"])
                eased = ease_fn(local_t)
                x = a.x + (b.x - a.x) * eased
                y = a.y + (b.y - a.y) * eased
                # shortest-path rotation interpolation (so 350deg -> 10deg
                # takes the short way around instead of spinning backwards)
                dr = ((b.rotation - a.rotation + 180) % 360) - 180
                rotation = a.rotation + dr * eased
                width = self._blend_scale(a.width, b.width, eased)
                height = self._blend_scale(a.height, b.height, eased)
                return x, y, rotation, width, height
        kf = track[-1]
        return kf.x, kf.y, kf.rotation, kf.width, kf.height

    @staticmethod
    def _blend_scale(a, b, eased):
        """Interpolate an optional scale value — if only one side of the
        pair keyframed a scale, just hold that value instead of snapping
        to/from an untouched size."""
        if a is not None and b is not None:
            return a + (b - a) * eased
        return b if b is not None else a

    def to_dict(self):
        data = {
            "name": self.name, "loop": self.loop, "fps": self.fps,
            "tracks": {b: [kf.to_dict() for kf in kfs] for b, kfs in self.tracks.items()},
        }
        if self.duration_override:
            data["duration"] = self.duration_override
        return data

    @classmethod
    def from_dict(cls, d):
        c = cls(name=d.get("name", "clip"), loop=d.get("loop", True), fps=d.get("fps", 30),
                duration=d.get("duration", 0.0))
        for bone, kfs in d.get("tracks", {}).items():
            c.tracks[bone] = [RigKeyframe.from_dict(k) for k in kfs]
        return c


class RigAnimator:
    """
    The runtime player. One instance lives inside a RigAnimatorComponent,
    attached to a Group. update() is called every frame during Play (see
    physics.py) and writes each bone's interpolated pose onto the actual
    member objects, offset by the Group's own current x/y — so the whole
    rig moves and animates correctly together.
    """

    def __init__(self):
        self.clips = {}          # name -> RigClip
        self.current_clip = None
        self.time = 0.0
        self.is_playing = False
        self.speed = 1.0

    def add_clip(self, clip):
        self.clips[clip.name] = clip

    def remove_clip(self, name):
        self.clips.pop(name, None)
        if self.current_clip == name:
            self.current_clip = None
            self.is_playing = False

    def play(self, name, restart=True):
        if name not in self.clips:
            return
        if self.current_clip == name and self.is_playing and not restart:
            return
        self.current_clip = name
        self.time = 0.0
        self.is_playing = True

    def stop(self):
        self.is_playing = False

    def resume(self):
        if self.current_clip:
            self.is_playing = True

    def apply_pose(self, t, group_obj, world):
        """Write the pose at time t onto the group's members — used both
        by update() during Play, and by the Rig Editor to preview a pose
        while scrubbing outside Play."""
        clip = self.clips.get(self.current_clip)
        if not clip or not group_obj:
            return
        by_name = {o.name: o for o in world.objects}
        gx, gy = group_obj.x, group_obj.y
        for bone_name in clip.bone_names():
            bone = by_name.get(bone_name)
            if bone is None:
                continue
            sample = clip.sample(bone_name, t)
            if sample is None:
                continue
            dx, dy, rot, w, h = sample
            bone.x = gx + dx
            bone.y = gy + dy
            bone.rotation = rot
            if w is not None:
                bone.width = max(1.0, w)
            if h is not None:
                bone.height = max(1.0, h)

    def update(self, dt, group_obj, world):
        if not self.is_playing or not self.current_clip:
            return
        clip = self.clips.get(self.current_clip)
        if not clip:
            return
        self.time += dt * self.speed
        dur = clip.duration
        if self.time > dur:
            if clip.loop:
                self.time %= dur
            else:
                self.time = dur
                self.is_playing = False
        self.apply_pose(self.time, group_obj, world)

    def to_dict(self):
        return {"clips": {n: c.to_dict() for n, c in self.clips.items()}}

    @classmethod
    def from_dict(cls, d):
        a = cls()
        for n, cd in d.get("clips", {}).items():
            a.clips[n] = RigClip.from_dict(cd)
        return a


class RigAnimatorProxy:
    """Safe script-facing wrapper returned by self.get_component('RigAnimator')."""

    def __init__(self, comp):
        self._comp = comp

    def play(self, name, restart=True):
        self._comp.rig.play(name, restart=restart)

    def stop(self):
        self._comp.rig.stop()

    def resume(self):
        self._comp.rig.resume()

    @property
    def current_clip(self):
        return self._comp.rig.current_clip

    @property
    def is_playing(self):
        return self._comp.rig.is_playing

    @property
    def speed(self):
        return self._comp.rig.speed

    @speed.setter
    def speed(self, v):
        self._comp.rig.speed = float(v)

    @property
    def clip_names(self):
        return list(self._comp.rig.clips.keys())

    def has_clip(self, name):
        return name in self._comp.rig.clips

    def __repr__(self):
        return f"<RigAnimator clip={self._comp.rig.current_clip!r} playing={self._comp.rig.is_playing}>"
