"""Canonical, machine-readable description of the engine's scripting API.

Single source of truth for what a script may call. ``ui.py`` imports the
tables below to power the Script Editor's autocomplete, parameter hints and
hover docs; ``gemini_ai.py`` renders :func:`api_reference` into the LLM system
prompt so EVERY provider receives the same accurate API -- no hand-written
summary that drifts or invents methods (e.g. input.is_down, apply_force).

Mirrors the real runtime proxies in scripting.py (ObjectProxy / WorldProxy /
InputProxy / PropsProxy) and the hook banner at the top of that file.
"""

API_GLOBALS = [
    "self", "world", "input", "math", "random", "Vector2", "pygame", "print",
    "prop", "spawn", "destroy", "emit", "save", "game", "time", "audio", "network",
    "tween", "tween_cancel", "after", "every", "cancel_timer", "timer_result",
    "StateMachine", "BehaviorTree", "CutsceneTimeline", "Inventory", "ObjectPool", "component",
    "def", "return", "if", "elif", "else", "for", "while", "in", "not", "and", "or",
    "import", "from", "True", "False", "None", "pass", "break", "continue",
    "on_start", "on_update", "on_keydown", "on_key_up", "on_click",
    "on_mouse_down", "on_mouse_up", "on_collision_enter", "on_collision_stay",
    "on_collision_exit", "on_spawned",
    "on_network_client_joined", "on_network_client_left", "on_network_disconnected",
]

API_MEMBERS = {
    "BehaviorTree": ["condition", "action", "sequence", "selector", "update", "reset",
                     "SUCCESS", "FAILURE", "RUNNING", "status"],
    "CutsceneTimeline": ["at", "start", "update", "skip", "stop", "reset",
                         "elapsed", "duration", "is_playing", "finished"],
    "Inventory": ["add", "remove", "count", "has", "get_items", "clear", "to_dict",
                  "from_dict", "capacity", "stack_limit", "used_slots", "free_slots",
                  "is_full"],
    "self": ["x", "y", "width", "height", "color", "rotation", "visible", "z_index",
             "y_sorted", "velocity_x", "velocity_y", "name", "object_type",
             "physics_enabled", "collidable", "props", "children", "get_children",
             "animator", "get_component", "has_tag", "is_touching", "is_touching_type",
             "get_touching", "set_position", "move_by", "move_actor", "prop",
             "state", "distance_to", "face_toward", "move_toward",
             "get_tile", "set_tile", "resize_grid", "stream", "set_solid", "is_solid",
             "streaming", "chunk_size", "stream_radius", "origin_col", "origin_row",
             "tile_collision",
             "follow_target", "follow_speed", "zoom", "shake", "set_zoom"],
    "world": ["find", "find_all", "find_by_tag", "attach_ui", "add_health_bar_for",
              "add_dialogue_box_for", "find_all_by_name", "restart", "quit",
              "gravity", "attach_to_panel", "detach_from_panel", "raycast", "blocked",
              "load_scene", "loading_text", "loading_bg", "input_locked",
              "play_avatar_animation", "stop_avatar_animation",
              "show_dialogue_choices", "get_dialogue_choice", "hide_dialogue_choices",
              "letterbox_enabled", "letterbox_ratio", "set_letterbox", "camera", "objects",
              "language", "set_language", "add_translation", "translate", "localize_ui",
              "find_nearest", "query_circle", "world_to_screen", "screen_to_world",
              "flash", "fade", "fade_in", "tint", "vignette", "clear_screen_fx", "data"],
    "input": ["key", "pressed", "released", "pressed_any", "released_any",
              "held_any", "mouse_button", "mouse_x", "mouse_y",
              "mouse_world_x", "mouse_world_y", "mouse_world_pos",
              "mouse_screen_x", "mouse_screen_y", "scroll_x", "scroll_y",
              "gamepad_connected", "gamepad_button", "gamepad_axis",
              "gamepad_button_pressed", "gamepad_button_released",
              "gamepad_hat", "gamepad_stick",
              "action", "action_pressed", "action_released", "action_axis"],
    "save": ["get", "set", "increment", "has", "delete", "clear", "save", "load",
             "set_slot", "current_slot", "list_slots", "get_version",
             "set_version", "migrate"],
    "game": ["get", "set", "increment", "has", "delete", "clear", "keys"],
    "time": ["elapsed", "frame", "delta", "scale"],
    "audio": ["play", "stop_all", "set_music", "stop_music"],
    "network": ["is_host", "is_client", "is_connected", "local_id", "client_count",
                "client_ids", "host", "connect", "disconnect", "rpc", "spawn",
                "despawn", "sync_prop"],
    "math": ["sqrt", "sin", "cos", "tan", "atan2", "degrees", "radians", "pi", "floor",
             "ceil", "hypot", "pow", "log", "inf", "noise", "fbm", "ridged"],
    "random": ["random", "randint", "uniform", "choice", "shuffle", "seed"],
    "self.animator": ["play", "play_from", "stop", "resume", "set_frame", "set_flip",
                      "current_clip", "frame", "is_playing", "finished", "clip_names", "has_clip"],
}

API_SIGNATURES = {
    "Inventory": "(capacity=20, stack_limit=99, items=None)",
    "BehaviorTree.condition": "(check)",
    "BehaviorTree.action": "(run)",
    "BehaviorTree.sequence": "(*children)",
    "BehaviorTree.selector": "(*children)",
    "BehaviorTree.update": "(dt)",
    "BehaviorTree.reset": "()",
    "CutsceneTimeline.at": "(seconds, callback)",
    "CutsceneTimeline.start": "()",
    "CutsceneTimeline.update": "(dt)",
    "CutsceneTimeline.skip": "()",
    "CutsceneTimeline.stop": "()",
    "CutsceneTimeline.reset": "()",
    "Inventory.add": "(item, quantity=1)",
    "Inventory.remove": "(item, quantity=1)",
    "Inventory.count": "(item)",
    "Inventory.has": "(item, quantity=1)",
    "Inventory.get_items": "()",
    "Inventory.clear": "()",
    "Inventory.to_dict": "()",
    "Inventory.from_dict": "(data)",
    "world.play_avatar_animation": "(name, loop=None)",
    "world.stop_avatar_animation": "()",
    "world.show_dialogue_choices": "(prompt, choices, x=120, y=320, width=780)",
    "world.get_dialogue_choice": "(button_name)",
    "world.hide_dialogue_choices": "()",
    "self.set_position": "(x, y)",
    "self.move_by": "(dx, dy)",
    "self.move_actor": "(dx, dy)",
    "self.get_tile": "(col, row, layer=0)",
    "self.set_tile": "(col, row, tile_id, layer=0)",
    "self.resize_grid": "(columns, rows)",
    "self.stream": "(world_x, world_y)",
    "self.set_solid": "(col, row, solid, layer=0)",
    "self.is_solid": "(col, row, layer=0)",
    "self.has_tag": "(tag)",
    "self.is_touching": "(name)",
    "self.is_touching_type": "(object_type)",
    "self.get_touching": "()",
    "self.get_component": "(comp_type)",
    "self.prop": "(key, default=None, type_hint='auto', label=None)",
    "self.distance_to": "(other_or_x, y=None)",
    "self.face_toward": "(x, y)",
    "self.move_toward": "(x, y, distance)",
    "self.animator.play": "(name, loop=None)",
    "self.animator.play_from": "(name, frame, loop=None)",
    "self.animator.stop": "()",
    "self.animator.set_flip": "(h=False, v=False)",
    "self.shake": "(intensity=8.0, duration=None)",
    "self.set_zoom": "(zoom, instant=False)",
    "world.find": "(name)",
    "world.set_language": "(language)",
    "world.add_translation": "(language, key, text)",
    "world.translate": "(key, default=None, **values)",
    "world.localize_ui": "(object_name, key, default=None)",
    "world.find_all": "(object_type=None)",
    "world.find_by_tag": "(tag)",
    "world.attach_ui": "(ui_name, target_name, anchor='above', offset_x=0.0, offset_y=-8.0)",
    "world.add_health_bar_for": "(target_name, width=60, height=8, offset_y=-10)",
    "world.add_dialogue_box_for": "(target_name, width=220, height=90, offset_y=-14, text='...')",
    "world.find_all_by_name": "(pattern)",
    "world.raycast": "(x, y, dx, dy, max_distance=1000.0, exclude=None)",
    "world.blocked": "(x, y)",
    "world.load_scene": "(project_name, loading_time=0.0)",
    "world.attach_to_panel": "(child_name, panel_name)",
    "world.detach_from_panel": "(child_name)",
    "world.set_letterbox": "(enabled, ratio=None)",
    "world.find_nearest": "(x, y, object_type=None, name=None, exclude=None)",
    "world.query_circle": "(x, y, radius, object_type=None, name=None, tag=None, include_self=False, sort=False)",
    "world.world_to_screen": "(x, y)",
    "world.screen_to_world": "(sx, sy)",
    "world.flash": "(color=(255,255,255), duration=0.18, alpha=200, on_done=None)",
    "world.fade": "(color=(0,0,0), duration=0.5, hold=0.0, on_done=None)",
    "world.fade_in": "(duration=0.5, color=(0,0,0), on_done=None)",
    "world.tint": "(color=(255,0,0), alpha=40)",
    "world.vignette": "(strength=0.0, color=(0,0,0))",
    "input.key": "(name)",
    "input.pressed": "(name)",
    "input.released": "(name)",
    "input.pressed_any": "(*names)",
    "input.released_any": "(*names)",
    "input.held_any": "(*names)",
    "input.mouse_button": "(btn=1)",
    "input.gamepad_button": "(n, index=0)",
    "input.gamepad_axis": "(n, index=0)",
    "input.gamepad_button_pressed": "(n, index=0)",
    "input.gamepad_button_released": "(n, index=0)",
    "input.gamepad_hat": "(index=0)",
    "input.gamepad_stick": "(stick_index=0, dead_zone=0.15, index=0)",
    "input.action": "(name)",
    "input.action_pressed": "(name)",
    "input.action_released": "(name)",
    "input.action_axis": "(negative, positive)",
    "prop": "(name, default=None, type_hint='auto', label=None)",
    "tween": "(target, prop, end_val, duration, easing='ease_out', on_done=None)",
    "tween_cancel": "(target, prop=None)",
    "after": "(seconds, fn)",
    "every": "(seconds, fn, times=0)",
    "cancel_timer": "(handle)",
    "timer_result": "(handle)",
    "spawn": "(template_name, x=None, y=None, **overrides)",
    "destroy": "(target=None)",
    "emit": "(event_name, *args)",
    "math.noise": "(x, y, seed=1337, salt=0)",
    "math.fbm": "(x, y, seed=1337, salt=0, octaves=4, lac=2.0, gain=0.5)",
    "math.ridged": "(x, y, seed=1337, salt=0, octaves=3)",
    "save.get": "(key, default=None)",
    "save.set": "(key, value)",
    "save.increment": "(key, amount=1)",
    "save.has": "(key)",
    "save.delete": "(key)",
    "save.get_version": "()",
    "save.set_version": "(version)",
    "save.migrate": "(target_version, migrations)",
    "game.get": "(key, default=None)",
    "game.set": "(key, value)",
    "game.increment": "(key, amount=1)",
    "audio.play": "(path, volume=1.0, loop=False)",
    "audio.set_music": "(path, loop=True, volume=1.0)",
    "network.host": "(port=7777)",
    "network.connect": "(host_ip, port=7777, timeout=5.0)",
    "network.rpc": "(event_name, *args, target='all')",
    "network.spawn": "(template_name, x=None, y=None, **overrides)",
    "network.despawn": "(obj_name_or_proxy)",
    "network.sync_prop": "(obj_name, key, value)",
}

API_DOCS = {
    "BehaviorTree": "Build reactive AI using BehaviorTree.condition(fn), action(fn), sequence(...), and selector(...). Conditions return bool; actions return BehaviorTree.SUCCESS, FAILURE, or RUNNING. Call tree.update(dt) each frame.",
    "CutsceneTimeline": "Schedule cutscene callbacks with timeline.at(seconds, function), then call start() and update(dt). skip() immediately fires all remaining cues.",
    "Inventory": "A stack-based inventory. add(item, quantity) and remove(item, quantity) return True on success. Save it with save.set('inventory', bag.to_dict()) and restore with Inventory.from_dict(save.get('inventory', {})).",
    "world.play_avatar_animation": "Play a named project avatar animation clip. Pass loop=False for a one-shot gesture, then call world.stop_avatar_animation() to resume automatic Idle/Walk poses.",
    "world.set_language": "Switch the project's active language. UI text previously bound with world.localize_ui updates automatically.",
    "world.add_translation": "Add or replace text for a language and key, e.g. world.add_translation('fr', 'menu.start', 'Jouer').",
    "world.translate": "Get translated text by key, with an optional fallback and {placeholder} formatting.",
    "world.localize_ui": "Bind a UILabel or UIButton by name to a translation key so its text changes when the language changes.",
    "world.show_dialogue_choices": "Show a choice panel. Choices are labels or (id, label) pairs. Handle the selected button in on_dialogue_choice(button_name) and resolve its ID with world.get_dialogue_choice(button_name).",
    "self.x": "World-space X position (float).",
    "self.y": "World-space Y position (float).",
    "self.width": "Object width in pixels.",
    "self.height": "Object height in pixels.",
    "self.color": "RGB tuple, e.g. (255, 0, 0).",
    "self.rotation": "Rotation in degrees.",
    "self.visible": "Show/hide this object.",
    "self.velocity_x": "Horizontal velocity (px/sec) — used by physics.",
    "self.velocity_y": "Vertical velocity (px/sec) — used by physics.",
    "self.name": "This object's name (string).",
    "self.props": "Custom prop() values — self.props['key'].",
    "self.state": "Per-object private dict for scratch data (self.state['hp'] = 10) — the per-entity alternative to module globals.",
    "self.distance_to": "Distance from this object's center to another object/proxy or a point: self.distance_to(enemy) or self.distance_to(x, y).",
    "self.face_toward": "Point this object's rotation at a world point.",
    "self.move_toward": "Move this object toward a point by up to `distance` pixels.",
    "self.set_position": "Set x and y in one call.",
    "self.move_by": "Move by a delta (dx, dy).",
    "self.move_actor": "Move by (dx, dy) with slide against solid tiles — use for top-down player/enemy movement; returns (x, y).",
    "self.y_sorted": "True = draw order follows foot position within its z_index band (top-down depth).",
    "self.get_tile": "Tilemap only — tile id at WORLD tile coords (col, row); -1 outside the window.",
    "self.set_tile": "Tilemap only — set the tile id at WORLD tile coords (col, row).",
    "self.stream": "Streaming tilemap only — recenter the window on the chunk under (world_x, world_y). Returns True if it moved.",
    "self.set_solid": "Tilemap only — mark/unmark a cell (world tile coords) solid for tile collision.",
    "self.is_solid": "Tilemap only — True if the cell (world tile coords) is solid.",
    "self.streaming": "Tilemap only — sliding-window infinite mode; tune with chunk_size/stream_radius.",
    "self.tile_collision": "Tilemap only — solid cells block move_actor/physics and stop raycasts.",
    "world.blocked": "True if the world pixel point (x, y) is inside a solid tile.",
    "self.has_tag": "True if this object has the given Tag component tag.",
    "self.is_touching": "True if touching the object with this name.",
    "self.is_touching_type": "True if touching any object of this type.",
    "self.get_component": "Access a built-in component, e.g. self.get_component('Particles').",
    "self.get_children": "Group/UIPanel member objects, as a list of proxies.",
    "self.animator": "Sprite animation control — .play(name), .stop(), .frame, .is_playing.",
    "world.find": "Find an object by exact name.",
    "world.find_all": "All objects, optionally filtered by object_type.",
    "world.find_by_tag": "All objects with the given Tag component tag.",
    "world.camera": "The active Camera object, or None.",
    "world.raycast": "Cast a ray; returns (hit_object, x, y, distance).",
    "world.restart": "Restart the current scene from scratch.",
    "world.quit": "Exit Play mode / quit a standalone build.",
    "world.gravity": "Per-scene gravity — set to 0 for zero-g.",
    "world.load_scene": "Switch to a different saved project/level.",
    "world.find_nearest": "Nearest object (by center) to (x, y), or None — filter by object_type/name; pass exclude=self.",
    "world.query_circle": "All objects whose center is within `radius` of (x, y) — filter by object_type/name/tag; sort=True for nearest-first.",
    "world.world_to_screen": "Convert a world point to canvas pixels with the live camera/zoom — place UI/floating text at a world position.",
    "world.screen_to_world": "Inverse of world_to_screen — canvas pixels to a world point.",
    "world.flash": "Full-screen colour wash that fades out — hits, explosions, level-ups: world.flash((255,255,255), 0.15).",
    "world.fade": "Fade the screen TO a colour over `duration`, hold, then run on_done — Game Over curtains / scene transitions.",
    "world.fade_in": "Fade the screen back from a solid colour to transparent.",
    "world.tint": "Persistent full-screen colour wash (alpha 0 clears) — e.g. red while the player is hurt.",
    "world.vignette": "Darken the screen edges (0.0 clears, up to 1.0).",
    "world.clear_screen_fx": "Remove every active flash/fade/tint/vignette.",
    "world.data": "Read-only host data table (dict) set by the project's build script via world.host_data — no string injection needed.",
    "input.key": "Is this key currently held? e.g. input.key('left').",
    "input.pressed": "True only the frame a key went down — edge trigger.",
    "input.released": "True only the frame a key came back up — edge trigger.",
    "input.pressed_any": "True the frame ANY of the listed keys went down (e.g. pressed_any('enter','space')). Key names are normalized, so 'return'/'enter' both work.",
    "input.released_any": "True the frame ANY of the listed keys came back up.",
    "input.held_any": "True while ANY of the listed keys is held.",
    "input.gamepad_stick": "Analog stick (x, y) in [-1,1] with a dead zone.",
    "input.gamepad_hat": "D-pad as (x, y) of -1/0/1, e.g. (0,-1) is down.",
    "input.mouse_x": "Mouse X in canvas space (matches self.x).",
    "input.mouse_y": "Mouse Y in canvas space (matches self.y).",
    "input.mouse_world_x": "Mouse X in world space (camera-aware).",
    "input.mouse_world_y": "Mouse Y in world space (camera-aware).",
    "input.action": "True while a rebindable action is held (F10 to edit).",
    "input.action_pressed": "True only the frame an action starts being held.",
    "input.action_released": "True only the frame an action stops being held.",
    "prop": "Declare a custom property, editable in the Properties panel.",
    "tween": "Animate a numeric property over time.",
    "spawn": "Clone a scene object at runtime.",
    "destroy": "Remove an object from the world now.",
    "emit": "Broadcast an event to every script with a matching on_<name>.",
    "math.noise": "Deterministic value noise in [0,1] — same inputs always give the same output (terrain gen).",
    "math.fbm": "Layered value noise (fractal Brownian motion) in [0,1].",
    "math.ridged": "Ridged multifractal noise in [0,1] — sharp creases, good for mountains.",
    "save": "Persistent key/value storage across play sessions/builds.",
    "save.get_version": "Read the active save slot's data format version.",
    "save.set_version": "Mark the active save slot as using a newer data format.",
    "save.migrate": "Run one migration function per save version and persist upgraded data.",
    "game": "Shared in-memory state every script can read/write this session.",
    "time.elapsed": "Seconds since Play was pressed (scaled by time.scale).",
    "time.scale": "Global time multiplier — 0 pauses, 0.5 is slow-mo.",
    "audio.play": "Play a one-shot sound effect.",
    "audio.set_music": "Start/switch the background music track.",
    "network": "Host/client multiplayer — network.host(port) or network.connect(ip).",
    "network.host": "Start listening for clients; this machine becomes the host.",
    "network.connect": "Connect to a host at host_ip:port.",
    "network.is_host": "True if this machine is the authoritative host.",
    "network.is_client": "True if this machine is connected as a client.",
    "network.local_id": "This machine's client id (0 = the host).",
    "network.rpc": "Call on_<event_name>(*args) on every (or just the host's) connected machine.",
    "network.spawn": "Host only — spawn an object and replicate it to every client.",
    "network.despawn": "Host only — remove an object and tell every client to remove it too.",
}

# ─── Lifecycle / event hooks ──────────────────────────────────────────────
# The exact signatures scripting.py invokes on a script (see the hook banner
# at the top of that file).
CALLBACKS = [
    ("def on_start():", "once when Play starts this script"),
    ("def on_update(dt):", "every frame while playing; dt = seconds"),
    ("def on_keydown(key):", 'key just pressed; normalized, e.g. "space", "enter", "left", "w"'),
    ("def on_key_up(key):", "key just released"),
    ("def on_click(button):", "this object was clicked (down and up on it)"),
    ("def on_mouse_down(button):", "mouse pressed while over this object"),
    ("def on_mouse_up(button):", "mouse released while over this object"),
    ("def on_global_click(button, x, y):", "fires on EVERY script for a click anywhere"),
    ("def on_global_click_up(button, x, y):", "same, on mouse release"),
    ("def on_collision_enter(other, side):", "first frame two objects touch"),
    ("def on_collision_stay(other, side):", "every frame while touching"),
    ("def on_collision_exit(other, side):", "first frame after they stop touching"),
    ("def on_trigger_enter(other, side):", "like on_collision_enter, for trigger colliders"),
    ("def on_trigger_stay(other, side):", "every frame inside a trigger zone"),
    ("def on_trigger_exit(other, side):", "first frame after leaving a trigger"),
    ("def on_spawned():", "this object was created by spawn()/create_*()"),
    ('def on_<event>(*args):', 'any emit("<event>", ...) broadcast'),
]

# Signatures/docs that live only in the runtime banner (not in the editor's
# autocomplete tables) — kept here so api_reference() is complete.
API_SIGNATURES.update({
    "self.set_center": "(cx, cy)",
    "wait": "(seconds)",
    "start_sequence": "(generator)",
    "cancel_sequence": "(handle)",
    "create_part": "(x, y, width=50, height=25, name='Part', color=None, **overrides)",
    "create_sprite": "(x, y, width=32, height=32, name='Sprite', image_path=None, **overrides)",
    "create_label": "(x, y, width=120, height=28, text='Label', **overrides)",
    "vec": "(x, y)",
})

API_DOCS.update({
    "self.set_center": "Place this object so its CENTER lands at (cx, cy).",
    "wait": "Inside a generator passed to start_sequence(): pause it for seconds.",
    "start_sequence": "Run a generator step-by-step; use with wait()/yield for timed sequences.",
    "cancel_sequence": "Stop a running start_sequence() early.",
    "create_part": "Create a brand-new Part from code (no template needed).",
    "create_sprite": "Create a brand-new Sprite from code.",
    "create_label": "Create a brand-new text/UI label from code.",
    "vec": "Shorthand for Vector2(x, y).",
})

# set_center is real (see ObjectProxy) but missing from the editor's member
# list, so add it next to set_position for autocomplete + the AI reference.
_self_members = API_MEMBERS["self"]
if "set_center" not in _self_members:
    _self_members.insert(_self_members.index("set_position") + 1, "set_center")

# The ONLY attributes a script may ASSIGN through self.<name> — mirrors
# ObjectProxy.__setattr__ in scripting.py. Assigning anything else raises
# AttributeError ("Script cannot write attribute '...'"). Custom state must
# live in module-level variables, prop(...) values, or game.set/get.
SELF_WRITABLE = [
    "x", "y", "width", "height", "color", "rotation", "visible", "z_index",
    "y_sorted", "velocity_x", "velocity_y", "center_x", "center_y",
    "physics_enabled", "collidable",
    "follow_target", "follow_speed", "follow_offset_x", "follow_offset_y",
    "deadzone_w", "deadzone_h", "zoom", "zoom_speed",
    "bounds_enabled", "bounds_x", "bounds_y", "bounds_w", "bounds_h",
    "shake_intensity", "shake_decay",
    "text", "font_size", "align", "bg_color", "text_color",
    "border_radius", "border_width", "alpha", "anchor_x", "anchor_y",
    "parent_panel", "hover_color", "press_color", "on_click_fn",
    "value", "max_value", "min_value", "step", "show_text", "direction",
    "on_change_fn", "image_path", "scale_mode", "tint",
    "title", "title_color", "draggable", "closeable",
    "padding", "gap", "layout", "clip_children", "show_shadow",
    "input_type", "placeholder", "max_length", "focus_color", "on_submit_fn",
    "tileset_path", "streaming", "chunk_size", "stream_radius", "tile_collision",
    "follow_anchor", "hide_when_target_hidden",
    "bg_image_path", "bg_image_slice",
    "state",
]


def api_reference(include_docs=True):
    """Render a compact, accurate API reference for an LLM system prompt.

    Single source of truth: the same tables that power the Script Editor's
    autocomplete. Every LLM provider therefore sees identical, correct API —
    including the methods that used to be taught wrong (input.key /
    input.pressed, not input.is_down / input.was_pressed)."""
    out = []
    out.append("ENGINE RUNTIME API — globals available in every script "
               "(use ONLY these; NO imports):")
    out.append("  " + ", ".join(API_GLOBALS))
    out.append("")
    for base in ("self", "world", "input", "save", "game", "time", "audio",
                 "network", "math", "random"):
        members = API_MEMBERS.get(base)
        if not members:
            continue
        out.append(base + ":")
        for m in members:
            dotted = base + "." + m
            sig = API_SIGNATURES.get(dotted, "")
            doc = API_DOCS.get(dotted, "") if include_docs else ""
            line = "  " + dotted + sig
            if doc:
                line += "  — " + doc
            out.append(line)
        out.append("")
    out.append("Vector2(x, y) / vec(x, y): 2D vector — + - * /, .length(), "
               ".normalized(), .dot(), .distance_to(), .lerp(), .rotated(), "
               "Vector2.zero")
    out.append("")
    out.append("TOP-LEVEL FUNCTIONS:")
    for name in ("prop", "tween", "tween_cancel", "after", "every", "wait",
                 "start_sequence", "cancel_sequence", "cancel_timer",
                 "timer_result", "spawn", "destroy", "create_part",
                 "create_sprite", "create_label", "emit", "vec"):
        sig = API_SIGNATURES.get(name, "")
        doc = API_DOCS.get(name, "") if include_docs else ""
        line = "  " + name + sig
        if doc:
            line += "  — " + doc
        out.append(line)
    out.append("")
    out.append("CALLBACKS the engine calls (define any subset):")
    for sig, note in CALLBACKS:
        out.append("  " + sig + "  — " + note)
    out.append("")
    out.append("RULES / GOTCHAS:")
    out.append("  - You may ONLY assign to these self.<name> attributes: "
               + ", ".join(SELF_WRITABLE))
    out.append("    Assigning anything else (e.g. self.score, self.gravity) raises "
               "AttributeError.")
    out.append("    Keep custom state in self.state (a per-object dict), in a prop(...) value, "
               "or in")
    out.append("    game.set(key, value) / game.get(key, default). Inside a callback, "
               "declare and")
    out.append("    update a module-level variable with `global NAME`.")
    out.append("  - world.find(name) returns None when nothing matches — guard it: "
               "o = world.find('X');")
    out.append("    if o: o.text = ...")
    out.append("  - world.find_all_by_name(prefix) matches names that START WITH the "
               "prefix (no '*'")
    out.append("    wildcards): use find_all_by_name('Pipe'), NOT 'Pipe*'.")
    out.append("  - Move in pixels/second and multiply by dt (self.x += speed * dt) "
               "for frame-rate")
    out.append("    independence; physics-driven objects (Body component) move via "
               "velocity_x/velocity_y.")
    out.append("  - input.key('space') is true every frame the key is held; use "
               "input.pressed('space')")
    out.append("    for a one-shot press such as a jump/flap.")
    return "\n".join(out)
