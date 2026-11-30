"""
web3d — Python scripting runtime (Pyodide-safe).

Each object with a non-empty `script` string gets a ScriptInstance that
compiles the source into a sandboxed exec() namespace and drives the
standard lifecycle hooks. A small allowlist guards object attribute
reads/writes, mirroring the desktop engine's ObjectProxy.

Scripts get rich globals via engine._make_script_globals():
  self, world, input, game, save, time, audio, network,
  prop(), spawn(), destroy(), emit(), tween(), after(), every(),
  cancel_timer(), ui_set(), math, random, Vector3/vec.

Available hooks (define at top level):
  on_start(), on_update(dt), on_keydown(key), on_key_up(key),
  on_click(button), on_collision_enter(other), on_collision_stay(other),
  on_collision_exit(other), on_trigger_enter(other), on_trigger_stay(other),
  on_trigger_exit(other), on_spawned(copy), on_<event>(*args) via emit().
"""

import math as _math
import random as _random
import traceback


def _safe_builtins():
    import builtins
    allow = ("abs all any bool dict divmod enumerate filter float getattr hasattr "
             "int isinstance len list map max min pow range round set slice sorted "
             "str sum tuple type zip print").split()
    return {name: getattr(builtins, name) for name in allow if hasattr(builtins, name)}


# ─── object proxy ─────────────────────────────────────────────────────────────

_READABLE = {
    "x", "y", "z", "rx", "ry", "rz", "sx", "sy", "sz",
    "name", "mesh", "radius", "height", "size_x", "size_y", "size_z",
    "color", "alpha", "visible", "collidable", "parent", "pitch",
}
_WRITABLE = {
    "x", "y", "z", "rx", "ry", "rz", "sx", "sy", "sz",
    "color", "alpha", "visible", "collidable", "pitch",
}


class PropsProxy:
    def __init__(self, obj):
        self._obj = obj

    def __getitem__(self, key):
        return self._obj.props[key]["value"]

    def __setitem__(self, key, value):
        meta = self._obj.props.setdefault(key, {"value": value, "type": "auto",
                                                "label": key, "networked": False})
        meta["value"] = value

    def __contains__(self, key):
        return key in self._obj.props

    def get(self, key, default=None):
        if key in self._obj.props:
            return self._obj.props[key]["value"]
        return default

    def keys(self):
        return list(self._obj.props.keys())


class ObjectProxy:
    """Script-facing view of a GameObject3D. Only allowlisted attributes
    are reachable; everything else raises a friendly AttributeError."""

    def __init__(self, obj, engine):
        self._obj = obj
        self._engine = engine

    def _raw(self):
        return self._obj

    def __getattr__(self, name):
        if name in _READABLE:
            return getattr(self._obj, name)
        if name == "props":
            return PropsProxy(self._obj)
        if name.startswith("_"):  # scratch state on the object
            return getattr(self._obj, name)
        raise AttributeError(f"Script cannot read attribute '{name}'")

    def __setattr__(self, name, value):
        if name in ("_obj", "_engine"):
            super().__setattr__(name, value)
            return
        if name in _WRITABLE:
            setattr(self._obj, name, value)
            return
        if name.startswith("_"):
            setattr(self._obj, name, value)   # private scratch state on object
            return
        raise AttributeError(f"Script cannot write attribute '{name}'")

    # helpers ----------------------------------------------------------------
    def get_component(self, comp_type):
        return self._obj.get(comp_type)

    def has_tag(self, *tags):
        return self._obj.has_tag(*tags)

    def set_position(self, x, y, z):
        self._obj.x = float(x); self._obj.y = float(y); self._obj.z = float(z)

    def move_by(self, dx, dy, dz=0.0):
        self._obj.x += float(dx); self._obj.y += float(dy); self._obj.z += float(dz)

    def set_velocity(self, x, y, z):
        body = self._obj.get("PhysicsBody")
        if body:
            body.velocity.x, body.velocity.y, body.velocity.z = float(x), float(y), float(z)

    def destroy(self):
        self._engine.world.destroy(self._obj)
        self._engine.scripts.pop(self._obj.id, None)

    def __repr__(self):
        return f"<ObjectProxy {self._obj.name} ({self._obj.mesh})>"


class WorldProxy:
    def __init__(self, engine):
        self._engine = engine

    @property
    def world(self):
        return self._engine.world

    def find(self, name):
        o = self._engine.world.find(name)
        return ObjectProxy(o, self._engine) if o else None

    def find_all(self, mesh=None):
        return [ObjectProxy(o, self._engine) for o in self._engine.world.find_all(mesh)]

    def find_by_tag(self, tag):
        return [ObjectProxy(o, self._engine) for o in self._engine.world.find_by_tag(tag)]

    def find_nearest(self, x, y, z, mesh=None):
        o = self._engine.world.find_nearest(x, y, z, mesh)
        return ObjectProxy(o, self._engine) if o else None

    def create_box(self, name, x=0, y=1, z=0, size=(1, 1, 1), color=(120, 160, 230), **kw):
        o = self._engine.world.add_box(name, x, y, z, size=size, color=color, **kw)
        self._engine._start_object_scripts(o)
        return ObjectProxy(o, self._engine)

    def create_sphere(self, name, x=0, y=1, z=0, radius=0.5, color=(230, 120, 120), **kw):
        o = self._engine.world.add_sphere(name, x, y, z, radius=radius, color=color, **kw)
        self._engine._start_object_scripts(o)
        return ObjectProxy(o, self._engine)

    def create_capsule(self, name, x=0, y=1, z=0, radius=0.4, height=1.2, color=(90, 180, 240), **kw):
        o = self._engine.world.add_capsule(name, x, y, z, radius=radius, height=height, color=color, **kw)
        self._engine._start_object_scripts(o)
        return ObjectProxy(o, self._engine)

    @property
    def camera(self):
        return ObjectProxy(self._engine.world.camera, self._engine)

    @property
    def gravity(self):
        return self._engine.world.gravity

    @gravity.setter
    def gravity(self, value):
        self._engine.world.gravity = float(value)

    def add_physics(self, obj_proxy, **kw):
        body = PhysicsBody()   # shared namespace (engine.py)
        for k, v in kw.items():
            if hasattr(body, k):
                setattr(body, k, v)
        obj_proxy._raw().add(body)
        obj_proxy._raw().collidable = True
        return obj_proxy


# ─── ScriptInstance ───────────────────────────────────────────────────────────

class ScriptInstance:
    def __init__(self, engine, obj):
        self._engine = engine
        self._obj = obj
        self._code = obj.script or ""
        self._globals = {}
        self._valid = False
        self._error = None
        self._code_name = f"<{obj.name}>"

    def compile_and_start(self):
        self._valid = False
        w = self._engine._make_script_globals(self._obj)
        w.update({"self": ObjectProxy(self._obj, self._engine),
                  "__builtins__": _safe_builtins()})
        self._globals = w
        try:
            code = compile(self._code, self._code_name, "exec")
            exec(code, w)
            self._valid = True
        except Exception as e:
            self._error = str(e)
            self._log_error(f"Script compile error: {e}")
            return
        fn = w.get("on_start")
        if fn:
            self._call(fn)

    def _log_error(self, msg):
        try:
            self._engine.bridge.console_log(str(msg))
        except Exception:
            pass

    def _call(self, fn, *args):
        try:
            fn(*args)
            return True
        except Exception as e:
            self._error = str(e)
            self._log_error(f"[{self._obj.name}] Script error: {e}")
            try:
                self._log_error(traceback.format_exc(limit=3).strip().splitlines()[-1])
            except Exception:
                pass
            self._valid = False
            return False

    def call_hook(self, hook, *args):
        if not self._valid:
            return
        fn = self._globals.get(hook)
        if fn:
            self._call(fn, *args)

    def update(self, dt):
        if not self._valid:
            return
        fn = self._globals.get("on_update")
        if fn:
            self._call(fn, dt)