"""
web3d — Python core engine (runs inside Pyodide in the browser).

Mirrors the structure of the desktop 2D engine so most ideas carry over:
world / objects / props / components / scripting run here in Python; the
browser's Three.js renderer is a THIN view — it only draws what this
engine tells it to (`snapshot()`), and feeds real keyboard/mouse input in
every frame via `engine_frame()`.

The whole engine + game code executes inside ONE shared Python namespace
(the boot process exec()s each source block with the same globals dict),
so game scripts call engine names directly (world, engine, ...).
"""

import math

# ─── Vector3 ──────────────────────────────────────────────────────────────────

class Vector3:
    __slots__ = ("x", "y", "z")

    def __init__(self, x=0.0, y=0.0, z=0.0):
        self.x = float(x); self.y = float(y); self.z = float(z)

    def __add__(self, o):   return Vector3(self.x + o.x, self.y + o.y, self.z + o.z)
    def __sub__(self, o):   return Vector3(self.x - o.x, self.y - o.y, self.z - o.z)
    def __mul__(self, s):   return Vector3(self.x * s, self.y * s, self.z * s)
    __rmul__ = __mul__
    def length(self):       return math.sqrt(self.x * self.x + self.y * self.y + self.z * self.z)
    def dot(self, o):       return self.x * o.x + self.y * o.y + self.z * o.z
    def cross(self, o):     return Vector3(self.y * o.z - self.z * o.y,
                                           self.z * o.x - self.x * o.z,
                                           self.x * o.y - self.y * o.x)
    def normalized(self):
        l = self.length()
        return Vector3(self.x / l, self.y / l, self.z / l) if l else Vector3()
    def _t(self):           return (self.x, self.y, self.z)


# ─── Components ───────────────────────────────────────────────────────────────

class Component:
    def __init__(self, comp_type, name):
        self.id = 0
        self.comp_type = comp_type
        self.name = name
        self.enabled = True


class Collider(Component):
    """kind: 'aabb' (sized by the object) | 'sphere' (sized by object radius)."""
    def __init__(self, name="Collider", is_trigger=False, kind="aabb"):
        super().__init__("Collider", name)
        self.is_trigger = is_trigger
        self.kind = kind


class PhysicsBody(Component):
    def __init__(self, name="PhysicsBody"):
        super().__init__("PhysicsBody", name)
        self.velocity = Vector3()
        self.gravity_scale = 1.0
        self.bounce = 0.0
        self.drag = 0.0
        self.freeze_x = False
        self.freeze_y = False
        self.freeze_z = False


class Tag(Component):
    def __init__(self, name="Tag", *tags):
        super().__init__("Tag", name)
        self.tags = list(tags)

    def get_tags(self):
        return [t for t in self.tags if t]


class Spawner(Component):
    def __init__(self, name="Spawner", template_name="", interval=2.0):
        super().__init__("Spawner", name)
        self.template_name = template_name
        self.interval = interval
        self.offset_x = 0.0
        self.offset_y = 0.0
        self.offset_z = 0.0
        self.max_count = 0          # 0 = unlimited
        self.auto_destroy_x = 0.0   # 0 = off; despawn when passing this x
        self.spawn_on_start = True
        self._timer = 0.0
        self._spawned = 0


class AudioSource(Component):
    def __init__(self, name="AudioSource"):
        super().__init__("AudioSource", name)
        self.audio_path = ""
        self.volume = 1.0
        self.loop = False
        self.play_on_start = False


class Light(Component):
    def __init__(self, name="Light"):
        super().__init__("Light", name)
        self.color = (255, 240, 200)
        self.intensity = 1.0


# ─── GameObject3D ─────────────────────────────────────────────────────────────

class GameObject3D:
    _next_id = 1

    def __init__(self, name, mesh, x=0, y=0, z=0):
        self.id = GameObject3D._next_id; GameObject3D._next_id += 1
        self.name = name
        self.mesh = mesh                      # "box"|"sphere"|"plane"|"cylinder"|"cone"|"capsule"
        self.x = x; self.y = y; self.z = z
        self.rx = 0.0; self.ry = 0.0; self.rz = 0.0   # euler degrees
        self.sx = 1.0; self.sy = 1.0; self.sz = 1.0
        self.size_x = 1.0; self.size_y = 1.0; self.size_z = 1.0
        self.radius = 0.5                     # sphere / cylinder / cone / capsule
        self.height = 1.0                     # cylinder / capsule
        self.pitch = 0.0                      # camera pitch (degrees), rendered 'YXZ'
        self.color = (120, 160, 230)
        self.visible = True
        self.alpha = 1.0
        self.collidable = False
        self.script = ""
        self.props = {}                       # key -> {"value","type","label","networked"}
        self.components = []
        self.parent = ""                      # optional parent object NAME (simple follow)
        self._px = 0.0; self._py = 0.0; self._pz = 0.0   # local offset when parented
        self._script_state = None             # scripting.ScriptInstance
        self._last_pos = None                 # for collision diffing

    # component helpers -------------------------------------------------------
    def add(self, comp):
        comp.id = len(self.components) + 1
        self.components.append(comp)
        return comp

    def get(self, comp_type):
        for c in self.components:
            if c.comp_type == comp_type:
                return c
        return None

    def has_tag(self, *tags):
        t = self.get("Tag")
        if not t:
            return False
        return any(tag in t.tags for tag in tags)

    # geometry deduced from the smallest enclosing box (for AABB tests) -------
    def aabb(self):
        if self.mesh in ("sphere", "capsule"):
            return (self.x - self.radius, self.y - self.height / 2.0 if self.mesh == "capsule" else self.y - self.radius,
                    self.z - self.radius,
                    self.x + self.radius,
                    self.y + self.height / 2.0 if self.mesh == "capsule" else self.y + self.radius,
                    self.z + self.radius)
        # box / plane / cylinder / cone — floored AABB from size
        sx = abs(self.size_x) * self.sx; sy = abs(self.size_y) * self.sy; sz = abs(self.size_z) * self.sz
        return (self.x - sx / 2.0, self.y - sy / 2.0, self.z - sz / 2.0,
                self.x + sx / 2.0, self.y + sy / 2.0, self.z + sz / 2.0)


# ─── World ────────────────────────────────────────────────────────────────────

class World3D:
    """Owns all objects and the shared gameplay loop. Mirrors `world` global."""

    def __init__(self):
        self.objects = []
        self.templates = {}                  # name -> phantom object to clone
        self.gravity = 20.0                  # units/sec^2 (down = -y)
        self.scene_data = None
        self.camera = GameObject3D("Camera", "sphere", 0, 2, 8)
        self.camera.radius = 0.25
        self.camera.visible = False
        self._id_map = {}

    # ── find / query ─────────────────────────────────────────────────────────
    def _by_id(self):
        self._id_map = {o.id: o for o in self.objects}
        return self._id_map

    def find(self, name):
        for o in self.objects:
            if o.name == name:
                return o
        return None

    def find_by_tag(self, tag):
        return [o for o in self.objects if o.has_tag(tag)]

    def find_all(self, object_type=None):
        if object_type is None:
            return list(self.objects)
        return [o for o in self.objects if o.mesh == object_type]

    def _center(self, o):
        return (o.x, o.y, o.z)

    def find_nearest(self, x, y, z, object_type=None):
        best, bd = None, None
        for o in self.objects:
            if object_type and o.mesh != object_type:
                continue
            d = (o.x - x) ** 2 + (o.y - y) ** 2 + (o.z - z) ** 2
            if bd is None or d < bd:
                best, bd = o, d
        return best

    # ── creation ─────────────────────────────────────────────────────────────
    def _add(self, obj):
        if self.find(obj.name) is not None:
            base, n = obj.name, 1
            while self.find(f"{base}_{n}"):
                n += 1
            obj.name = f"{base}_{n}"
        self.objects.append(obj)
        return obj

    def add_box(self, name, x=0, y=1, z=0, size=(1, 1, 1), color=(120, 160, 230), **kw):
        o = GameObject3D(name, "box", x, y, z)
        o.size_x, o.size_y, o.size_z = size
        o.color = tuple(color)
        o.collidable = kw.get("collidable", True)
        return self._add(o)

    def add_sphere(self, name, x=0, y=1, z=0, radius=0.5, color=(230, 120, 120), **kw):
        o = GameObject3D(name, "sphere", x, y, z)
        o.radius = radius
        o.color = tuple(color)
        o.collidable = kw.get("collidable", True)
        return self._add(o)

    def add_plane(self, name, x=0, y=0, z=0, size=(20, 1, 20), color=(70, 90, 70), **kw):
        o = GameObject3D(name, "plane", x, y, z)
        o.size_x, o.size_y, o.size_z = size
        o.color = tuple(color)
        o.visible = True
        return self._add(o)

    def add_cylinder(self, name, x=0, y=1, z=0, radius=0.4, height=1.0, color=(200, 200, 210), **kw):
        o = GameObject3D(name, "cylinder", x, y, z)
        o.radius, o.height = radius, height
        o.color = tuple(color)
        o.collidable = kw.get("collidable", True)
        return self._add(o)

    def add_cone(self, name, x=0, y=1, z=0, radius=0.4, height=1.0, color=(170, 170, 60), **kw):
        o = GameObject3D(name, "cone", x, y, z)
        o.radius, o.height = radius, height
        o.color = tuple(color)
        o.collidable = kw.get("collidable", True)
        return self._add(o)

    def add_capsule(self, name, x=0, y=1, z=0, radius=0.4, height=1.2, color=(90, 180, 240), **kw):
        o = GameObject3D(name, "capsule", x, y, z)
        o.radius, o.height = radius, height
        o.color = tuple(color)
        o.collidable = kw.get("collidable", True)
        return self._add(o)

    def define_template(self, name, build_fn):
        """Register a builder so `spawn(name, x, y, z)` can clone it later.
        The 2D engine clones scene objects; here builders are the explicit
        equivalent (a template never appears in the world itself)."""
        self.templates[name] = build_fn

    def spawn(self, template_name, x, y, z, **overrides):
        build = self.templates.get(template_name)
        if build is None:
            return None
        obj = build()
        obj.x += x; obj.y += y; obj.z += z
        for k, v in overrides.items():
            if hasattr(obj, k):
                setattr(obj, k, v)
        self.objects.append(obj)
        return obj

    def destroy(self, obj):
        if obj in self.objects:
            self.objects.remove(obj)


# ─── Props (custom properties, mirrors the 2D engine) ────────────────────────


# ─── Input (fed by the browser every frame) ──────────────────────────────────

class InputProxy:
    """Mirrors input.* — raw keys, edges, mouse, and rebindable actions."""

    _FRIENDLY = {"left": "arrowleft", "right": "arrowright", "up": "arrowup",
                 "down": "arrowdown", "space": " ", "enter": "enter",
                 "shift": "shift", "ctrl": "control", "escape": "escape"}

    def __init__(self):
        self.actions = {}                  # name -> [binding dicts]
        self._keys = set()
        self._prev_keys = set()
        self._mouse_down = 0
        self._mouse_dx = 0.0
        self._mouse_dy = 0.0
        self._click_id = None              # object id hit by JS raycast this frame
        self.scroll_y = 0
        self._mouse_uv = (0.5, 0.5)
        self._gamepad = None               # supplied by JS when present

    def clear_edges(self):
        self._click_id = None
        self._mouse_dx = 0.0
        self._mouse_dy = 0.0
        self.scroll_y = 0

    def _resolve(self, name):
        name = self._FRIENDLY.get(name, name)
        return name.lower()

    def key(self, name):
        return self._resolve(name) in self._keys

    def pressed(self, name):
        k = self._resolve(name)
        return k in self._keys and k not in self._prev_keys

    def released(self, name):
        k = self._resolve(name)
        return k not in self._keys and k in self._prev_keys

    @property
    def mouse_x(self):
        return self._mouse_uv[0]

    @property
    def mouse_y(self):
        return self._mouse_uv[1]

    @property
    def mouse_dx(self):
        return self._mouse_dx

    @property
    def mouse_dy(self):
        return self._mouse_dy

    def mouse_down(self, button=0):
        return bool(self._mouse_down & (1 << button))

    def _action_active(self, binding):
        t = binding.get("type")
        if t == "key":
            return self.key(binding.get("key", ""))
        if t == "mouse":
            return self.mouse_down(binding.get("button", 0))
        if t == "gamepad":
            return bool(self._gamepad) and self._gamepad.get(binding.get("name")) is not None and \
                bool(self._gamepad[binding["name"]])
        return False

    def action(self, name):
        for b in self.actions.get(name, []):
            if self._action_active(b):
                return True
        return False

    def action_axis(self, neg, pos):
        v = 0.0
        if self.action(neg):
            v -= 1.0
        if self.action(pos):
            v += 1.0
        return v


# ─── Time / Save / Game (globals) ────────────────────────────────────────────

class Time:
    def __init__(self):
        self.elapsed = 0.0
        self.frame = 0
        self.delta = 0.0
        self.scale = 1.0


class GameState(dict):
    def get(self, key, default=None):
        return dict.get(self, key, default)

    def set(self, key, value):
        self[key] = value

    def increment(self, key, amount=1):
        self[key] = self.get(key, 0) + amount
        return self[key]

    def has(self, key):
        return key in self

    def delete(self, key):
        self.pop(key, None)


class SaveState:
    """Persists to localStorage through the enginebridge module."""

    def __init__(self, storage):
        self._slot = "default"
        self._s = storage

    def _data(self):
        return self._s.load(self._slot)

    def get(self, key, default=None):
        return self._data().get(key, default)

    def set(self, key, value):
        d = self._data(); d[key] = value
        self._s.save(self._slot, d)

    def increment(self, key, amount=1):
        d = self._data(); d[key] = d.get(key, 0) + amount
        self._s.save(self._slot, d)
        return d[key]

    def has(self, key):
        return key in self._data()

    def delete(self, key):
        d = self._data(); d.pop(key, None)
        self._s.save(self._slot, d)

    def clear(self):
        self._s.save(self._slot, {})


# ─── Audio / Network bridges ─────────────────────────────────────────────────

class Audio:
    def __init__(self, bridge):
        self._b = bridge

    def play(self, path, volume=1.0, loop=False):
        try:
            self._b.audio_play(path, float(volume), bool(loop))
        except Exception:
            pass

    def tone(self, freq=440, dur=0.15, volume=0.5, waveform="square"):
        try:
            self._b.audio_tone(float(freq), float(dur), float(volume), waveform)
        except Exception:
            pass

    def stop_all(self):
        try:
            self._b.audio_stop_all()
        except Exception:
            pass


class Network:
    """Multi-tab realtime bus via BroadcastChannel. role = 'tab1'..'tabN'
    (the first tab to boot claims the host role for spawning)."""

    def __init__(self, bridge):
        self._b = bridge
        self.role = "tab"
        self.local_id = 0

    def rpc(self, event, *args):
        try:
            self._b.net_broadcast(event, list(args))
        except Exception:
            pass

    def poll(self):
        try:
            msgs = self._b.net_poll()
            return list(msgs or [])
        except Exception:
            return []


# ─── The Engine ───────────────────────────────────────────────────────────────

class Engine:
    def __init__(self, bridge_globals):
        self.bridge = bridge_globals
        self.world = World3D()
        self.input = InputProxy()
        self.time = Time()
        self.game = GameState()
        self.save = SaveState(bridge_globals)
        self.audio = Audio(bridge_globals)
        self.network = Network(bridge_globals)
        self._emitters = {}          # event_name -> []
        self._timers = []            # [ {'t','interval','times','i','fn','active','tag'} ]
        self._tweens = []
        self._collision_state = {}   # (idA,idB) -> last frame flags
        self._templates = {}
        self.hud = {}                # id -> {'label','text'}
        self.frame_world_scripts = []
        self.scripts = {}            # obj.id -> ScriptInstance (the runner)

    # ── registry / singleton plumbing used by scripts ───────────────────────
    def add_emitter(self, fn):
        self._emitters.setdefault(fn, True)

    # ── frame update ─────────────────────────────────────────────────────────
    def frame(self):
        self.time.delta = 0.016
        self.time.elapsed += self.time.delta * self.time.scale
        self.time.frame += 1

        self._run_timers()
        self._run_tweens()
        self._update_spawners()
        self._resolve_parents()
        self._run_scripts()
        self._step_physics()
        self._resolve_collisions(self.time.delta)
        self._network_messages()

    def _run_timers(self):
        for t in self._timers:
            if not t["active"]:
                continue
            t["t"] -= self.time.delta * self.time.scale
            if t["t"] <= 0:
                t["fn"]()
                t["times"] -= 1
                if t["times"] == 0:
                    t["active"] = False
                t["t"] = t["interval"]
        self._timers = [t for t in self._timers if t["active"]]

    def _run_tweens(self):
        for tw in list(self._tweens):
            tw["t"] += self.time.delta * self.time.scale
            f = min(1.0, tw["t"] / max(0.0001, tw["dur"]))
            obj, key, start, end = tw["obj"], tw["key"], tw["start"], tw["end"]
            ease = tw.get("ease") or (lambda x: x)
            if hasattr(obj, key):
                setattr(obj, key, start + (end - start) * ease(f))
            if f >= 1.0:
                self._tweens.remove(tw)
                if tw.get("on_done"):
                    tw["on_done"]()

    def _update_spawners(self):
        for o in self.world.objects:
            s = o.get("Spawner")
            if not s or not s.enabled:
                continue
            s._timer -= self.time.delta * self.time.scale
            if s._timer <= 0:
                s._timer = s.interval
                self._do_spawn(o, s)

    def _do_spawn(self, parent, s):
        if s.max_count and s._spawned >= s.max_count:
            return
        clone = self.world.spawn(s.template_name, parent.x + s.offset_x,
                                 parent.y + s.offset_y, parent.z + s.offset_z)
        if clone is None:
            return
        s._spawned += 1
        self._start_object_scripts(clone)
        self.fire_event("on_spawned", _wrap(clone))
        if s.auto_destroy_x:
            clone.auto_destroy_x = s.auto_destroy_x

    def _resolve_parents(self):
        for o in self.world.objects:
            if o.parent:
                p = self.world.find(o.parent)
                if p:
                    o.x = p.x + o._px
                    o.y = p.y + o._py
                    o.z = p.z + o._pz

    def _step_physics(self):
        dt = self.time.delta * self.time.scale
        for o in self.world.objects:
            body = o.get("PhysicsBody")
            if not body or not body.enabled:
                continue
            v = body.velocity
            if not body.freeze_y:
                v.y -= self.world.gravity * body.gravity_scale * dt
            if body.drag:
                damp = max(0.0, 1.0 - body.drag * dt)
                v.x *= damp; v.y *= damp; v.z *= damp
            o.x += v.x * dt
            o.y += v.y * dt
            o.z += v.z * dt
            if self.world.gravity and not body.freeze_y and v.y < 0:
                # ground plane lives with its top at y=0
                miny = self._floor_y(o)
                if o.y < miny:
                    o.y = miny
                    if body.bounce > 0:
                        v.y = -v.y * body.bounce
                    else:
                        v.y = 0.0
                    if abs(v.y) < 0.01:
                        v.y = 0.0

    def _floor_y(self, o):
        if o.mesh == "capsule":
            return o.height / 2.0
        if o.mesh == "cylinder":
            return o.height / 2.0
        if o.mesh == "sphere":
            return o.radius
        return abs(o.size_y) * o.sy / 2.0

    def _overlap(self, a, b):
        return not (a[3] <= b[0] or b[3] <= a[0] or
                    a[4] <= b[1] or b[4] <= a[1] or
                    a[5] <= b[2] or b[5] <= a[2])

    def _resolve_collisions(self, dt):
        world = self.world
        colliders = [o for o in world.objects if o.collidable]
        by_id = {o.id: o for o in world.objects}
        touching = set()
        for i in range(len(colliders)):
            for j in range(i + 1, len(colliders)):
                a, b = colliders[i], colliders[j]
                if (a.parent and a.parent == b.name) or (b.parent and b.parent == a.name):
                    continue
                ca, cb = a.get("Collider"), b.get("Collider")
                if (ca and not ca.enabled) or (cb and not cb.enabled):
                    continue
                aa, ab = a.aabb(), b.aabb()
                if not self._overlap(aa, ab):
                    continue
                key = (a.id, b.id)
                touching.add(key)
                was = self._collision_state.get(key, False)
                trigger = (ca and ca.is_trigger) or (cb and cb.is_trigger)
                if trigger:
                    phase = "on_trigger_enter" if not was else "on_trigger_stay"
                else:
                    self._separate(a, b, aa, ab)
                    phase = "on_collision_enter" if not was else "on_collision_stay"
                self._fire_pair(a, b, phase)
                self._collision_state[key] = True
        # exits — pairs that were touching last frame but not this one
        for key, was in list(self._collision_state.items()):
            if was and key not in touching:
                a = by_id.get(key[0]); b = by_id.get(key[1])
                if a is not None and b is not None:
                    ca = a.get("Collider"); cb = b.get("Collider")
                    trigger = (ca and ca.is_trigger) or (cb and cb.is_trigger)
                    phase = "on_trigger_exit" if trigger else "on_collision_exit"
                    self._fire_pair(a, b, phase)
                self._collision_state[key] = False

    def _separate(self, a, b, aa, ab):
        """Resolve two solid AABBs: push apart along the axis of least
        penetration so they never stack (lightweight 3D AABB solver)."""
        over_x = min(aa[3], ab[3]) - max(aa[0], ab[0])
        over_y = min(aa[4], ab[4]) - max(aa[1], ab[1])
        over_z = min(aa[5], ab[5]) - max(aa[2], ab[2])
        axis = min((over_x, 0), (over_y, 1), (over_z, 2), key=lambda t: t[0])
        amount, dim = axis
        if amount <= 0:
            return
        center_a, center_b = a.x, b.x
        if dim == 1:
            center_a, center_b = a.y, b.y
        elif dim == 2:
            center_a, center_b = a.z, b.z
        sign = 1.0 if center_a <= center_b else -1.0
        half = amount / 2.0
        if dim == 0:
            a.x -= sign * half; b.x += sign * half
        elif dim == 1:
            a.y -= sign * half; b.y += sign * half
        else:
            a.z -= sign * half; b.z += sign * half

    def _proxy_arg(self, x):
        if isinstance(x, GameObject3D) and not hasattr(x, "_raw"):
            return ObjectProxy(x, self)
        return x

    def _fire_pair(self, a, b, handler):
        ra = self.scripts.get(a.id)
        rb = self.scripts.get(b.id)
        if ra and a.script:
            ra.call_hook(handler, self._proxy_arg(b))
        if rb and b.script:
            rb.call_hook(handler, self._proxy_arg(a))

    # ── firing emit() events ────────────────────────────────────────────────
    def fire_event(self, event, *args):
        for o in self.world.objects:
            if not o.script:
                continue
            runner = self.scripts.get(o.id)
            if runner:
                runner.call_hook(event, *[self._proxy_arg(x) for x in args])

    def emit(self, event, *args):
        self.fire_event(event, *args)

    # ── scripts bootstrap ────────────────────────────────────────────────────
    def _start_object_scripts(self, obj):
        if not obj.script:
            return
        runner = ScriptInstance(self, obj)   # defined in the shared namespace
        obj._script_state = runner
        self.scripts[obj.id] = runner
        runner.compile_and_start()

    def start_scripts(self):
        for o in self.world.objects:
            self._start_object_scripts(o)

    def _run_scripts(self):
        for runner in list(self.scripts.values()):
            runner.update(self.time.delta * self.time.scale)
        # keyboard edges → on_keydown / on_key_up
        for key in self.input._prev_keys - self.input._keys:
            for runner in list(self.scripts.values()):
                runner.call_hook("on_key_up", key)
        for key in self.input._keys - self.input._prev_keys:
            for runner in list(self.scripts.values()):
                runner.call_hook("on_keydown", key)
        # mouse click → on_click on the object the renderer ray-hit
        if self.input._click_id:
            target = self.world._by_id().get(self.input._click_id)
            if target is not None:
                runner = self.scripts.get(target.id)
                if runner:
                    runner.call_hook("on_click", 0)

    def _network_messages(self):
        for msg in self.network.poll():
            event, args = msg[0], list(msg[1:])
            for runner in list(self.scripts.values()):
                runner.call_hook("on_" + event, *args)

    # ── snapshot for the renderer ────────────────────────────────────────────
    def snapshot(self):
        objs = []
        for o in self.world.objects:
            if not o.visible and o.mesh != "plane":
                continue
            objs.append({
                "id": o.id, "name": o.name, "mesh": o.mesh,
                "x": o.x, "y": o.y, "z": o.z,
                "rx": o.rx, "ry": o.ry, "rz": o.rz,
                "sx": o.sx, "sy": o.sy, "sz": o.sz,
                "size_x": o.size_x, "size_y": o.size_y, "size_z": o.size_z,
                "radius": o.radius, "height": o.height, "pitch": o.pitch,
                "color": list(o.color), "alpha": o.alpha, "visible": o.visible,
            })
        cam = self.world.camera
        return {
            "objects": objs,
            "camera": {"x": cam.x, "y": cam.y, "z": cam.z,
                       "yaw": cam.ry, "pitch": cam.pitch, "fov": 60},
            "hud": [{"id": k, "label": v.get("label", ""), "text": v.get("text", "")}
                    for k, v in self.hud.items()],
        }

    def ui_set(self, uid, text, label=None):
        entry = self.hud.setdefault(uid, {"label": uid, "text": ""})
        entry["text"] = str(text)
        if label is not None:
            entry["label"] = str(label)

    # ── helper globals for scripts ───────────────────────────────────────────
    def _make_script_globals(self, obj):
        """Names injected into every object script's exec() namespace.
        WorldProxy / ObjectProxy / Vector3 / etc. come from the shared
        namespace the engine and scripting core were compiled into."""
        import math as m
        import random as r
        return {
            "world":        WorldProxy(self),
            "input":        self.input,
            "game":         self.game,
            "save":         self.save,
            "time":         self.time,
            "audio":        self.audio,
            "network":      self.network,
            "engine":       self,
            "math":         m,
            "random":       r,
            "Vector3":      Vector3,
            "vec":          Vector3,
            "prop":         (lambda key, default=None, type_hint="auto", label=None:
                             self.prop(obj, key, default, type_hint, label)),
            "spawn":        (lambda name, x=0, y=0, z=0, **kw:
                             self._spawn_proxy(name, x, y, z, kw)),
            "destroy":      (lambda target=None: self._destroy_as_global(target, obj)),
            "emit":         self.emit,
            "tween":        self.tween,
            "after":        self.after,
            "every":        self.every,
            "cancel_timer": self.cancel_timer,
            "ui_set":       self.ui_set,
        }

    def _spawn_proxy(self, name, x, y, z, kw):
        o = self.world.spawn(name, x, y, z, **kw)
        if o is None:
            return None
        self._start_object_scripts(o)
        return ObjectProxy(o, self)

    def _destroy_as_global(self, target, default_obj):
        obj = target
        if obj is not None and hasattr(obj, "_raw"):
            obj = obj._raw()
        if obj is None:
            obj = default_obj
        if obj is not None:
            self.world.destroy(obj)
            self.scripts.pop(obj.id, None)

    def prop(self, obj, key, default=None, type_hint="auto", label=None):
        meta = obj.props.setdefault(key, {"value": default, "type": type_hint,
                                          "label": label or key, "networked": False})
        if label:
            meta["label"] = label
        return meta["value"]

    def tween(self, obj, key, end, duration=1.0, easing="linear", on_done=None):
        start = getattr(obj, key, 0.0)
        def ease(f):
            if easing == "ease_out":
                return 1 - (1 - f) ** 2
            if easing == "ease_in":
                return f * f
            if easing == "ease_in_out":
                return f * f * (3 - 2 * f)
            return f
        handle = {"obj": obj, "key": key, "start": start, "end": float(end),
                  "dur": float(duration), "t": 0.0, "ease": ease, "active": True,
                  "on_done": on_done}
        self._tweens.append(handle)
        return handle

    def after(self, seconds, fn):
        h = {"t": float(seconds), "interval": float(seconds), "times": 1,
             "fn": fn, "active": True}
        self._timers.append(h)
        return h

    def every(self, seconds, fn, times=0):
        h = {"t": float(seconds), "interval": float(seconds), "times": times,
             "fn": fn, "active": True}
        self._timers.append(h)
        return h

    def cancel_timer(self, handle):
        if handle is not None:
            handle["active"] = False


def _wrap(o):
    return o  # engines expose raw objects to scripts


# ─── module-level boot state, driven by the browser ──────────────────────────

ENGINE = None


def _make_action_binding(d):
    return d


def engine_set_actions(actions_json):
    import json
    try:
        data = json.loads(actions_json)
    except Exception:
        return
    if ENGINE is not None:
        ENGINE.input.actions = data.get("actions", {})


def _bind_input(eng, im):
    """Sync one frame of browser input into the engine's InputProxy."""
    ins = eng.input
    ins._prev_keys = set(ins._keys)
    keys = im.get("keys") or []
    ins._keys = set(str(k).lower() for k in keys)
    ins._mouse_down = int(im.get("mouse_down") or 0)
    ins._mouse_dx = float(im.get("mdx") or 0.0)
    ins._mouse_dy = float(im.get("mdy") or 0.0)
    ins.scroll_y = int(im.get("scroll") or 0)
    ins._click_id = im.get("click_id")
    uv = im.get("uv")
    if uv and len(uv) >= 2:
        ins._mouse_uv = (float(uv[0]), float(uv[1]))
    pad = im.get("gamepad")
    ins._gamepad = pad if pad else None


def engine_frame(im, dt=0.016):
    """Step one frame and return a plain-JSON render snapshot."""
    if ENGINE is None:
        return None
    _bind_input(ENGINE, im)
    ENGINE.time.delta = float(dt)
    ENGINE.frame()
    snap = ENGINE.snapshot()
    snap["time"] = {"elapsed": ENGINE.time.elapsed,
                    "delta": ENGINE.time.delta,
                    "scale": ENGINE.time.scale}
    return snap


def engine_frame_json(im_json):
    """JSON-string variant of engine_frame() for the browser. The bridge
    exchanges strings (not objects) so JsProxy conversion quirks can't
    break the game loop."""
    import json
    try:
        im = json.loads(im_json)
    except Exception:
        im = {}
    snap = engine_frame(im, im.get("dt", 0.016))
    if snap is None:
        return "null"
    return json.dumps(snap)