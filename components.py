"""
components.py — Component system for game objects

Each GameObject can have multiple components attached to it.
Components come in two kinds:
  1. ScriptComponent  — a custom Python script (like before)
  2. Behavior components — reusable scripts shared by many objects.
  3. Built-in components — structured property bags with no code needed:
       PhysicsBody    — gravity, mass, bounce, friction, drag
       Collider       — trigger zones, collision layers, surface materials
       Tag            — label/group objects for world.find_by_tag()
       AudioSource    — play sounds (path, volume, loop, auto-play)
       Light          — 2D light radius and color effect

Built-in components show editable fields directly in the Properties panel
with no scripting needed — just like Roblox Studio's built-in services.
"""

import json
from typing import Any, Dict, Iterator, List, Optional, Tuple, TYPE_CHECKING

if TYPE_CHECKING:
    import pygame
    from objects import GameObject
    from scripting import ScriptRunner


ColorTuple = Tuple[int, int, int]


# ─── Base Component ───────────────────────────────────────────────────────────

class BaseComponent:
    _id_counter = 0

    def __init__(self, comp_type: str, name: str) -> None:
        BaseComponent._id_counter += 1
        self.id: int         = BaseComponent._id_counter
        self.comp_type: str  = comp_type   # "Script"|"PhysicsBody"|"Collider"|"Tag"|"AudioSource"|"Light"
        self.name: str       = name
        self.enabled: bool   = True

    def to_dict(self) -> Dict[str, Any]:
        return {"comp_type": self.comp_type, "name": self.name, "enabled": self.enabled}

    @classmethod
    def from_dict(cls, d: Dict[str, Any]):
        raise NotImplementedError

    def copy(self):
        import copy as _copy
        return _copy.deepcopy(self)


# ─── Script Component ─────────────────────────────────────────────────────────

class ScriptComponent(BaseComponent):
    """A custom Python script attached to an object."""

    def __init__(self, name: str = "Script", script: str = "") -> None:
        super().__init__("Script", name)
        self.script: str = script
        self.props: Dict[str, Any] = {}   # no longer used for prop() — kept for compat

    def to_dict(self) -> Dict[str, Any]:
        d = super().to_dict()
        d.update({"script": self.script, "props": self.props})
        return d

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "ScriptComponent":
        c = cls(name=d.get("name", "Script"), script=d.get("script", ""))
        c.enabled = d.get("enabled", True)
        c.props   = d.get("props", {})
        if "id" in d:
            c.id = d["id"]
        return c


# ─── Reusable Behavior Component ──────────────────────────────────────────────

class BehaviorComponent(BaseComponent):
    """Attach a reusable script from the project's game_behaviors folder."""

    FIELDS: List[Tuple[str, str, Any, str]] = [
        ("behavior_name", "str", "", "Behavior Asset Name"),
    ]

    def __init__(self, name: str = "Behavior") -> None:
        super().__init__("Behavior", name)
        self.behavior_name: str = ""

    def to_dict(self) -> Dict[str, Any]:
        d = super().to_dict()
        d["behavior_name"] = self.behavior_name
        return d

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "BehaviorComponent":
        c = cls(name=d.get("name", "Behavior"))
        c.enabled = d.get("enabled", True)
        c.behavior_name = d.get("behavior_name", "")
        return c


# ─── Physics Body Component ───────────────────────────────────────────────────

class PhysicsBodyComponent(BaseComponent):
    """
    Controls physics simulation on the object.
    When added, automatically enables physics_enabled on the parent object.

    Fields (editable in Properties panel):
      gravity_scale  — signed multiplier on the world gravity vector (1 = normal, 0 = float, -1 = reversed)
      mass           — affects momentum transfer in dynamic-body collisions
      bounce         — restitution 0–1 (0 = no bounce, 1 = elastic)
      friction       — contact friction 0–1 (0 = slippery, 1 = high friction)
      drag           — horizontal air-drag damping per frame (0–1)
      freeze_x       — lock horizontal movement
      freeze_y       — lock vertical movement (for top-down games)
    """

    FIELDS: List[Tuple[str, str, Any, str]] = [
        ("gravity_scale", "float", 1.0,  "Gravity Scale"),
        ("mass",          "float", 1.0,  "Mass"),
        ("bounce",        "float", 0.0,  "Bounce  (0–1)"),
        ("friction",      "float", 0.0,  "Friction  (0–1)"),
        ("drag",          "float", 0.0,  "Drag  (0–1)"),
        ("freeze_x",      "bool",  False, "Freeze X"),
        ("freeze_y",      "bool",  False, "Freeze Y"),
    ]

    def __init__(self, name: str = "PhysicsBody") -> None:
        super().__init__("PhysicsBody", name)
        self.gravity_scale: float = 1.0
        self.mass: float          = 1.0
        self.bounce: float        = 0.0
        self.friction: float      = 0.0
        self.drag: float          = 0.0
        self.freeze_x: bool       = False
        self.freeze_y: bool       = False

    def apply_to(self, obj: "GameObject") -> None:
        """Call each frame in physics update to apply component settings."""
        if not self.enabled: return
        # Drag
        if self.drag > 0:
            obj.velocity_x *= max(0, 1.0 - self.drag)
        if self.freeze_x: obj.velocity_x = 0
        if self.freeze_y: obj.velocity_y = 0

    def to_dict(self) -> Dict[str, Any]:
        d = super().to_dict()
        d.update({f: getattr(self, f) for f, _, _, _ in self.FIELDS})
        return d

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "PhysicsBodyComponent":
        c = cls(name=d.get("name", "PhysicsBody"))
        c.enabled = d.get("enabled", True)
        for f, t, default, _ in cls.FIELDS:
            setattr(c, f, d.get(f, default))
        return c


# ─── Collider Component ───────────────────────────────────────────────────────

class ColliderComponent(BaseComponent):
    """
    Controls collision detection behaviour.

    Fields:
      is_trigger     — if True, collisions fire on_trigger_enter/stay/exit
                       callbacks but apply no physics push-out
      offset_x/y    — shift the collision box relative to the object
      width/height  — override collision box size (0 = use object size)
      layer          — collision layer name (objects only collide with same layer or "all")
      mask           — bitmask collision gate (0 or -1 = all). Two objects
                       only collide when BOTH masks share at least one bit
                       (and the string-layer rule above already passed).
    """

    FIELDS: List[Tuple[str, str, Any, str]] = [
        ("is_trigger",  "bool",  False, "Is Trigger"),
        ("offset_x",    "float", 0.0,   "Offset X"),
        ("offset_y",    "float", 0.0,   "Offset Y"),
        ("col_width",   "float", 0.0,   "Width Override (0=auto)"),
        ("col_height",  "float", 0.0,   "Height Override (0=auto)"),
        ("layer",       "str",   "all", "Collision Layer"),
        ("mask",        "int",   -1,    "Collision Mask (bits)"),
        ("friction",    "float", 1.0,  "Surface Friction (0–1)"),
        ("bounce",      "float", 0.0,  "Surface Bounce (0–1)"),
    ]

    def __init__(self, name: str = "Collider") -> None:
        super().__init__("Collider", name)
        self.is_trigger: bool  = False
        self.offset_x: float   = 0.0
        self.offset_y: float   = 0.0
        self.col_width: float  = 0.0
        self.col_height: float = 0.0
        self.layer: str        = "all"
        self.mask: int         = -1
        self.friction: float   = 1.0
        self.bounce: float     = 0.0

    def get_rect(self, obj: "GameObject") -> "pygame.Rect":
        """Return the effective collision rect for this object."""
        w = self.col_width  if self.col_width  > 0 else obj.width
        h = self.col_height if self.col_height > 0 else obj.height
        import pygame
        return pygame.Rect(obj.x + self.offset_x, obj.y + self.offset_y, w, h)

    def to_dict(self) -> Dict[str, Any]:
        d = super().to_dict()
        d.update({f: getattr(self, f) for f, _, _, _ in self.FIELDS})
        return d

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "ColliderComponent":
        c = cls(name=d.get("name", "Collider"))
        c.enabled = d.get("enabled", True)
        for f, t, default, _ in cls.FIELDS:
            setattr(c, f, d.get(f, default))
        return c


# ─── Tag Component ────────────────────────────────────────────────────────────

class TagComponent(BaseComponent):
    """
    Assigns one or more tags to an object for easy grouping and searching.

    Script usage:
        enemies = world.find_by_tag("enemy")
        for e in enemies:
            e.props["hp"] -= 10
    """

    FIELDS: List[Tuple[str, str, Any, str]] = [
        ("tag",  "str", "",  "Tag"),
        ("tag2", "str", "",  "Tag 2"),
        ("tag3", "str", "",  "Tag 3"),
    ]

    def __init__(self, name: str = "Tag") -> None:
        super().__init__("Tag", name)
        self.tag: str  = ""
        self.tag2: str = ""
        self.tag3: str = ""

    def get_tags(self) -> List[str]:
        return [t for t in [self.tag, self.tag2, self.tag3] if t.strip()]

    def to_dict(self) -> Dict[str, Any]:
        d = super().to_dict()
        d.update({f: getattr(self, f) for f, _, _, _ in self.FIELDS})
        return d

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "TagComponent":
        c = cls(name=d.get("name", "Tag"))
        c.enabled = d.get("enabled", True)
        for f, t, default, _ in cls.FIELDS:
            setattr(c, f, d.get(f, default))
        return c


# ─── Audio Source Component ───────────────────────────────────────────────────

class AudioSourceComponent(BaseComponent):
    """
    Plays a sound file.

    Script usage:
        self.get_component("AudioSource").play()
        self.get_component("AudioSource").stop()
    """

    FIELDS: List[Tuple[str, str, Any, str]] = [
        ("audio_path", "str",   "",    "Audio File Path"),
        ("volume",     "float", 1.0,   "Volume  (0–1)"),
        ("loop",       "bool",  False, "Loop"),
        ("play_on_start","bool", False, "Play on Start"),
        ("spatial",    "bool",  False, "Spatial (3D-like fade)"),
        ("max_dist",   "float", 500.0, "Max Distance (spatial)"),
    ]

    def __init__(self, name: str = "AudioSource") -> None:
        super().__init__("AudioSource", name)
        self.audio_path: str    = ""
        self.volume: float      = 1.0
        self.loop: bool         = False
        self.play_on_start: bool = False
        self.spatial: bool      = False
        self.max_dist: float    = 500.0
        self._channel: Any      = None   # pygame.mixer channel

    def play(self) -> None:
        try:
            import pygame
            if not self.audio_path: return
            sound = pygame.mixer.Sound(self.audio_path)
            sound.set_volume(max(0.0, min(1.0, self.volume)))
            self._channel = sound.play(-1 if self.loop else 0)
        except Exception as e:
            print(f"[AudioSource] {e}")

    def stop(self) -> None:
        if self._channel:
            try: self._channel.stop()
            except Exception: pass

    def to_dict(self) -> Dict[str, Any]:
        d = super().to_dict()
        d.update({f: getattr(self, f) for f, _, _, _ in self.FIELDS})
        return d

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "AudioSourceComponent":
        c = cls(name=d.get("name", "AudioSource"))
        c.enabled = d.get("enabled", True)
        for f, t, default, _ in cls.FIELDS:
            setattr(c, f, d.get(f, default))
        return c


# ─── Light Component ─────────────────────────────────────────────────────────

class LightComponent(BaseComponent):
    """
    Draws a soft radial light effect around the object.

    Fields:
      radius      — light radius in world pixels
      color       — light color tint
      intensity   — brightness 0–1
      flicker     — random flicker amount (0 = no flicker)
    """

    FIELDS: List[Tuple[str, str, Any, str]] = [
        ("radius",    "float", 120.0,         "Radius"),
        ("color",     "color", (255, 220, 150), "Color"),
        ("intensity", "float", 0.8,           "Intensity (0–1)"),
        ("flicker",   "float", 0.0,           "Flicker (0–1)"),
    ]

    def __init__(self, name: str = "Light") -> None:
        super().__init__("Light", name)
        self.radius: float    = 120.0
        self.color: ColorTuple = (255, 220, 150)
        self.intensity: float = 0.8
        self.flicker: float   = 0.0
        self._flicker_val: float = 0.0

    def draw(self, surface: Any, sx: int, sy: int, zoom: float) -> None:
        """Draw the light overlay. Call from renderer after drawing the object."""
        import pygame, random, math
        if not self.enabled: return
        r = max(1, int(self.radius * zoom))
        flicker_offset = (random.random() - 0.5) * self.flicker * r * 0.15
        r = max(1, int(r + flicker_offset))
        intensity = max(0.0, min(1.0, self.intensity))
        cx = int(sx); cy = int(sy)
        light_surf = pygame.Surface((r * 2, r * 2), pygame.SRCALPHA)
        # Draw radial gradient
        for ring in range(r, 0, -2):
            alpha = int(intensity * 180 * (ring / r) ** 0.5)
            alpha = max(0, min(255, 180 - alpha))
            try:
                col = (*[max(0, min(255, c)) for c in self.color[:3]], alpha)
                pygame.draw.circle(light_surf, col, (r, r), ring)
            except Exception:
                pass
        surface.blit(light_surf, (cx - r, cy - r),
                     special_flags=pygame.BLEND_RGBA_ADD)

    def to_dict(self) -> Dict[str, Any]:
        d = super().to_dict()
        d.update({f: list(getattr(self, f)) if isinstance(getattr(self, f), tuple)
                  else getattr(self, f) for f, _, _, _ in self.FIELDS})
        return d

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "LightComponent":
        c = cls(name=d.get("name", "Light"))
        c.enabled = d.get("enabled", True)
        for f, t, default, _ in cls.FIELDS:
            val = d.get(f, default)
            if t == "color" and isinstance(val, list):
                val = tuple(val)
            setattr(c, f, val)
        return c



# ─── Spawner Component ────────────────────────────────────────────────────────

class SpawnerComponent(BaseComponent):
    """
    Spawns copies of a named object at regular intervals.
    Like the cactus spawner in Chrome Dino — set template_name to the object
    to copy, set interval for how often, and it auto-spawns during play.

    Fields:
      template_name  — name of the object in the scene to use as template
      interval       — seconds between spawns
      offset_x/y     — spawn position offset from this object
      max_count      — max live copies at once (0 = unlimited)
      auto_destroy_x — destroy spawned copies when they go past this x (0 = off)
      spawn_on_start — begin spawning immediately on play

    Script hooks fired on the SPAWNER object:
      on_spawned(copy)  — called each time a new copy is created
    """

    FIELDS: List[Tuple[str, str, Any, str]] = [
        ("template_name",  "str",   "",     "Template Object Name"),
        ("interval",       "float", 2.0,    "Spawn Interval (s)"),
        ("offset_x",       "float", 0.0,    "Spawn Offset X"),
        ("offset_y",       "float", 0.0,    "Spawn Offset Y"),
        ("max_count",      "int",   0,      "Max Count (0=unlimited)"),
        ("auto_destroy_x", "float", 0.0,    "Auto-Destroy Past X (0=off)"),
        ("spawn_on_start", "bool",  True,   "Spawn On Start"),
    ]

    def __init__(self, name: str = "Spawner") -> None:
        super().__init__("Spawner", name)
        self.template_name: str  = ""
        self.interval: float     = 2.0
        self.offset_x: float     = 0.0
        self.offset_y: float     = 0.0
        self.max_count: int      = 0
        self.auto_destroy_x: float = 0.0
        self.spawn_on_start: bool = True
        # Runtime
        self._timer: float   = 0.0
        self._spawned: List[str] = []   # list of spawned object names

    def update(self, dt: float, obj: "GameObject", world, script_runner: "ScriptRunner") -> None:
        """Call each frame during play — handles auto-destroy and timed spawning."""
        if not self.enabled or not self.template_name:
            return
        # Destroy out-of-bounds copies
        if self.auto_destroy_x != 0:
            to_remove = []
            for name in list(self._spawned):
                copy = next((o for o in world.objects if o.name == name), None)
                if copy is None or copy.x < self.auto_destroy_x:
                    if copy:
                        world.objects.remove(copy)
                    to_remove.append(name)
            for n in to_remove:
                if n in self._spawned:
                    self._spawned.remove(n)

        self._timer += dt
        if self._timer < self.interval:
            return
        self._timer = 0.0
        self.spawn_now(obj, world, script_runner)

    def spawn_now(self, obj: "GameObject", world, script_runner: Optional["ScriptRunner"] = None):
        """
        Spawn one copy immediately, ignoring the timer (still respects max_count).
        Returns the newly created object, or None if it couldn't spawn.
        Can be called automatically (from update) or manually from a script.
        """
        if not self.template_name:
            return None
        if self.max_count > 0 and len(self._spawned) >= self.max_count:
            return None

        template = next((o for o in world.objects
                         if o.name == self.template_name), None)
        if template is None:
            return None

        copy = template.copy()
        base = template.name
        existing = {o.name for o in world.objects}
        n = 1
        while f"{base}_spawn{n}" in existing:
            n += 1
        copy.name = f"{base}_spawn{n}"
        copy.x = obj.x + self.offset_x
        copy.y = obj.y + self.offset_y
        copy.visible = True
        copy.script = ""   # spawned copies don't run scripts of their own
        world.objects.append(copy)
        self._spawned.append(copy.name)

        if script_runner:
            from scripting import ObjectProxy
            script_runner.call_fn_on_obj(obj, "on_spawned", ObjectProxy(copy))

        return copy

    def reset(self) -> None:
        self._timer   = 0.0
        self._spawned = []

    def to_dict(self) -> Dict[str, Any]:
        d = super().to_dict()
        d.update({f: getattr(self, f) for f, _, _, _ in self.FIELDS})
        return d

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "SpawnerComponent":
        c = cls(name=d.get("name", "Spawner"))
        c.enabled = d.get("enabled", True)
        for f, t, default, _ in cls.FIELDS:
            setattr(c, f, d.get(f, default))
        return c

# ─── Rig Animator Component ───────────────────────────────────────────────────

class RigAnimatorComponent(BaseComponent):
    """
    Wraps a RigAnimator (rig_animation.py) as an attachable component —
    this is what makes self.get_component("RigAnimator") work from
    scripts. Object-based SKELETAL animation (build a character out of
    multiple Parts/Sprites grouped together, then pose+keyframe them),
    NOT sprite-sheet animation — see animation.py's Animator for that.

    Attach this to a Group. Doesn't have plain FIELDS like other
    components — it's edited through the dedicated Rig Editor (F7), see
    rig_ui.py.
    """

    def __init__(self, name: str = "RigAnimator") -> None:
        super().__init__("RigAnimator", name)
        from rig_animation import RigAnimator
        self.rig = RigAnimator()

    def to_dict(self) -> Dict[str, Any]:
        d = super().to_dict()
        d["rig"] = self.rig.to_dict()
        return d

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "RigAnimatorComponent":
        from rig_animation import RigAnimator
        c = cls(name=d.get("name", "RigAnimator"))
        c.enabled = d.get("enabled", True)
        c.rig = RigAnimator.from_dict(d.get("rig", {}))
        return c


# ─── Networked Component ───────────────────────────────────────────────────

class NetworkedComponent(BaseComponent):
    """
    Marks this object for automatic multiplayer synchronization — attach
    it to anything you want kept in sync between the Host and every
    connected Client (players, projectiles, pickups, anything that
    needs to look the same on every machine). See networking.py.

    The HOST is authoritative: it periodically broadcasts this object's
    x/y/rotation to every connected Client. A Client receives those
    updates and smoothly interpolates toward them (see physics.py)
    instead of running its own physics/AI for this object — simulating
    it independently on every machine would drift out of sync, so on a
    Client an object with this component generally should NOT also
    have physics_enabled actively driving it locally; let the network
    do the moving there.

    owner_id — informational only: which connected client (0 = host)
               conceptually "controls" this object, e.g. so your input
               script can check:
                   net = self.get_component("Networked")
                   if network.local_id == net.owner_id:
                       # this is MY player — read local input here
               The engine doesn't enforce this itself — movement
               authority always stays with the host in this version.
    """

    FIELDS: List[Tuple[str, str, Any, str]] = [
        ("owner_id",       "int",   0,    "Owner Client ID (0=host)"),
        ("sync_transform", "bool",  True, "Sync Position/Rotation"),
        ("smoothing",      "float", 12.0, "Client Smoothing Speed"),
    ]

    def __init__(self, name: str = "Networked") -> None:
        super().__init__("Networked", name)
        self.owner_id: int       = 0
        self.sync_transform: bool = True
        self.smoothing: float    = 12.0
        # Runtime only — latest transform received from the host, or
        # None until the first one arrives.
        self._target: Optional[Tuple[float, float, float]] = None

    def receive_transform(self, x: float, y: float, rotation: float) -> None:
        self._target = (x, y, rotation)

    def update(self, dt: float, obj: "GameObject") -> None:
        """Called every frame during Play, CLIENTS ONLY (see
        physics.py) — smoothly moves obj toward the latest transform
        received from the host instead of snapping to it."""
        if self._target is None:
            return
        tx, ty, trot = self._target
        t = min(1.0, self.smoothing * dt)
        obj.x += (tx - obj.x) * t
        obj.y += (ty - obj.y) * t
        dr = ((trot - obj.rotation + 180) % 360) - 180
        obj.rotation += dr * t

    def to_dict(self) -> Dict[str, Any]:
        d = super().to_dict()
        d.update({f: getattr(self, f) for f, _, _, _ in self.FIELDS})
        return d

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "NetworkedComponent":
        c = cls(name=d.get("name", "Networked"))
        c.enabled = d.get("enabled", True)
        for f, t, default, _ in cls.FIELDS:
            setattr(c, f, d.get(f, default))
        return c


# ─── Component Registry ───────────────────────────────────────────────────────

from particles import ParticleComponent

COMPONENT_TYPES: Dict[str, Any] = {
    "Script":      ScriptComponent,
    "Behavior":    BehaviorComponent,
    "PhysicsBody": PhysicsBodyComponent,
    "Collider":    ColliderComponent,
    "Tag":         TagComponent,
    "AudioSource": AudioSourceComponent,
    "Light":       LightComponent,
    "Spawner":     SpawnerComponent,
    "Particles":   ParticleComponent,
    "RigAnimator": RigAnimatorComponent,
    "Networked":   NetworkedComponent,
}

COMPONENT_ICONS: Dict[str, str] = {
    "Script":      "📜",
    "Behavior":   "↪",
    "PhysicsBody": "⚛",
    "Collider":    "⬡",
    "Tag":         "🏷",
    "AudioSource": "♪",
    "Light":       "✦",
    "Spawner":     "⊕",
    "Particles":   "✺",
    "RigAnimator": "🦴",
    "Networked":   "🌐",
}

COMPONENT_COLORS: Dict[str, ColorTuple] = {
    "Script":      (100, 140, 220),
    "Behavior":    (120, 190, 230),
    "PhysicsBody": (220, 150, 80),
    "Collider":    (80,  200, 150),
    "Tag":         (200, 200, 80),
    "AudioSource": (180, 100, 220),
    "Light":       (255, 220, 100),
    "Spawner":     (200, 150, 255),
    "Particles":   (255, 160, 60),
    "RigAnimator": (190, 140, 255),
    "Networked":   (100, 220, 200),
}


def component_from_dict(d: Dict[str, Any]) -> BaseComponent:
    t = d.get("comp_type", d.get("type", "Script"))
    cls = COMPONENT_TYPES.get(t, ScriptComponent)
    return cls.from_dict(d)


# ─── Component List ───────────────────────────────────────────────────────────

class ComponentList:
    """Ordered list of components on one object."""

    def __init__(self) -> None:
        self._items: List[BaseComponent] = []

    def add(self, component: BaseComponent) -> BaseComponent:
        self._items.append(component)
        return component

    def add_new(self, comp_type: str) -> BaseComponent:
        """Create and add a new component by type string."""
        cls = COMPONENT_TYPES.get(comp_type, ScriptComponent)
        c: BaseComponent = cls()
        self._items.append(c)
        return c

    def remove(self, component: BaseComponent) -> None:
        if component in self._items:
            self._items.remove(component)

    def get(self, name: str) -> Optional[BaseComponent]:
        for c in self._items:
            if c.name == name:
                return c
        return None

    def get_by_type(self, comp_type: str) -> Optional[BaseComponent]:
        for c in self._items:
            if c.comp_type == comp_type:
                return c
        return None

    def all_of_type(self, comp_type: str) -> List[BaseComponent]:
        return [c for c in self._items if c.comp_type == comp_type]

    def move_up(self, component: BaseComponent) -> None:
        idx = self._items.index(component)
        if idx > 0:
            self._items[idx], self._items[idx - 1] = self._items[idx - 1], self._items[idx]

    def move_down(self, component: BaseComponent) -> None:
        idx = self._items.index(component)
        if idx < len(self._items) - 1:
            self._items[idx], self._items[idx + 1] = self._items[idx + 1], self._items[idx]

    def __iter__(self) -> Iterator[BaseComponent]:
        return iter(self._items)

    def __len__(self) -> int:
        return len(self._items)

    def __getitem__(self, i: int) -> BaseComponent:
        return self._items[i]

    def to_list(self) -> List[Dict[str, Any]]:
        return [c.to_dict() for c in self._items]

    @classmethod
    def from_list(cls, data: List[Dict[str, Any]]) -> "ComponentList":
        cl = cls()
        for d in (data or []):
            try:
                cl._items.append(component_from_dict(d))
            except Exception as e:
                print(f"[ComponentList] failed to restore: {e}")
        return cl


# ─── Component Proxy (exposed to scripts as `component`) ─────────────────────

class ComponentProxy:
    """Safe proxy for a ScriptComponent, exposed in scripts as `component`."""

    def __init__(self, comp: ScriptComponent) -> None:
        self._comp = comp

    @property
    def name(self) -> str:
        return self._comp.name

    @property
    def enabled(self) -> bool:
        return self._comp.enabled

    @enabled.setter
    def enabled(self, v: bool) -> None:
        self._comp.enabled = bool(v)

    def __repr__(self) -> str:
        return f"<Component '{self._comp.name}' enabled={self._comp.enabled}>"


# ─── Spawner Proxy (exposed via self.get_component("Spawner")) ───────────────

class SpawnerProxy:
    """
    Safe control surface for a SpawnerComponent, returned by
    self.get_component("Spawner") so scripts can drive it directly.

    Example — Chrome Dino style obstacle spawner:
        def on_start():
            spawner = self.get_component("Spawner")
            spawner.interval = 1.5

        def on_update(dt):
            spawner = self.get_component("Spawner")
            # Speed up spawning over time
            spawner.interval = max(0.5, spawner.interval - 0.01 * dt)

        def on_keydown(key):
            if key == "space":
                # Force an extra obstacle right now, ignoring the timer
                self.get_component("Spawner").spawn_now()
    """

    def __init__(self, comp: SpawnerComponent, obj: "GameObject") -> None:
        self._comp = comp
        self._obj  = obj

    # ── Simple field passthroughs ───────────────────────────────────────────
    @property
    def enabled(self) -> bool:
        return self._comp.enabled

    @enabled.setter
    def enabled(self, v: bool) -> None:
        self._comp.enabled = bool(v)

    @property
    def template_name(self) -> str:
        return self._comp.template_name

    @template_name.setter
    def template_name(self, v: str) -> None:
        self._comp.template_name = str(v)

    @property
    def interval(self) -> float:
        return self._comp.interval

    @interval.setter
    def interval(self, v: float) -> None:
        self._comp.interval = float(v)

    @property
    def offset_x(self) -> float:
        return self._comp.offset_x

    @offset_x.setter
    def offset_x(self, v: float) -> None:
        self._comp.offset_x = float(v)

    @property
    def offset_y(self) -> float:
        return self._comp.offset_y

    @offset_y.setter
    def offset_y(self, v: float) -> None:
        self._comp.offset_y = float(v)

    @property
    def max_count(self) -> int:
        return self._comp.max_count

    @max_count.setter
    def max_count(self, v: int) -> None:
        self._comp.max_count = int(v)

    @property
    def auto_destroy_x(self) -> float:
        return self._comp.auto_destroy_x

    @auto_destroy_x.setter
    def auto_destroy_x(self, v: float) -> None:
        self._comp.auto_destroy_x = float(v)

    @property
    def spawned_count(self) -> int:
        """How many copies this spawner currently has alive."""
        return len(self._comp._spawned)

    # ── Actions ──────────────────────────────────────────────────────────────
    def spawn_now(self) -> Any:
        """
        Force an immediate spawn, ignoring the interval timer
        (still respects max_count). Returns an ObjectProxy for the new
        object, or None if nothing was spawned.
        """
        import builtins
        world  = getattr(builtins, "_engine_world",   None)
        runner = getattr(builtins, "_engine_scripts", None)
        if world is None:
            return None
        raw_copy = self._comp.spawn_now(self._obj, world, runner)
        if raw_copy is None:
            return None
        from scripting import ObjectProxy
        return ObjectProxy(raw_copy)

    def reset(self) -> None:
        """Clear all tracked spawned copies and reset the spawn timer."""
        self._comp.reset()

    def __repr__(self) -> str:
        return (f"<Spawner template='{self._comp.template_name}' "
                f"interval={self._comp.interval} enabled={self._comp.enabled}>")
