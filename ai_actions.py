"""Apply declarative scene actions produced by the AI Assistant.

The AI panel is advisory, but when the user asks it to *change the scene*
("add an enemy on the left", "make the coins smaller", "turn the player
red"...) the model can emit an ``ACTIONS:`` block (parsed by
gemini_ai.extract_actions) and the panel shows an **Apply** button that runs
them against the live world.

Supported ops (each value is a literal — numbers, strings, bools, tuples):
  create(type="Part"|"Sprite"|"Tilemap"|"UIButton"|"UILabel"|"UIBar"|"UIPanel",
         name="Goblin", x=400, y=200, width=40, height=60, ...)
  set(name="Player", prop="x", value=150)          # real attributes (see _SETTABLE)
  set(name="Player", prop="speed", value=250)      # anything else -> object.props
  add_script(name="Goblin", script="def on_update(dt):\\n    self.x += 30*dt")

Every call is validated and reported; nothing here ever executes arbitrary
Python — values arrive from the parser already literal-evaluated.
"""

from typing import Any, Callable, Dict, List, Optional, Tuple

# The object types the AI may create, mapped to "module:ClassName".
_CREATE_TYPES = {
    "Part":      "objects:Part",
    "Sprite":    "objects:Sprite",
    "Tilemap":   "objects:Tilemap",
    "Group":     "objects:Group",
    "UIButton":  "ui_objects:UIButton",
    "UILabel":   "ui_objects:UILabel",
    "UIBar":     "ui_objects:UIBar",
    "UIPanel":   "ui_objects:UIPanel",
    "UISlider":  "ui_objects:UISlider",
    "UIInput":   "ui_objects:UIInput",
    "UIImage":   "ui_objects:UIImage",
}

# Real attributes the AI may set directly on an object. Anything else that
# isn't a known attribute lands in the object's `props` dict instead.
_SETTABLE = {
    "name", "x", "y", "width", "height", "color", "shape", "rotation",
    "visible", "z_index", "locked", "physics_enabled", "collidable",
    "velocity_x", "velocity_y", "image_path", "text", "value", "max_value",
    "min_value", "tint", "bg_color", "border_color", "text_color",
    "value_color", "font_size",
}


def _make_object(cls, object_type: str, action: Dict[str, Any],
                 name: str) -> Any:
    """Construct an object of the requested type with sensible defaults."""
    if object_type == "Tilemap":
        return cls(name=name,
                   x=float(action.get("x", 0)), y=float(action.get("y", 0)),
                   columns=int(action.get("columns", 20)),
                   rows=int(action.get("rows", 15)),
                   tile_size=int(action.get("tile_size", 32)))
    return cls(name=name,
               x=float(action.get("x", 200)), y=float(action.get("y", 200)),
               width=float(action.get("width", 50)),
               height=float(action.get("height", 50)))


def _coerce(prop: str, value: Any) -> Any:
    """Coerce a literal to the attribute's expected type."""
    if prop in ("x", "y", "width", "height", "rotation"):
        return float(value)
    if prop in ("z_index",):
        return int(value)
    if prop in ("visible", "locked", "physics_enabled", "collidable"):
        return bool(value)
    if prop == "color":
        return value if isinstance(value, tuple) else _as_tuple(value)
    return value


def _as_tuple(value: Any) -> Any:
    if isinstance(value, tuple):
        return value
    if isinstance(value, list):
        return tuple(value)
    if isinstance(value, str):
        return value
    return tuple(value) if isinstance(value, (tuple, list)) else value


def _assign(obj: Any, prop: str, value: Any) -> None:
    """Write `value` onto `obj[prop]` when it's a real attribute, else into
    the object's custom `props` dict."""
    if hasattr(obj, prop) or prop in _SETTABLE:
        try:
            setattr(obj, prop, _coerce(prop, value))
        except Exception:
            obj.props[prop] = value
    else:
        obj.props[prop] = value


def _find_object(world: Any, name: str, aliases: Dict[str, str]) -> Any:
    name = aliases.get(name, name)
    for o in getattr(world, "objects", None) or []:
        if getattr(o, "name", None) == name:
            return o
    return None


def _unique_script_name(obj: Any) -> str:
    """Next free _SETTABLE-style Script component name, e.g. 'Script_2'."""
    existing = {getattr(c, "name", "") for c in getattr(obj, "components", None) or []}
    if "Script" not in existing:
        return "Script"
    n = 2
    while f"Script_{n}" in existing:
        n += 1
    return f"Script_{n}"


# ── Ops ───────────────────────────────────────────────────────────────────────

def _op_create(world, action, results, aliases):
    from importlib import import_module
    object_type = str(action.get("type") or "Part")
    spec = _CREATE_TYPES.get(object_type)
    if spec is None:
        results.append((False, f"create: unknown type {object_type!r} "
                               f"(use {', '.join(sorted(_CREATE_TYPES))})"))
        return
    requested = str(action.get("name") or object_type)
    name = world._unique_name(requested)
    cls = getattr(import_module(spec.split(":")[0]), spec.split(":")[1])
    obj = _make_object(cls, object_type, action, name)
    world.add_object(obj)                      # pushes undo + selects the object
    aliases[requested] = name                  # later set()/add_script() find it
    for key, val in action.items():
        if key in ("op", "type", "name", "x", "y", "width", "height"):
            continue
        _assign(obj, key, val)
    results.append((True, f"created {object_type} '{name}' at ({obj.x:g}, {obj.y:g})"))


def _op_set(world, action, results, aliases):
    name = str(action.get("name") or "")
    prop = str(action.get("prop") or "").strip()
    obj = _find_object(world, name, aliases)
    if obj is None:
        results.append((False, f"set: no object named {name!r} to edit"))
        return
    if not prop:
        results.append((False, f"set: missing prop for {name!r}"))
        return
    value = action.get("value")
    _assign(obj, prop, value)
    results.append((True, f"set {obj.name}.{prop} = {value!r}"))


def _op_add_script(world, action, results, aliases):
    name = str(action.get("name") or "")
    script = str(action.get("script") or "")
    obj = _find_object(world, name, aliases)
    if obj is None:
        results.append((False, f"add_script: no object named {name!r}"))
        return
    if not script.strip():
        results.append((False, f"add_script: empty script for {name!r}"))
        return
    comp = obj.components.add_new("Script")
    comp.name = _unique_script_name(obj)
    comp.script = script.strip("\n")
    results.append((True, f"added Script to '{obj.name}'"))


def apply_actions(world: Any, actions: Optional[List[Dict[str, Any]]] = None,
                  log: Optional[Callable[[str, str], None]] = None,
                  ) -> List[Tuple[bool, str]]:
    """Apply a batch of action dicts (from gemini_ai.extract_actions) to
    `world`, in order. Each result is an ``(ok, message)`` tuple; `log`, when
    given, is called per action as ``log(message, level)`` with level
    "info"/"error". Duplicate-name create calls track their real name so later
    set()/add_script() hit the object that was actually created."""
    results: List[Tuple[bool, str]] = []
    if world is None:
        results.append((False, "no world to apply actions to"))
        return results
    aliases: Dict[str, str] = {}
    world._push_undo()                         # one undo step for the batch
    handler = {
        "create": _op_create,
        "set": _op_set,
        "add_script": _op_add_script,
    }
    for action in (actions or []):
        op = (action or {}).get("op", "")
        fn = handler.get(op)
        if fn is None:
            results.append((False, f"unknown action {op!r}"))
        else:
            try:
                fn(world, action, results, aliases)
            except Exception as e:             # never let one bad op kill the rest
                results.append((False, f"{op}: {e}"))
        if log is not None:
            ok, msg = results[-1]
            log(msg, "info" if ok else "error")
    return results