"""
animation.py — Asset registry, sprite sheet support, animation clips & animator

Architecture:
  AssetRegistry   — singleton that loads/caches all images
  SpriteSheet     — slices a loaded image into frames (grid or manual rects)
  AnimationClip   — a named sequence of frames with timing
  Animator        — per-object component that plays clips and returns the
                    current frame surface each tick

Scripting API (exposed via ObjectProxy):
  self.animator.play("run")
  self.animator.play("idle", loop=False)
  self.animator.stop()
  self.animator.current_clip   → str
  self.animator.frame          → int
  self.animator.is_playing     → bool
"""

import pygame
import os
import json


# ─── Asset Registry ───────────────────────────────────────────────────────────

class AssetRegistry:
    """Global image cache. Images are loaded once and shared."""

    def __init__(self):
        self._surfaces = {}   # path → pygame.Surface

    def load(self, path):
        """Load (or return cached) a surface from disk. Returns Surface or None."""
        path = os.path.normpath(path)
        if path in self._surfaces:
            return self._surfaces[path]
        if not os.path.exists(path):
            return None
        try:
            surf = pygame.image.load(path).convert_alpha()
            self._surfaces[path] = surf
            return surf
        except Exception as e:
            print(f"[AssetRegistry] Failed to load '{path}': {e}")
            return None

    def unload(self, path):
        path = os.path.normpath(path)
        self._surfaces.pop(path, None)

    def clear(self):
        self._surfaces.clear()

    def all_paths(self):
        return list(self._surfaces.keys())


# Global singleton
ASSETS = AssetRegistry()


# ─── Sprite Sheet ─────────────────────────────────────────────────────────────

class SpriteSheet:
    """
    Slices a single image into a list of frame surfaces.

    Two modes:
      grid   — uniform cells: frame_w × frame_h, optional row/col count
      rects  — manual list of (x, y, w, h) rects
    """

    def __init__(self, path, frame_w=None, frame_h=None,
                 cols=None, rows=None, rects=None):
        self.path = os.path.normpath(path)
        self.frame_w = frame_w
        self.frame_h = frame_h
        self.cols = cols
        self.rows = rows
        self.custom_rects = rects  # list of (x,y,w,h) or None
        self._frames = []          # list of pygame.Surface
        self._loaded = False

    def load(self):
        """Slice the image into frames. Returns True on success."""
        surf = ASSETS.load(self.path)
        if surf is None:
            return False
        self._frames = []

        if self.custom_rects:
            for rx, ry, rw, rh in self.custom_rects:
                frame = pygame.Surface((rw, rh), pygame.SRCALPHA)
                frame.blit(surf, (0, 0), (rx, ry, rw, rh))
                self._frames.append(frame)
        else:
            fw = self.frame_w or surf.get_width()
            fh = self.frame_h or surf.get_height()
            cols = self.cols or (surf.get_width() // fw)
            rows = self.rows or (surf.get_height() // fh)
            for row in range(rows):
                for col in range(cols):
                    frame = pygame.Surface((fw, fh), pygame.SRCALPHA)
                    frame.blit(surf, (0, 0), (col * fw, row * fh, fw, fh))
                    self._frames.append(frame)

        self._loaded = True
        return True

    @property
    def frames(self):
        if not self._loaded:
            self.load()
        return self._frames

    @property
    def frame_count(self):
        return len(self.frames)

    def get_frame(self, index):
        f = self.frames
        if not f:
            return None
        return f[index % len(f)]

    def to_dict(self):
        d = {
            "path": self.path,
            "frame_w": self.frame_w,
            "frame_h": self.frame_h,
            "cols": self.cols,
            "rows": self.rows,
        }
        if self.custom_rects:
            d["rects"] = self.custom_rects
        return d

    @classmethod
    def from_dict(cls, d):
        return cls(
            path=d["path"],
            frame_w=d.get("frame_w"),
            frame_h=d.get("frame_h"),
            cols=d.get("cols"),
            rows=d.get("rows"),
            rects=d.get("rects"),
        )


# ─── Image Sequence ───────────────────────────────────────────────────────────

class ImageSequence:
    """
    A frame source built from a list of individual image files.
    Works exactly like SpriteSheet but each 'frame' is a separate PNG/JPG.

    Supports two ways to add frames:
      1. A list of explicit file paths
      2. A folder path — auto-discovers all image files sorted by name
    """

    IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".bmp", ".gif", ".webp"}

    def __init__(self, paths=None, folder=None):
        self._explicit_paths = [os.path.normpath(p) for p in (paths or [])]
        self.folder = os.path.normpath(folder) if folder else None
        self._frames = []       # list of pygame.Surface
        self._paths = []        # resolved ordered list of paths
        self._loaded = False

    def load(self):
        """Load all frame images. Returns True if at least one frame loaded."""
        self._frames = []
        self._paths = []

        if self.folder and os.path.isdir(self.folder):
            # Auto-discover image files in the folder, sorted by name
            entries = sorted(os.listdir(self.folder))
            for entry in entries:
                ext = os.path.splitext(entry)[1].lower()
                if ext in self.IMAGE_EXTS:
                    self._explicit_paths.append(
                        os.path.normpath(os.path.join(self.folder, entry))
                    )

        for path in self._explicit_paths:
            surf = ASSETS.load(path)
            if surf:
                self._frames.append(surf)
                self._paths.append(path)

        self._loaded = True
        return len(self._frames) > 0

    def add_path(self, path):
        """Add a single image path and load it immediately."""
        path = os.path.normpath(path)
        if path not in self._explicit_paths:
            self._explicit_paths.append(path)
        if self._loaded:
            surf = ASSETS.load(path)
            if surf and path not in self._paths:
                self._frames.append(surf)
                self._paths.append(path)

    def remove_path(self, path):
        path = os.path.normpath(path)
        if path in self._explicit_paths:
            self._explicit_paths.remove(path)
        if path in self._paths:
            idx = self._paths.index(path)
            self._paths.pop(idx)
            self._frames.pop(idx)

    def move_frame(self, idx, direction):
        """Reorder a frame up (-1) or down (+1)."""
        new_idx = idx + direction
        if 0 <= new_idx < len(self._paths):
            self._paths[idx], self._paths[new_idx] = self._paths[new_idx], self._paths[idx]
            self._frames[idx], self._frames[new_idx] = self._frames[new_idx], self._frames[idx]
            self._explicit_paths = list(self._paths)

    @property
    def frames(self):
        if not self._loaded:
            self.load()
        return self._frames

    @property
    def frame_count(self):
        return len(self.frames)

    def get_frame(self, index):
        f = self.frames
        if not f:
            return None
        return f[index % len(f)]

    def to_dict(self):
        return {
            "type": "sequence",
            "paths": list(self._paths or self._explicit_paths),
            "folder": self.folder,
        }

    @classmethod
    def from_dict(cls, d):
        seq = cls(
            paths=d.get("paths", []),
            folder=d.get("folder"),
        )
        seq.load()
        return seq


# ─── Animation Clip ───────────────────────────────────────────────────────────

class AnimationClip:
    """
    A named sequence of frames with timing.
    The frame source can be either a SpriteSheet or an ImageSequence.
    """

    def __init__(self, name, source, frame_indices=None, fps=12.0, loop=True):
        self.name = name
        self.source = source
        self.sheet = source   # alias for backward compat
        self.frame_indices = frame_indices if frame_indices is not None \
                             else list(range(source.frame_count))
        self.fps = fps
        self.loop = loop
        self.frame_events = {}  # frame index -> list of event names

    @property
    def duration(self):
        return len(self.frame_indices) / max(1, self.fps)

    def get_frame_surface(self, frame_pos):
        if not self.frame_indices:
            return None
        idx = self.frame_indices[frame_pos % len(self.frame_indices)]
        return self.source.get_frame(idx)

    def to_dict(self):
        src = self.source
        if isinstance(src, ImageSequence):
            source_dict = src.to_dict()
        else:
            source_dict = {"type": "sheet", **src.to_dict()}
        return {
            "name": self.name,
            "source": source_dict,
            "sheet": source_dict,   # backward compat
            "frame_indices": self.frame_indices,
            "fps": self.fps,
            "loop": self.loop,
            "frame_events": {str(k): list(v) for k, v in self.frame_events.items()},
        }

    @classmethod
    def from_dict(cls, d):
        src_data = d.get("source") or d.get("sheet", {})
        src_type = src_data.get("type", "sheet")
        if src_type == "sequence":
            source = ImageSequence.from_dict(src_data)
        else:
            source = SpriteSheet.from_dict(src_data)
            source.load()
        clip = cls(
            name=d["name"],
            source=source,
            frame_indices=d.get("frame_indices"),
            fps=d.get("fps", 12.0),
            loop=d.get("loop", True),
        )
        clip.frame_events = {
            int(k): ([v] if isinstance(v, str) else list(v))
            for k, v in d.get("frame_events", {}).items()
        }
        return clip


# ─── Animator Component ───────────────────────────────────────────────────────

class Animator:
    """
    Per-Sprite component that manages playback of AnimationClips.

    Usage (from a script):
        self.animator.play("walk")
        self.animator.play("jump", loop=False)
        self.animator.stop()
    """

    def __init__(self):
        self.clips = {}           # name → AnimationClip
        self.current_clip = None  # str name
        self.frame = 0            # current frame position (int)
        self._time = 0.0          # accumulator
        self.is_playing = False
        self._loop = True
        self._finished = False    # True after a non-looping clip ends
        self.transitions = {}     # (from_clip or "*", trigger) -> target clip
        self._pending_events = []
        # Static single-image mode (no sheet)
        self._static_surface = None
        self._flip_h = False
        self._flip_v = False

    # ── Clip management ───────────────────────────────────────────────────────

    def add_clip(self, clip):
        self.clips[clip.name] = clip
        # Auto-play if nothing is currently playing
        if not self.is_playing or self.current_clip is None:
            self.play(clip.name)

    def remove_clip(self, name):
        self.clips.pop(name, None)
        if self.current_clip == name:
            # Switch to another clip if available
            remaining = list(self.clips.keys())
            if remaining:
                self.play(remaining[0])
            else:
                self.current_clip = None
                self.is_playing = False

    # ── Playback ──────────────────────────────────────────────────────────────

    def play(self, name, loop=None):
        """Start playing a clip. If already playing the same clip, no restart."""
        if name not in self.clips:
            return
        if self.current_clip == name and self.is_playing:
            return
        self.current_clip = name
        clip = self.clips[name]
        self.frame = 0
        self._time = 0.0
        self.is_playing = True
        self._finished = False
        self._loop = loop if loop is not None else clip.loop
        self._queue_frame_events(clip, 0)

    def play_from(self, name, frame, loop=None):
        """Start playing from a specific frame."""
        if name not in self.clips:
            return
        clip = self.clips[name]
        self.current_clip = name
        self.frame = max(0, min(int(frame), len(clip.frame_indices) - 1))
        self._time = 0.0
        self.is_playing = True
        self._finished = False
        self._loop = loop if loop is not None else clip.loop
        self._queue_frame_events(clip, self.frame)

    def stop(self):
        self.is_playing = False

    def resume(self):
        if self.current_clip:
            self.is_playing = True

    def set_frame(self, frame):
        self.frame = frame
        self._time = 0.0
        if self.current_clip in self.clips:
            self._queue_frame_events(self.clips[self.current_clip], self.frame)

    def add_transition(self, trigger, target_clip, from_clip="*"):
        if target_clip in self.clips:
            self.transitions[(str(from_clip or "*"), str(trigger))] = str(target_clip)

    def trigger(self, name):
        target = self.transitions.get((self.current_clip, str(name)))
        if target is None:
            target = self.transitions.get(("*", str(name)))
        if target is None:
            return False
        self.play(target)
        return True

    def add_event(self, clip_name, frame, event_name):
        clip = self.clips.get(clip_name)
        if clip is None or not clip.frame_indices:
            return False
        frame = max(0, min(int(frame), len(clip.frame_indices) - 1))
        clip.frame_events.setdefault(frame, []).append(str(event_name))
        return True

    def remove_event(self, clip_name, frame, event_name=None):
        clip = self.clips.get(clip_name)
        if clip is None:
            return False
        frame = int(frame)
        events = clip.frame_events.get(frame, [])
        if event_name is None:
            clip.frame_events.pop(frame, None)
        elif event_name in events:
            events.remove(event_name)
            if not events:
                clip.frame_events.pop(frame, None)
        else:
            return False
        return True

    def _queue_frame_events(self, clip, frame):
        for event_name in clip.frame_events.get(int(frame), []):
            self._pending_events.append((clip.name, int(frame), str(event_name)))

    # ── Per-frame update ──────────────────────────────────────────────────────

    def update(self, dt):
        """Advance animation by dt seconds. Call every frame."""
        events = self._pending_events
        self._pending_events = []
        if not self.is_playing or not self.current_clip:
            return events
        clip = self.clips.get(self.current_clip)
        if not clip or not clip.frame_indices:
            return events

        self._time += dt
        spf = 1.0 / max(1, clip.fps)   # seconds per frame

        while self._time >= spf:
            self._time -= spf
            self.frame += 1
            if self.frame >= len(clip.frame_indices):
                if self._loop:
                    self.frame = 0
                else:
                    self.frame = len(clip.frame_indices) - 1
                    self.is_playing = False
                    self._finished = True
                    break
            self._queue_frame_events(clip, self.frame)
        events.extend(self._pending_events)
        self._pending_events = []
        return events

    # ── Current frame surface ─────────────────────────────────────────────────

    def get_surface(self, target_w=None, target_h=None):
        """Return the current frame surface, optionally scaled to (target_w, target_h).
        Priority: active clip > static image > None.
        """
        surf = None

        # Clips take priority over static image
        if self.current_clip and self.current_clip in self.clips:
            clip = self.clips[self.current_clip]
            surf = clip.get_frame_surface(self.frame)

        # Fallback: static single image (set via load_image / set_static_image)
        if surf is None and self._static_surface:
            surf = self._static_surface

        if surf is None:
            return None

        # Flip (done before scaling so we don't lose quality)
        if self._flip_h or self._flip_v:
            surf = pygame.transform.flip(surf, self._flip_h, self._flip_v)

        # Scale only if dimensions are provided and differ from source
        if target_w is not None and target_h is not None:
            w, h = max(1, int(target_w)), max(1, int(target_h))
            if surf.get_size() != (w, h):
                surf = pygame.transform.scale(surf, (w, h))

        return surf

    def set_static_image(self, path):
        """Display a single image (no animation)."""
        surf = ASSETS.load(path)
        self._static_surface = surf

    def set_flip(self, horizontal=False, vertical=False):
        self._flip_h = horizontal
        self._flip_v = vertical

    # ── Serialization ─────────────────────────────────────────────────────────

    def to_dict(self):
        return {
            "clips": {name: clip.to_dict() for name, clip in self.clips.items()},
            "current_clip": self.current_clip,
            "flip_h": self._flip_h,
            "flip_v": self._flip_v,
            "transitions": [
                {"from": source, "trigger": trigger, "to": target}
                for (source, trigger), target in self.transitions.items()
            ],
        }

    @classmethod
    def from_dict(cls, d):
        a = cls()
        for name, cd in d.get("clips", {}).items():
            try:
                clip = AnimationClip.from_dict(cd)
                a.clips[name] = clip
            except Exception as e:
                print(f"[Animator] Could not restore clip '{name}': {e}")
        a.current_clip = d.get("current_clip")
        a._flip_h = d.get("flip_h", False)
        a._flip_v = d.get("flip_v", False)
        for entry in d.get("transitions", []):
            a.add_transition(entry.get("trigger", ""), entry.get("to", ""),
                             entry.get("from", "*"))
        return a


# ─── Animator Script Proxy ────────────────────────────────────────────────────

class AnimatorProxy:
    """
    Safe wrapper around Animator exposed to scripts.
    Prevents scripts from doing anything dangerous with the animator.
    """

    def __init__(self, animator):
        self._a = animator

    # Playback
    def play(self, name, loop=None):           self._a.play(name, loop=loop)
    def play_from(self, name, frame, loop=None): self._a.play_from(name, frame, loop=loop)
    def stop(self):                             self._a.stop()
    def resume(self):                           self._a.resume()
    def set_frame(self, f):                     self._a.set_frame(f)
    def set_flip(self, h=False, v=False):       self._a.set_flip(h, v)
    def add_transition(self, trigger, target, from_clip="*"):
        self._a.add_transition(trigger, target, from_clip)
    def trigger(self, name):                    return self._a.trigger(name)
    def add_event(self, clip, frame, name):     return self._a.add_event(clip, frame, name)
    def remove_event(self, clip, frame, name=None):
        return self._a.remove_event(clip, frame, name)

    @property
    def current_clip(self):   return self._a.current_clip
    @property
    def frame(self):          return self._a.frame
    @property
    def is_playing(self):     return self._a.is_playing
    @property
    def finished(self):       return self._a._finished
    @property
    def clip_names(self):     return list(self._a.clips.keys())

    def has_clip(self, name): return name in self._a.clips
    @property
    def transitions(self):
        return [{"from": a, "trigger": b, "to": c}
                for (a, b), c in self._a.transitions.items()]

    def __repr__(self):
        return f"<Animator clip={self._a.current_clip!r} frame={self._a.frame}>"
