"""
objects.py — Game object class definitions
Defines all placeable objects: Part, Sprite, Camera, and UI objects
"""

import pygame
import math
import os
import copy
from typing import Any, ClassVar, Dict, List, Optional, Tuple, TYPE_CHECKING

if TYPE_CHECKING:
    from components import ComponentList
    from animation import Animator, SpriteSheet


def _load_prefab_fields(obj: "GameObject", data: dict) -> "GameObject":
    """Restore prefab instance-tracking fields onto `obj` from a saved
    dict — shared by every object type's from_dict() since none of them
    call GameObject.from_dict() directly (each fully reimplements
    deserialization for its own constructor signature)."""
    obj.prefab_name = data.get("prefab_name")
    obj.prefab_overrides = copy.deepcopy(data.get("prefab_overrides", {}))
    obj.prefab_member_key = data.get("prefab_member_key")
    obj.prefab_member_map = copy.deepcopy(data.get("prefab_member_map", {}))
    return obj


def _load_hierarchy_fields(obj: "GameObject", data: dict) -> "GameObject":
    """Restore generic parent/child hierarchy data (see World's
    transform-inheritance system) — the children NAME list and each
    child's stored LOCAL offset relative to this object. `.parent`
    itself is a live object reference, rebuilt separately by
    World._relink_group_parents() once every object in the scene
    exists (a name can't be resolved to an object mid-load)."""
    if "children" in data:
        obj.children = list(data.get("children", []))
    elif not hasattr(obj, "children") or obj.children is None:
        obj.children = []
    obj.child_local = copy.deepcopy(data.get("child_local", {}))
    return obj


class GameObject:
    """Base class for all game world objects."""

    _id_counter: ClassVar[int] = 0
    
    def __init__(self, name: str = "Object", x: float = 100, y: float = 100,
                 width: float = 100, height: float = 100) -> None:
        GameObject._id_counter += 1
        self.id: int = GameObject._id_counter
        self.name: str = name
        self.x: float = float(x)
        self.y: float = float(y)
        self.width: float = float(width)
        self.height: float = float(height)
        self.color: Tuple[int, int, int] = (100, 149, 237)  # cornflower blue default
        self.rotation: float = 0.0
        self.visible: bool = True
        self.z_index: int = 0
        # Depth-participating objects (top-down games): when True, draw
        # order within the same z_index band follows foot position
        # (y + height) instead of list order — the player renders behind
        # a tree when standing above it and in front when below.
        self.y_sorted: bool = False
        self.locked: bool = False
        self.parent: Optional["GameObject"] = None
        self.children: List[str] = []
        # ── True parent/child hierarchy transform inheritance ───────────────────
        # child_local  — {child_name: {"x","y","rotation","width","height",
        #                 "parent_w","parent_h"}}: each child's position/
        #                 rotation/size stored RELATIVE to THIS object, captured
        #                 at the moment it was (re)parented. World.sync_
        #                 hierarchy_transform() uses this every frame to drive
        #                 children from the parent's current x/y/rotation/
        #                 width/height (position, rotation, AND scale all
        #                 inherit), pivoting around the parent's origin — or,
        #                 if the parent itself didn't move, to refresh a
        #                 child's stored offset from wherever it currently is
        #                 (so a child moved independently — by its own script,
        #                 physics, or a manual drag — doesn't get snapped back).
        # _last_transform — runtime-only cache (never serialized) used to
        #                 detect whether THIS object's own transform changed
        #                 since the last sync pass.
        self.child_local: dict = {}
        self._last_transform: Optional[tuple] = None
        self.physics_enabled: bool = False
        self.collidable: bool = True   # set False for backgrounds/maps that shouldn't block anything
        self.velocity_x: float = 0.0
        self.velocity_y: float = 0.0
        self.object_type: str = "Object"
        self.script: str = ""   # Python script source (legacy single script — kept for compat)
        # Custom script-declared properties
        self.props: dict = {}
        # Component system — multiple named scripts per object
        from components import ComponentList
        self.components: "ComponentList" = ComponentList()

        # ── Prefab instance tracking (see prefab_manager.py) ────────────────────
        # prefab_name       — name of the prefab this object is an instance
        #                     of, or None for a plain (non-prefab) object.
        # prefab_overrides  — {prop_name: value} for properties this SPECIFIC
        #                     instance has deliberately customized; these
        #                     survive "Update All Instances".
        # prefab_member_key — if this object is a member of a prefab's Group
        #                     (not the root), the name it had inside the
        #                     prefab template — used to re-match it on update.
        # prefab_member_map — root objects only: {member_key: current world
        #                     object name} so updating can find/replace them.
        self.prefab_name: Optional[str] = None
        self.prefab_overrides: dict = {}
        self.prefab_member_key: Optional[str] = None
        self.prefab_member_map: dict = {}

    def get_rect(self) -> pygame.Rect:
        """Return pygame.Rect for this object (unrotated bounding box)."""
        return pygame.Rect(int(self.x), int(self.y), int(self.width), int(self.height))

    # ── Center-based positioning (x/y themselves stay top-left — see
    # get_rect/physics/renderer/hierarchy, which all assume that — but
    # these give you a way to read/set the object's CENTER directly
    # without needing to do the width/2, height/2 math yourself every
    # time. Setting center_x/center_y just moves x/y under the hood, so
    # everything else in the engine keeps working exactly as before.
    @property
    def center_x(self) -> float:
        return self.x + self.width / 2

    @center_x.setter
    def center_x(self, value: float) -> None:
        self.x = float(value) - self.width / 2

    @property
    def center_y(self) -> float:
        return self.y + self.height / 2

    @center_y.setter
    def center_y(self, value: float) -> None:
        self.y = float(value) - self.height / 2

    def set_center(self, cx: float, cy: float) -> None:
        """Position this object so its CENTER (not its top-left corner)
        lands at (cx, cy) in world space."""
        self.x = float(cx) - self.width / 2
        self.y = float(cy) - self.height / 2

    def contains_point(self, px: float, py: float) -> bool:
        """Check if a world-space point is inside this object — accounts
        for rotation (matches the same rotation the renderer draws and
        physics.py's collider uses), not just the unrotated box."""
        rotation = getattr(self, "rotation", 0.0)
        if not rotation:
            return (self.x <= px <= self.x + self.width and
                    self.y <= py <= self.y + self.height)
        cx = self.x + self.width / 2
        cy = self.y + self.height / 2
        rad = math.radians(rotation)
        cos_a, sin_a = math.cos(rad), math.sin(rad)
        dx, dy = px - cx, py - cy
        # Inverse-rotate the point into the object's local (unrotated)
        # space, then it's a plain axis-aligned bounds check.
        lx = dx * cos_a + dy * sin_a
        ly = -dx * sin_a + dy * cos_a
        return (-self.width / 2 <= lx <= self.width / 2 and
                -self.height / 2 <= ly <= self.height / 2)

    def to_dict(self) -> dict:
        """Serialize to dictionary for JSON saving."""
        return {
            "type": self.object_type,
            "id": self.id,
            "name": self.name,
            "x": self.x,
            "y": self.y,
            "width": self.width,
            "height": self.height,
            "color": list(self.color),
            "rotation": self.rotation,
            "visible": self.visible,
            "z_index": self.z_index,
            "y_sorted": self.y_sorted,
            "locked": self.locked,
            "physics_enabled": self.physics_enabled,
            "collidable": self.collidable,
            "script": self.script,
            "props": self.props,
            "components": self.components.to_list(),
            "prefab_name": self.prefab_name,
            "prefab_overrides": self.prefab_overrides,
            "prefab_member_key": self.prefab_member_key,
            "prefab_member_map": self.prefab_member_map,
            "children": list(self.children),
            "child_local": self.child_local,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "GameObject":
        """Base deserialization — subclasses override this."""
        obj = cls(
            name=data.get("name", "Object"),
            x=data.get("x", 0),
            y=data.get("y", 0),
            width=data.get("width", 100),
            height=data.get("height", 100),
        )
        obj.color = tuple(data.get("color", [100, 149, 237]))
        obj.rotation = data.get("rotation", 0.0)
        obj.visible = data.get("visible", True)
        obj.z_index = data.get("z_index", 0)
        obj.y_sorted = data.get("y_sorted", False)
        obj.locked = data.get("locked", False)
        obj.physics_enabled = data.get("physics_enabled", False)
        obj.collidable      = data.get("collidable", True)
        obj.script = data.get("script", "")
        obj.props  = copy.deepcopy(data.get("props", {}))
        from components import ComponentList
        obj.components = ComponentList.from_list(data.get("components", []))
        _load_prefab_fields(obj, data)
        _load_hierarchy_fields(obj, data)
        return obj

    def copy(self) -> "GameObject":
        """Return a shallow copy of this object with a new id/name."""
        data = self.to_dict()
        data["name"] = self.name + "_copy"
        return self.__class__.from_dict(data)


class Part(GameObject):
    """A colored shape — the most basic building block. shape can be
    "rectangle" (default), "circle", "triangle", or "hexagon". The shape
    is purely visual — collision always uses the rectangular bounding box
    (x, y, width, height), the same as before, regardless of shape."""

    SHAPES: ClassVar[Tuple[str, ...]] = ("rectangle", "circle", "triangle", "hexagon")

    def __init__(self, name: str = "Part", x: float = 100, y: float = 100,
                 width: float = 100, height: float = 50) -> None:
        super().__init__(name, x, y, width, height)
        self.color = (66, 135, 245)
        self.object_type = "Part"
        self.shape: str = "rectangle"

    def to_dict(self) -> dict:
        d = super().to_dict()
        d["type"] = "Part"
        d["shape"] = self.shape
        return d

    @classmethod
    def from_dict(cls, data: dict) -> "Part":
        obj = cls(
            name=data.get("name", "Part"),
            x=data.get("x", 0),
            y=data.get("y", 0),
            width=data.get("width", 100),
            height=data.get("height", 50),
        )
        obj.color = tuple(data.get("color", [66, 135, 245]))
        obj.shape = data.get("shape", "rectangle")
        obj.rotation = data.get("rotation", 0.0)
        obj.visible = data.get("visible", True)
        obj.z_index = data.get("z_index", 0)
        obj.y_sorted = data.get("y_sorted", False)
        obj.locked = data.get("locked", False)
        obj.physics_enabled = data.get("physics_enabled", False)
        obj.collidable      = data.get("collidable", True)
        obj.script = data.get("script", "")
        obj.props  = copy.deepcopy(data.get("props", {}))
        from components import ComponentList
        obj.components = ComponentList.from_list(data.get("components", []))
        _load_prefab_fields(obj, data)
        _load_hierarchy_fields(obj, data)
        return obj

    def copy(self) -> "Part":
        data = self.to_dict()
        data["name"] = self.name + "_copy"
        return Part.from_dict(data)


class Sprite(GameObject):
    """
    A rectangle that displays images and animations.
    Supports:
      - Single image (image_path)
      - Sprite sheet animation via an Animator component
    """
    
    def __init__(self, name: str = "Sprite", x: float = 100, y: float = 100,
                 width: float = 64, height: float = 64) -> None:
        super().__init__(name, x, y, width, height)
        self.color = (230, 100, 60)
        self.image_path: str = ""
        self._surface: Optional[Any] = None
        self.object_type = "Sprite"
        # Animation component
        from animation import Animator
        self.animator: "Animator" = Animator()
        self._flip_h: bool = False
        self._flip_v: bool = False

    def load_image(self, path: str) -> bool:
        """Load a single static image from disk."""
        if os.path.exists(path):
            try:
                self._surface = pygame.image.load(path).convert_alpha()
                self.image_path = path
                # Only set as animator static image if there are no animation clips.
                # Clips always take priority — don't override them with a static image.
                if not self.animator.clips:
                    self.animator.set_static_image(path)
                return True
            except Exception:
                self._surface = None
        return False

    def get_surface(self) -> Optional[Any]:
        """Return the current frame surface (raw, unscaled).
        The renderer scales it to the correct screen size.
        """
        # Try animator first (clips or static image)
        surf = self.animator.get_surface()  # no scaling — raw frame
        if surf:
            return surf
        # Fallback to the directly loaded _surface
        if self._surface:
            return self._surface
        return None

    def update_animation(self, dt: float) -> None:
        """Call every frame (in both editor preview and play mode)."""
        events = self.animator.update(dt)
        if events:
            import builtins as _bt
            runner = getattr(_bt, "_engine_scripts", None)
            if runner is not None:
                for clip_name, frame, event_name in events:
                    runner.call_fn_on_obj(self, "on_animation_event",
                                          clip_name, frame, event_name)

    def to_dict(self) -> dict:
        d = super().to_dict()
        d["type"] = "Sprite"
        d["image_path"] = self.image_path
        d["animator"] = self.animator.to_dict()
        d["flip_h"] = self._flip_h
        d["flip_v"] = self._flip_v
        return d

    @classmethod
    def from_dict(cls, data: dict) -> "Sprite":
        obj = cls(
            name=data.get("name", "Sprite"),
            x=data.get("x", 0),
            y=data.get("y", 0),
            width=data.get("width", 64),
            height=data.get("height", 64),
        )
        obj.color = tuple(data.get("color", [230, 100, 60]))
        obj.rotation = data.get("rotation", 0.0)
        obj.visible = data.get("visible", True)
        obj.z_index = data.get("z_index", 0)
        obj.y_sorted = data.get("y_sorted", False)
        obj.locked = data.get("locked", False)
        obj.physics_enabled = data.get("physics_enabled", False)
        obj.collidable      = data.get("collidable", True)
        obj.script = data.get("script", "")
        obj.props  = copy.deepcopy(data.get("props", {}))
        obj._flip_h = data.get("flip_h", False)
        obj._flip_v = data.get("flip_v", False)
        path = data.get("image_path", "")
        if path:
            obj.load_image(path)
        # Restore animator clips
        anim_data = data.get("animator")
        if anim_data:
            from animation import Animator
            obj.animator = Animator.from_dict(anim_data)
            # Re-load sheet images
            for clip in obj.animator.clips.values():
                clip.sheet.load()
            if anim_data.get("current_clip"):
                obj.animator.play(anim_data["current_clip"])
        from components import ComponentList
        obj.components = ComponentList.from_list(data.get("components", []))
        _load_prefab_fields(obj, data)
        _load_hierarchy_fields(obj, data)
        return obj

    def copy(self) -> "Sprite":
        data = self.to_dict()
        data["name"] = self.name + "_copy"
        return Sprite.from_dict(data)


class Camera(GameObject):
    """
    Controls the viewport during play mode.

    Properties:
      follow_target   — name of object to follow (str, or "" for none)
      follow_speed    — lerp speed when following (0=instant, higher=slower lag)
      follow_offset_x — horizontal offset from target center
      follow_offset_y — vertical offset from target center
      deadzone_w      — horizontal pixels target can move before camera moves
      deadzone_h      — vertical pixels target can move before camera moves
      zoom            — camera zoom level (1.0 = normal)
      zoom_speed      — how fast zoom transitions happen (lerp)
      bounds_enabled  — clamp camera within world bounds
      bounds_x/y/w/h  — world-space bounding box the camera stays inside
      shake_intensity — current screen shake amount (set by script)
      shake_decay     — how fast shake fades per second

    In editor mode the Camera icon is shown at its world position.
    In play mode the renderer syncs its cam_x/cam_y to this camera.
    """

    def __init__(self, name: str = "Camera", x: float = 0, y: float = 0) -> None:
        super().__init__(name, x, y, 32, 32)
        self.color = (255, 220, 50)
        self.object_type = "Camera"
        self.locked = False  # allow moving camera in editor

        # Follow settings
        self.follow_target: str   = ""     # object name to follow
        self.follow_speed: float  = 5.0    # lerp factor (units/s); 0 = instant snap
        self.follow_offset_x: float = 0.0
        self.follow_offset_y: float = 0.0

        # Dead zone (pixels in world space; camera only moves when target leaves zone)
        self.deadzone_w: float = 0.0
        self.deadzone_h: float = 0.0

        # Zoom
        self._zoom: float       = 1.0
        self.zoom_speed: float  = 3.0   # lerp speed for zoom transitions
        self._zoom_target: float = 1.0  # desired zoom (lerped to)
        self._last_synced_zoom: float = 1.0  # zoom as of the end of the last update() call

        # World bounds clamping
        self.bounds_enabled: bool = False
        self.bounds_x: float = 0.0
        self.bounds_y: float = 0.0
        self.bounds_w: float = 2000.0
        self.bounds_h: float = 2000.0

        # Screen shake
        self.shake_intensity: float = 0.0
        self.shake_decay: float     = 8.0   # intensity lost per second
        self._shake_offset_x: float = 0.0
        self._shake_offset_y: float = 0.0

    # ── Zoom property ───────────────────────────────────────────────────────
    # A script setting world.camera.zoom = X directly needs that to stick —
    # without this, the very next frame's smoothing lerp in update() would
    # see self.zoom no longer matches _zoom_target and pull it right back.
    @property
    def zoom(self) -> float:
        return self._zoom

    @zoom.setter
    def zoom(self, value: float) -> None:
        self._zoom = float(value)
        self._zoom_target = float(value)

    # ── Runtime update (called every frame in play mode) ──────────────────────

    def update(self, dt: float, world, vp_w: float, vp_h: float) -> Tuple[float, float, float]:
        """
        Update camera position. Call every frame during play.
        Returns (cam_x, cam_y, zoom) for the renderer.
        """
        import random, math as _math

        # ── Follow target ─────────────────────────────────────────────────────
        following = False
        if self.follow_target:
            target = next((o for o in world.objects
                           if o.name == self.follow_target), None)
            if target:
                following = True
                # Target center in world space
                tx = target.x + target.width  / 2 + self.follow_offset_x
                ty = target.y + target.height / 2 + self.follow_offset_y

                # Camera center (what world point should be at the viewport
                # center). vp_w/vp_h are SCREEN pixels — the viewport only
                # covers vp_w/zoom world units, so this has to divide by
                # zoom or it's only correct at zoom == 1.0. Left unfixed,
                # this made the camera follow progressively the wrong point
                # the further you zoomed — exactly the "drifts toward a
                # corner when I zoom" symptom.
                z = self._zoom if self._zoom > 0 else 1.0
                cam_cx = self.x + (vp_w / 2) / z
                cam_cy = self.y + (vp_h / 2) / z

                dx = tx - cam_cx
                dy = ty - cam_cy

                # Deadzone — only move camera if target left the dead zone
                move_x = abs(dx) > self.deadzone_w / 2
                move_y = abs(dy) > self.deadzone_h / 2

                if move_x or move_y:
                    if self.follow_speed <= 0:
                        # Instant snap
                        if move_x: self.x += dx
                        if move_y: self.y += dy
                    else:
                        t = min(1.0, self.follow_speed * dt)
                        if move_x: self.x += dx * t
                        if move_y: self.y += dy * t

        # ── Zoom lerp ─────────────────────────────────────────────────────────
        # old_zoom is the zoom as of the END of last frame — not self._zoom
        # right now, which may have already jumped if a script set
        # camera.zoom directly sometime since then (that assignment isn't
        # a gradual change WITHIN this update() call, so capturing it here
        # instead of at the top is what makes recentering catch it too).
        old_zoom = self._last_synced_zoom
        if abs(self._zoom - self._zoom_target) > 0.001:
            t = min(1.0, self.zoom_speed * dt)
            self._zoom += (self._zoom_target - self._zoom) * t
        else:
            self._zoom = self._zoom_target

        # Re-anchor on the viewport CENTER when zoom changes, instead of
        # leaving self.x/y (the top-left corner) untouched, which makes
        # everything visibly zoom away from the corner instead.
        #
        # BUT only when there's no active follow target: the follow-target
        # block above already fully repositions self.x/y around the
        # target every single frame using the current zoom (that's what
        # the z = self._zoom fix does) — applying THIS shift on top of
        # that double-corrects and overshoots, which is what was actually
        # causing the drift-toward-a-corner even after the first fix.
        if not following and self._zoom != old_zoom and old_zoom > 0 and self._zoom > 0:
            self.x += (vp_w / 2) * (1.0/old_zoom - 1.0/self._zoom)
            self.y += (vp_h / 2) * (1.0/old_zoom - 1.0/self._zoom)
        self._last_synced_zoom = self._zoom

        # ── World bounds ──────────────────────────────────────────────────────
        if self.bounds_enabled:
            z = self._zoom if self._zoom > 0 else 1.0
            visible_w = vp_w / z
            visible_h = vp_h / z
            self.x = max(self.bounds_x,
                         min(self.bounds_x + self.bounds_w - visible_w, self.x))
            self.y = max(self.bounds_y,
                         min(self.bounds_y + self.bounds_h - visible_h, self.y))

        # ── Screen shake ──────────────────────────────────────────────────────
        if self.shake_intensity > 0:
            self._shake_offset_x = (random.random() * 2 - 1) * self.shake_intensity
            self._shake_offset_y = (random.random() * 2 - 1) * self.shake_intensity
            self.shake_intensity = max(0.0, self.shake_intensity - self.shake_decay * dt)
        else:
            self._shake_offset_x = 0.0
            self._shake_offset_y = 0.0

        cam_x = self.x + self._shake_offset_x
        cam_y = self.y + self._shake_offset_y
        return cam_x, cam_y, self.zoom

    def set_zoom(self, zoom: float, instant: bool = False) -> None:
        """Set target zoom. If instant=True, skips lerp."""
        self._zoom_target = max(0.1, float(zoom))
        if instant:
            self._zoom = self._zoom_target

    def shake(self, intensity: float = 8.0, duration: Optional[float] = None) -> None:
        """Trigger a screen shake effect. If duration (seconds) is given,
        shake_decay is set so the shake fades to zero over exactly that
        long — e.g. self.shake(10, 0.5) for a short punchy shake, or
        world.camera.shake(6, 2.0) for a longer rumble."""
        self.shake_intensity = intensity
        if duration and duration > 0:
            self.shake_decay = intensity / duration

    # ── Serialization ─────────────────────────────────────────────────────────

    def to_dict(self) -> dict:
        d = super().to_dict()
        d["type"] = "Camera"
        d["follow_target"]   = self.follow_target
        d["follow_speed"]    = self.follow_speed
        d["follow_offset_x"] = self.follow_offset_x
        d["follow_offset_y"] = self.follow_offset_y
        d["deadzone_w"]      = self.deadzone_w
        d["deadzone_h"]      = self.deadzone_h
        d["zoom"]            = self.zoom
        d["zoom_speed"]      = self.zoom_speed
        d["bounds_enabled"]  = self.bounds_enabled
        d["bounds_x"]        = self.bounds_x
        d["bounds_y"]        = self.bounds_y
        d["bounds_w"]        = self.bounds_w
        d["bounds_h"]        = self.bounds_h
        d["shake_decay"]     = self.shake_decay
        return d

    @classmethod
    def from_dict(cls, data: dict) -> "Camera":
        obj = cls(
            name=data.get("name", "Camera"),
            x=data.get("x", 0),
            y=data.get("y", 0),
        )
        obj.follow_target   = data.get("follow_target", "")
        obj.follow_speed    = data.get("follow_speed", 5.0)
        obj.follow_offset_x = data.get("follow_offset_x", 0.0)
        obj.follow_offset_y = data.get("follow_offset_y", 0.0)
        obj.deadzone_w      = data.get("deadzone_w", 0.0)
        obj.deadzone_h      = data.get("deadzone_h", 0.0)
        obj.zoom            = data.get("zoom", 1.0)
        obj._last_synced_zoom = obj.zoom
        obj.zoom_speed      = data.get("zoom_speed", 3.0)
        obj.bounds_enabled  = data.get("bounds_enabled", False)
        obj.bounds_x        = data.get("bounds_x", 0.0)
        obj.bounds_y        = data.get("bounds_y", 0.0)
        obj.bounds_w        = data.get("bounds_w", 2000.0)
        obj.bounds_h        = data.get("bounds_h", 2000.0)
        obj.shake_decay     = data.get("shake_decay", 8.0)
        obj.script          = data.get("script", "")
        _load_prefab_fields(obj, data)
        _load_hierarchy_fields(obj, data)
        return obj

    def copy(self) -> "Camera":
        return Camera.from_dict(self.to_dict())


class Group(GameObject):
    """
    A container that holds other world objects as children — like
    Roblox's Model or a folder. Purely organizational: it isn't rendered
    and doesn't collide with anything. Moving a Group moves everything
    inside it together (handled in engine.py's viewport drag code).

    obj.children holds the member object NAMES (same pattern UIPanel
    already uses for its children).
    """

    def __init__(self, name: str = "Group", x: float = 100, y: float = 100,
                 width: float = 1, height: float = 1) -> None:
        super().__init__(name, x, y, width, height)
        self.object_type = "Group"
        self.collidable = False
        self.visible = True   # visible=False would hide it in the Explorer too

    def to_dict(self) -> dict:
        d = super().to_dict()
        d["type"] = "Group"
        d["children"] = list(self.children)
        return d

    @classmethod
    def from_dict(cls, data: dict) -> "Group":
        obj = cls(
            name=data.get("name", "Group"),
            x=data.get("x", 0),
            y=data.get("y", 0),
            width=data.get("width", 1),
            height=data.get("height", 1),
        )
        obj.children   = data.get("children", [])
        obj.locked     = data.get("locked", False)
        obj.script     = data.get("script", "")
        obj.props      = copy.deepcopy(data.get("props", {}))
        from components import ComponentList
        obj.components = ComponentList.from_list(data.get("components", []))
        _load_prefab_fields(obj, data)
        _load_hierarchy_fields(obj, data)
        return obj

    def copy(self) -> "Group":
        """A shallow copy — children are NOT duplicated here (they'd end
        up pointing at the same shared member objects as the original).
        Group-aware duplication (which clones the members too) lives in
        World.duplicate_object() and the spawn() script function."""
        d = self.to_dict()
        d["name"] = self.name + "_copy"
        d["children"] = []
        return Group.from_dict(d)


class Tilemap(GameObject):
    """
    A grid of tiles drawn from a tileset sprite sheet — the efficient way
    to build platformer/RPG/strategy levels instead of placing hundreds
    of individual Parts.

    Multi-layer: tiles live in self.layers, an ordered list of
        {"name": str, "visible": bool, "tile_data": [int, ...],
         "terrain_data": [str|None, ...]}
    dicts, drawn bottom-to-top (see renderer.py). Each tile_data is a
    flat, row-major list of ints (length columns*rows); -1 means "empty"
    (nothing drawn there). Tile ids index into the tileset image sliced
    into tile_size x tile_size cells, left-to-right then top-to-bottom
    (same convention as animation.SpriteSheet).

    Autotiling / terrain painting: self.terrains maps a terrain name to
    a small rule table:
        {"rules": {bitmask(0-15): tile_id}, "default_tile": int, "color": (r,g,b)}
    The bitmask records which of the 4 orthogonal neighbors (N=1,E=2,
    S=4,W=8) belong to the SAME terrain — map edges count as "same" so
    terrain doesn't show a border at the map boundary. Painting a cell
    with paint_terrain() recomputes that bitmask for the cell AND its
    same-terrain neighbors (their edges may now look different) and
    writes the matching tile id from the rule table (falling back to
    default_tile if that exact combination has no rule assigned yet).
    terrain_data is a PARALLEL array to tile_data (per layer) that
    remembers which terrain (if any) painted each cell, independent of
    the resulting visual tile id, so the bitmask can always be
    recomputed later (e.g. after a neighbor changes).

    Animated tiles: self.animated_tiles maps a "key" tile id to
        {"frames": [tile_id, ...], "fps": float}
    Any layer cell painted with that key tile id will cycle through the
    frame tile ids over time (in both the editor preview and Play) —
    see get_frame().

    Script access (always operates on layer 0 unless a layer index is
    given — layer 0 is the bottom/base layer, matching what most scripts
    care about, e.g. ground collision):
        self.get_tile(col, row, layer=0)          -> int
        self.set_tile(col, row, tile_id, layer=0) -> None

    Old single-layer saves (a flat "tile_data" list) still load fine —
    they become a single-layer map with no terrain/animation data.
    """

    _width: float
    _height: float

    def __init__(self, name: str = "Tilemap", x: float = 0, y: float = 0,
                 columns: int = 20, rows: int = 15, tile_size: int = 32) -> None:
        # Backing fields set directly (bypassing the columns/rows/
        # tile_size/width/height properties below) so that when
        # GameObject.__init__ assigns self.width/self.height in a
        # moment, our property setters have something consistent to
        # read immediately, and skip trying to resize a self.layers
        # that doesn't exist yet (see the `hasattr(self, "layers")`
        # guards below).
        self._tile_size: int = max(1, int(tile_size))
        self._columns: int   = max(1, int(columns))
        self._rows: int      = max(1, int(rows))
        super().__init__(name, x, y, self._columns * self._tile_size, self._rows * self._tile_size)
        self.object_type = "Tilemap"
        self.color = (60, 60, 80)
        self.tileset_path: str = ""
        self.layers: List[dict] = [self._make_layer("Layer 1", self._columns, self._rows)]
        # terrain_name -> {"rules": {bitmask:int -> tile_id:int}, "default_tile": int, "color": (r,g,b)}
        self.terrains: dict = {}
        # key_tile_id:int -> {"frames": [tile_id,...], "fps": float}
        self.animated_tiles: dict = {}
        # Tiles don't push physics objects around by default — turn this
        # on if you want AABB blocking against the whole tilemap bounds.
        self.collidable = False
        # ── Streaming (sliding window) mode ──────────────────────────────
        # When streaming is on, columns/rows describe a FIXED-SIZE window
        # over an infinite world. stream(world_x, world_y) recenters the
        # window on chunk boundaries as the camera moves, copying the
        # overlap so already-generated tiles survive; tiles outside the
        # window are dropped (persist rare edits via save/game state).
        # origin_col/origin_row record which WORLD tile coords the
        # window's local (0,0) currently maps to — the script-facing
        # get_tile/set_tile/set_solid/is_solid always speak world tile
        # coords (which can be negative); off-map reads return -1.
        self._streaming: bool = False
        self._chunk_size: int = 16
        self._stream_radius: int = 2
        self._origin_col: int = 0
        self._origin_row: int = 0
        # ── Per-tile collision ───────────────────────────────────────────
        # Opt-in: solid cells (lazy per-layer solid_data) block
        # move_actor() and physics_enabled objects, and stop raycasts.
        # Independent of `collidable` (whole-bounds AABB), which stays
        # False — a tilemap must never act as one giant solid box.
        self.tile_collision: bool = False
        self._sheet: Optional[Any] = None
        self._sheet_loaded_path: Optional[str] = None

    # ── Dimension <-> grid sync ──────────────────────────────────────────────
    # A Tilemap's on-screen width/height are DERIVED from columns x rows x
    # tile_size — the engine keeps both directions in lockstep so there's
    # never a mismatch between "what the object's bounding box says" and
    # "how many tiles are actually in the grid":
    #   - Dragging the Resize-tool handle (or typing width/height into the
    #     Properties panel) snaps to the nearest whole tile and resizes
    #     the grid to match — add/remove columns or rows as needed.
    #   - Editing columns/rows/tile_size instead recomputes width/height
    #     to match the new grid.
    # Everything funnels through resize_grid(), the one place tile/terrain
    # data actually gets reallocated.

    @property
    def columns(self) -> int:
        return self._columns

    @columns.setter
    def columns(self, value: int) -> None:
        value = max(1, int(value))
        if hasattr(self, "layers") and value != self._columns:
            self.resize_grid(value, self._rows)
        else:
            self._columns = value

    @property
    def rows(self) -> int:
        return self._rows

    @rows.setter
    def rows(self, value: int) -> None:
        value = max(1, int(value))
        if hasattr(self, "layers") and value != self._rows:
            self.resize_grid(self._columns, value)
        else:
            self._rows = value

    @property
    def tile_size(self) -> int:
        return self._tile_size

    @tile_size.setter
    def tile_size(self, value: int) -> None:
        value = max(1, int(value))
        self._tile_size = value
        if hasattr(self, "layers"):
            # Column/row COUNT doesn't change here — only the pixel size
            # each tile occupies — so no data reallocation is needed,
            # just re-derive width/height and force a tileset re-slice
            # (frames were cut at the old tile_size).
            self._width = self._columns * value
            self._height = self._rows * value
            self._sheet = None
            self._sheet_loaded_path = None

    @property
    def width(self) -> float:
        return self._width

    @width.setter
    def width(self, value: float) -> None:
        value = max(1.0, float(value))
        if not hasattr(self, "layers") or not getattr(self, "_tile_size", 0):
            self._width = value
            return
        new_cols = max(1, round(value / self._tile_size))
        if new_cols != self._columns:
            self.resize_grid(new_cols, self._rows)
        else:
            # Snap to an exact whole-tile width even if the dragged/typed
            # value was slightly off (e.g. 321px at tile_size 32 rounds
            # to the same 10 columns, but should still display as 320).
            self._width = self._columns * self._tile_size

    @property
    def height(self) -> float:
        return self._height

    @height.setter
    def height(self, value: float) -> None:
        value = max(1.0, float(value))
        if not hasattr(self, "layers") or not getattr(self, "_tile_size", 0):
            self._height = value
            return
        new_rows = max(1, round(value / self._tile_size))
        if new_rows != self._rows:
            self.resize_grid(self._columns, new_rows)
        else:
            self._height = self._rows * self._tile_size

    # ── Streaming window state ────────────────────────────────────────────
    # streaming/chunk_size/stream_radius are script-tunable; the origin is
    # owned by stream() — scripts can read it but never write it.

    @property
    def streaming(self) -> bool:
        return self._streaming

    @streaming.setter
    def streaming(self, value: bool) -> None:
        self._streaming = bool(value)

    @property
    def chunk_size(self) -> int:
        return self._chunk_size

    @chunk_size.setter
    def chunk_size(self, value: int) -> None:
        self._chunk_size = max(1, int(value))

    @property
    def stream_radius(self) -> int:
        return self._stream_radius

    @stream_radius.setter
    def stream_radius(self, value: int) -> None:
        self._stream_radius = max(0, int(value))

    @property
    def origin_col(self) -> int:
        """World tile column the window's local column 0 maps to (0 when
        not streaming)."""
        return self._origin_col

    @property
    def origin_row(self) -> int:
        """World tile row the window's local row 0 maps to (0 when not
        streaming)."""
        return self._origin_row

    @staticmethod
    def _make_layer(name: str, columns: int, rows: int) -> dict:
        return {
            "name": name, "visible": True,
            "tile_data": [-1] * (columns * rows),
            "terrain_data": [None] * (columns * rows),
            # Lazy per-cell solidity (bytearray of 0/1) — allocated on
            # first set_solid(); None means "nothing solid here".
            "solid_data": None,
        }

    # ── Backward-compat alias: tile_data always refers to layer 0, so any
    # old code/scripts reading/writing obj.tile_data directly still works.
    @property
    def tile_data(self) -> list:
        return self.layers[0]["tile_data"]

    @tile_data.setter
    def tile_data(self, value: list) -> None:
        self.layers[0]["tile_data"] = value

    # ── Layer management ──────────────────────────────────────────────────

    def add_layer(self, name: Optional[str] = None) -> int:
        """Add a new empty layer on top. Returns its index."""
        n = name or f"Layer {len(self.layers) + 1}"
        self.layers.append(self._make_layer(n, self.columns, self.rows))
        return len(self.layers) - 1

    def remove_layer(self, index: int) -> bool:
        """Remove a layer by index. Refuses to remove the last remaining
        layer — a tilemap always has at least one."""
        if len(self.layers) > 1 and 0 <= index < len(self.layers):
            self.layers.pop(index)
            return True
        return False

    def move_layer(self, index: int, direction: int) -> None:
        """Reorder a layer up (-1, draws later/on top) or down (+1)."""
        new_idx = index + direction
        if 0 <= index < len(self.layers) and 0 <= new_idx < len(self.layers):
            self.layers[index], self.layers[new_idx] = self.layers[new_idx], self.layers[index]

    def duplicate_layer(self, index: int) -> Optional[int]:
        """Duplicate a layer's tile+terrain data as a new layer above it."""
        if 0 <= index < len(self.layers):
            src = self.layers[index]
            sd = src.get("solid_data")
            new_layer = {
                "name": src["name"] + " copy", "visible": src["visible"],
                "tile_data": list(src["tile_data"]),
                "terrain_data": list(src.get("terrain_data") or [None] * len(src["tile_data"])),
                "solid_data": bytearray(sd) if sd is not None else None,
            }
            self.layers.insert(index + 1, new_layer)
            return index + 1
        return None

    def _ensure_sheet(self) -> None:
        if not self.tileset_path:
            self._sheet = None
            return
        if self._sheet_loaded_path == self.tileset_path and self._sheet is not None:
            return
        from animation import SpriteSheet
        sheet: "SpriteSheet" = SpriteSheet(self.tileset_path, frame_w=self.tile_size, frame_h=self.tile_size)
        sheet.load()
        self._sheet = sheet
        self._sheet_loaded_path = self.tileset_path

    # ── Tile access ────────────────────────────────────────────────────────
    # The public get_tile/set_tile speak WORLD tile coords (converting to
    # window-local via origin_col/origin_row — identity when not streaming,
    # so existing scenes behave exactly as before). _get_local/_set_local
    # skip the conversion and are what the editor and the terrain/autotile
    # internals use, since they already compute window-local indices.

    def _get_local(self, col: int, row: int, layer: int = 0) -> int:
        col, row = int(col), int(row)
        if 0 <= layer < len(self.layers) and 0 <= col < self.columns and 0 <= row < self.rows:
            return self.layers[layer]["tile_data"][row * self.columns + col]
        return -1

    def _set_local(self, col: int, row: int, tile_id: int, layer: int = 0) -> None:
        col, row = int(col), int(row)
        if 0 <= layer < len(self.layers) and 0 <= col < self.columns and 0 <= row < self.rows:
            self.layers[layer]["tile_data"][row * self.columns + col] = int(tile_id)

    def get_tile(self, col: int, row: int, layer: int = 0) -> int:
        return self._get_local(int(col) - self._origin_col,
                               int(row) - self._origin_row, layer)

    def set_tile(self, col: int, row: int, tile_id: int, layer: int = 0) -> None:
        self._set_local(int(col) - self._origin_col,
                        int(row) - self._origin_row, tile_id, layer)

    # ── Per-tile solidity ─────────────────────────────────────────────────

    def set_solid(self, col: int, row: int, solid: bool, layer: int = 0) -> None:
        """Mark/unmark a cell (world tile coords) as solid for tile
        collision. Allocates the layer's solid grid on first use."""
        if not (0 <= layer < len(self.layers)):
            return
        c, r = int(col) - self._origin_col, int(row) - self._origin_row
        if not (0 <= c < self.columns and 0 <= r < self.rows):
            return
        lay = self.layers[layer]
        sd = lay.get("solid_data")
        if sd is None:
            sd = bytearray(self.columns * self.rows)
            lay["solid_data"] = sd
        sd[r * self.columns + c] = 1 if solid else 0

    def is_solid(self, col: int, row: int, layer: int = 0) -> bool:
        """True if the cell (world tile coords) is solid. Layers are
        checked bottom-to-top; any solid layer counts."""
        c, r = int(col) - self._origin_col, int(row) - self._origin_row
        if not (0 <= c < self.columns and 0 <= r < self.rows):
            return False
        for lay in self.layers:
            sd = lay.get("solid_data")
            if sd is not None and sd[r * self.columns + c]:
                return True
        return False

    def is_solid_world(self, px: float, py: float) -> bool:
        """True if the world PIXEL point lands in a solid cell."""
        return self.is_solid(int(px // self._tile_size), int(py // self._tile_size))

    # ── Streaming ─────────────────────────────────────────────────────────

    def stream(self, world_x: float, world_y: float) -> bool:
        """Recenters the sliding window on the chunk covering
        (world_x, world_y). No-op (returns False) when streaming is off
        or the window is already centered on that chunk. On recenter the
        world-coord overlap is copied tile-by-tile, so anything the game
        generated inside the old window survives; tiles that fall outside
        the new window are dropped.

        Game scripts drive generation themselves — after a True return,
        walk the watched radius and fill empty cells
        (`if self.get_tile(c, r) == -1: self.set_tile(c, r, ...)`) with
        deterministic noise; "empty == ungenerated" then holds even after
        recenters, because the overlap copy preserves filled cells.
        """
        if not self._streaming:
            return False
        ts = self._tile_size
        cs = self._chunk_size
        tc = int(world_x // ts)
        tr = int(world_y // ts)
        new_oc = int((tc - self._columns // 2) // cs) * cs
        new_or = int((tr - self._rows // 2) // cs) * cs
        if new_oc == self._origin_col and new_or == self._origin_row:
            return False
        old_oc, old_or = self._origin_col, self._origin_row
        cols, rows = self._columns, self._rows
        # World-coord overlap between old and new windows
        c0 = max(new_oc, old_oc)
        c1 = min(new_oc + cols, old_oc + cols)
        r0 = max(new_or, old_or)
        r1 = min(new_or + rows, old_or + rows)
        for layer in self.layers:
            old_tiles = layer["tile_data"]
            old_terr = layer.get("terrain_data") or [None] * (cols * rows)
            sd = layer.get("solid_data")
            new_tiles = [-1] * (cols * rows)
            new_terr = [None] * (cols * rows)
            new_sd = bytearray(cols * rows) if sd is not None else None
            if c0 < c1 and r0 < r1:
                for r in range(r0, r1):
                    src = (r - old_or) * cols + (c0 - old_oc)
                    dst = (r - new_or) * cols + (c0 - new_oc)
                    new_tiles[dst:dst + (c1 - c0)] = old_tiles[src:src + (c1 - c0)]
                    new_terr[dst:dst + (c1 - c0)] = old_terr[src:src + (c1 - c0)]
                    if new_sd is not None:
                        new_sd[dst:dst + (c1 - c0)] = sd[src:src + (c1 - c0)]
            layer["tile_data"] = new_tiles
            layer["terrain_data"] = new_terr
            if new_sd is not None:
                layer["solid_data"] = new_sd
        self._origin_col = new_oc
        self._origin_row = new_or
        self.x = float(new_oc * ts)
        self.y = float(new_or * ts)
        return True

    def resize_grid(self, columns: int, rows: int) -> None:
        """Resize the tile grid (every layer's tile+terrain data) to an
        exact column/row count, preserving existing tiles where they
        still overlap the new size. This is the one place grid
        dimensions actually change — writes backing fields directly
        (not through the columns/rows/width/height properties above) so
        it can be called freely from inside those setters without
        recursing back into itself."""
        columns, rows = max(1, int(columns)), max(1, int(rows))
        old_cols, old_rows = self._columns, self._rows
        for layer in self.layers:
            new_data = [-1] * (columns * rows)
            terrain = layer.get("terrain_data") or [None] * (old_cols * old_rows)
            new_terrain = [None] * (columns * rows)
            sd = layer.get("solid_data")
            new_sd = bytearray(columns * rows) if sd is not None else None
            for r in range(min(rows, old_rows)):
                for c in range(min(columns, old_cols)):
                    new_data[r * columns + c] = layer["tile_data"][r * old_cols + c]
                    new_terrain[r * columns + c] = terrain[r * old_cols + c]
                    if new_sd is not None:
                        new_sd[r * columns + c] = sd[r * old_cols + c]
            layer["tile_data"] = new_data
            layer["terrain_data"] = new_terrain
            if new_sd is not None:
                layer["solid_data"] = new_sd
        self._columns = columns
        self._rows = rows
        self._width = columns * self._tile_size
        self._height = rows * self._tile_size

    def get_frame(self, tile_id: int, animate: bool = True) -> Optional[Any]:
        """Return the pygame.Surface for a tile id, or None. If tile_id
        is a registered animated-tile key, the actual frame shown cycles
        over real time (same clock used everywhere — editor preview and
        Play look identical)."""
        self._ensure_sheet()
        if self._sheet is None or tile_id is None or tile_id < 0:
            return None
        if animate and tile_id in self.animated_tiles:
            anim = self.animated_tiles[tile_id]
            frames = anim.get("frames") or []
            fps = max(0.1, anim.get("fps", 6.0))
            if frames:
                import pygame as _pg
                t = _pg.time.get_ticks() / 1000.0
                idx = int(t * fps) % len(frames)
                # animate=False guards against a frame list that (by
                # mistake) references another animated key — one level
                # of indirection is resolved, never recurse further.
                return self._sheet.get_frame(frames[idx]) if 0 <= frames[idx] else None
        return self._sheet.get_frame(tile_id)

    # ── Autotiling / terrain painting ───────────────────────────────────────

    def add_terrain(self, name: str) -> str:
        """Register a new terrain (a named autotile rule set). Returns
        the name. No-op if a terrain with that name already exists."""
        if name not in self.terrains:
            import colorsys, random
            hue = (hash(name) % 360) / 360.0
            r, g, b = colorsys.hsv_to_rgb(hue, 0.65, 0.9)
            self.terrains[name] = {
                "rules": {}, "default_tile": -1,
                "color": (int(r * 255), int(g * 255), int(b * 255)),
            }
        return name

    def remove_terrain(self, name: str) -> None:
        """Delete a terrain and clear it from every layer's terrain_data
        (leaves the tiles that were already painted as plain tiles)."""
        if name not in self.terrains:
            return
        del self.terrains[name]
        for layer in self.layers:
            td = layer.get("terrain_data")
            if td:
                for i, t in enumerate(td):
                    if t == name:
                        td[i] = None

    def rename_terrain(self, old_name: str, new_name: str) -> bool:
        new_name = (new_name or "").strip()
        if not new_name or old_name not in self.terrains or new_name in self.terrains:
            return False
        self.terrains[new_name] = self.terrains.pop(old_name)
        for layer in self.layers:
            td = layer.get("terrain_data")
            if td:
                for i, t in enumerate(td):
                    if t == old_name:
                        td[i] = new_name
        return True

    def set_terrain_rule(self, terrain_name: str, bitmask: int, tile_id: int) -> None:
        if terrain_name in self.terrains:
            self.terrains[terrain_name]["rules"][int(bitmask)] = int(tile_id)

    def clear_terrain_rule(self, terrain_name: str, bitmask: int) -> None:
        if terrain_name in self.terrains:
            self.terrains[terrain_name]["rules"].pop(int(bitmask), None)

    def _terrain_bitmask(self, layer_idx: int, col: int, row: int, terrain_name: str) -> int:
        """4-direction neighbor bitmask: N=1, E=2, S=4, W=8 — bit set if
        that neighbor is the SAME terrain. Off-map neighbors count as
        "same" so terrain painted right up to the map edge doesn't show
        a border there."""
        td = self.layers[layer_idx].get("terrain_data")
        if not td:
            return 0

        def same(c, r):
            if not (0 <= c < self.columns and 0 <= r < self.rows):
                return True
            return td[r * self.columns + c] == terrain_name

        mask = 0
        if same(col, row - 1): mask |= 1
        if same(col + 1, row): mask |= 2
        if same(col, row + 1): mask |= 4
        if same(col - 1, row): mask |= 8
        return mask

    def _refresh_terrain_tile(self, layer: int, col: int, row: int) -> None:
        td = self.layers[layer].get("terrain_data")
        if not td:
            return
        idx = row * self.columns + col
        terrain_name = td[idx]
        if not terrain_name or terrain_name not in self.terrains:
            return
        mask = self._terrain_bitmask(layer, col, row, terrain_name)
        rules = self.terrains[terrain_name]["rules"]
        tile_id = rules.get(mask, self.terrains[terrain_name].get("default_tile", -1))
        self._set_local(col, row, tile_id, layer=layer)

    def paint_terrain(self, col: int, row: int, terrain_name: str, layer: int = 0) -> None:
        """Paint a cell as belonging to `terrain_name`, and refresh the
        computed tile there and on every same-terrain orthogonal
        neighbor (their edge sprite may now need to change too)."""
        col, row = int(col), int(row)
        if not (0 <= col < self.columns and 0 <= row < self.rows):
            return
        if terrain_name not in self.terrains:
            return
        layer_obj = self.layers[layer]
        td = layer_obj.setdefault("terrain_data", [None] * (self.columns * self.rows))
        td[row * self.columns + col] = terrain_name
        self._refresh_terrain_tile(layer, col, row)
        for dc, dr in ((0, -1), (1, 0), (0, 1), (-1, 0)):
            nc, nr = col + dc, row + dr
            if 0 <= nc < self.columns and 0 <= nr < self.rows:
                if td[nr * self.columns + nc]:
                    self._refresh_terrain_tile(layer, nc, nr)

    def erase_terrain(self, col: int, row: int, layer: int = 0) -> None:
        """Clear a cell's terrain and its tile, and refresh neighbors."""
        col, row = int(col), int(row)
        if not (0 <= col < self.columns and 0 <= row < self.rows):
            return
        layer_obj = self.layers[layer]
        td = layer_obj.get("terrain_data")
        if not td:
            self._set_local(col, row, -1, layer=layer)
            return
        idx = row * self.columns + col
        old_terrain = td[idx]
        td[idx] = None
        self._set_local(col, row, -1, layer=layer)
        if old_terrain:
            for dc, dr in ((0, -1), (1, 0), (0, 1), (-1, 0)):
                nc, nr = col + dc, row + dr
                if 0 <= nc < self.columns and 0 <= nr < self.rows:
                    if td[nr * self.columns + nc] == old_terrain:
                        self._refresh_terrain_tile(layer, nc, nr)

    def get_terrain(self, col: int, row: int, layer: int = 0) -> Optional[str]:
        col, row = int(col), int(row)
        if 0 <= layer < len(self.layers) and 0 <= col < self.columns and 0 <= row < self.rows:
            td = self.layers[layer].get("terrain_data")
            if td:
                return td[row * self.columns + col]
        return None

    # ── Animated tiles ───────────────────────────────────────────────────────

    def set_tile_animation(self, key_tile_id: int, frames: list, fps: float = 6.0) -> None:
        """Register (or replace) an animation: whenever `key_tile_id` is
        placed on the map, it visually cycles through `frames` (a list
        of tile ids) at `fps` frames/second."""
        self.animated_tiles[int(key_tile_id)] = {
            "frames": [int(f) for f in frames], "fps": float(fps),
        }

    def remove_tile_animation(self, key_tile_id: int) -> None:
        self.animated_tiles.pop(int(key_tile_id), None)

    def to_dict(self) -> dict:
        d = super().to_dict()
        d["type"] = "Tilemap"
        d["tile_size"] = self.tile_size
        d["columns"] = self.columns
        d["rows"] = self.rows
        d["tileset_path"] = self.tileset_path
        d["layers"] = [
            {
                "name": l["name"], "visible": l["visible"],
                "tile_data": list(l["tile_data"]),
                "terrain_data": list(l.get("terrain_data") or [None] * len(l["tile_data"])),
                # None stays None (never allocated); bytearray becomes a
                # 0/1 int list so JSON round-trips cleanly.
                "solid_data": (list(l["solid_data"])
                               if l.get("solid_data") is not None else None),
            }
            for l in self.layers
        ]
        d["streaming"] = self._streaming
        d["chunk_size"] = self._chunk_size
        d["stream_radius"] = self._stream_radius
        d["origin_col"] = self._origin_col
        d["origin_row"] = self._origin_row
        d["tile_collision"] = self.tile_collision
        d["terrains"] = {
            name: {
                "rules": {str(k): v for k, v in t["rules"].items()},
                "default_tile": t.get("default_tile", -1),
                "color": list(t.get("color", (200, 200, 200))),
            }
            for name, t in self.terrains.items()
        }
        d["animated_tiles"] = {
            str(k): {"frames": list(v.get("frames", [])), "fps": v.get("fps", 6.0)}
            for k, v in self.animated_tiles.items()
        }
        return d

    @classmethod
    def from_dict(cls, data: dict) -> "Tilemap":
        cols = data.get("columns", 20)
        rows = data.get("rows", 15)
        ts = data.get("tile_size", 32)
        obj = cls(name=data.get("name", "Tilemap"), x=data.get("x", 0), y=data.get("y", 0),
                  columns=cols, rows=rows, tile_size=ts)
        obj.color = tuple(data.get("color", [60, 60, 80]))
        obj.rotation = data.get("rotation", 0.0)
        obj.visible = data.get("visible", True)
        obj.z_index = data.get("z_index", 0)
        obj.y_sorted = data.get("y_sorted", False)
        obj.locked = data.get("locked", False)
        obj.physics_enabled = data.get("physics_enabled", False)
        obj.collidable = data.get("collidable", False)
        obj.script = data.get("script", "")
        obj.props = copy.deepcopy(data.get("props", {}))
        obj.tileset_path = data.get("tileset_path", "")
        obj._streaming = bool(data.get("streaming", False))
        obj._chunk_size = max(1, int(data.get("chunk_size", 16)))
        obj._stream_radius = max(0, int(data.get("stream_radius", 2)))
        obj._origin_col = int(data.get("origin_col", 0))
        obj._origin_row = int(data.get("origin_row", 0))
        obj.tile_collision = bool(data.get("tile_collision", False))

        layers_data = data.get("layers")
        if layers_data:
            new_layers = []
            for ld in layers_data:
                td = ld.get("tile_data", [])
                if len(td) != cols * rows:
                    td = [-1] * (cols * rows)
                terr = ld.get("terrain_data")
                if not terr or len(terr) != cols * rows:
                    terr = [None] * (cols * rows)
                sdata = ld.get("solid_data")
                if sdata is not None and len(sdata) == cols * rows:
                    sdata = bytearray(1 if v else 0 for v in sdata)
                else:
                    sdata = None
                new_layers.append({
                    "name": ld.get("name", "Layer"),
                    "visible": ld.get("visible", True),
                    "tile_data": list(td),
                    "terrain_data": list(terr),
                    "solid_data": sdata,
                })
            if new_layers:
                obj.layers = new_layers
        else:
            # Old flat single-layer format
            td = data.get("tile_data")
            if td and len(td) == cols * rows:
                obj.layers[0]["tile_data"] = list(td)

        terrains_data = data.get("terrains", {})
        obj.terrains = {
            name: {
                "rules": {int(k): v for k, v in t.get("rules", {}).items()},
                "default_tile": t.get("default_tile", -1),
                "color": tuple(t.get("color", (200, 200, 200))),
            }
            for name, t in terrains_data.items()
        }
        anim_data = data.get("animated_tiles", {})
        obj.animated_tiles = {
            int(k): {"frames": list(v.get("frames", [])), "fps": v.get("fps", 6.0)}
            for k, v in anim_data.items()
        }

        from components import ComponentList
        obj.components = ComponentList.from_list(data.get("components", []))
        _load_prefab_fields(obj, data)
        _load_hierarchy_fields(obj, data)
        return obj

    def copy(self) -> "Tilemap":
        data = self.to_dict()
        data["name"] = self.name + "_copy"
        return Tilemap.from_dict(data)


# Registry for deserializing by type string
OBJECT_REGISTRY: Dict[str, Any] = {
    "Part":    Part,
    "Sprite":  Sprite,
    "Camera":  Camera,
    "Group":   Group,
    "Tilemap": Tilemap,
}


def object_from_dict(data: dict) -> GameObject:
    """Deserialize any game object from a dict, including UI types."""
    obj_type = data.get("type", "Part")
    # Try world objects first
    cls = OBJECT_REGISTRY.get(obj_type)
    if cls:
        return cls.from_dict(data)
    # Try UI objects
    from ui_objects import ui_object_from_dict, UI_TYPES
    if obj_type in UI_TYPES:
        return ui_object_from_dict(data)
    return Part.from_dict(data)
