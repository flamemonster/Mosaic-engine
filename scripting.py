"""
scripting.py — Script execution runtime for game objects

Each object can have a Python script attached. Scripts run in a sandboxed
exec() environment with a safe API exposed via a 'self' proxy object.

Script lifecycle hooks:
  def on_start():                     called once when Play is pressed
  def on_update(dt):                  called every frame while playing
  def on_keydown(key):                a key was just pressed (e.g. "left")
  def on_key_up(key):                 a key was just released
  def on_click(button):               this WORLD object was clicked (mouse
                                       down and up both happened on it)
  def on_mouse_down(button):          mouse pressed while over this object
  def on_mouse_up(button):            mouse released while over this object
  def on_global_click(button, x, y):  fires on EVERY script when the mouse is
                                       pressed ANYWHERE (canvas-space x, y) —
                                       whether or not it landed on a UI
                                       element, a world object, or empty
                                       space. Use for "click anywhere"
                                       behavior (dismiss a menu, close a
                                       dropdown, a "tap to start" screen).
  def on_global_click_up(button, x, y): same, on mouse release
  def on_collision_enter(other, side): first frame two objects touch
  def on_collision_stay(other, side):  every frame they remain touching
  def on_collision_exit(other, side):  first frame after they stop touching
  def on_trigger_enter(other, side):   like on_collision_enter, but only
                                        fires when either object has a
                                        Collider with "Is Trigger" on
                                        (pressure plates, zones). A script
                                        may use either name — trigger
                                        pairs use on_trigger_* if defined,
                                        otherwise they still fire the
                                        classic on_collision_* so old
                                        games keep working.
  def on_trigger_stay(other, side):    every frame inside a trigger zone
  def on_trigger_exit(other, side):    first frame after leaving a trigger
  def on_spawned(copy):               fired on a Spawner object when it
                                       creates a new copy
  def on_<event_name>(*args):         fired by emit("event_name", *args)
                                       from ANY script — use this to
                                       decouple objects (game-over, score
                                       updates, wave triggers, etc.)

Script API (available inside scripts as globals):
  self          — proxy to the object (read/write x, y, width, height,
                  color, rotation, visible, velocity_x, velocity_y, ...)
  world         — find/list other objects, world.camera, world.raycast(...)
                  world.translate(key, default=None), world.set_language(code),
                  world.add_translation(code, key, text), world.localize_ui(name, key)
  input         — keyboard/mouse state helpers
  print(...)    — logs to engine console
  math          — Python math module
  random        — Python random module
  pygame        — pygame module (for constants like pygame.K_LEFT)
  Vector2(x, y) — lightweight 2D vector: + - * / , .length(), .normalized(),
                  .dot(), .distance_to(), .lerp(), .rotated(), Vector2.zero
  vec(x, y)     — shorthand for Vector2(x, y)
  prop(name, default, type, label)  — declare a property editable in the UI
  tween(target, prop, end, dur, easing, on_done)  — animate a numeric prop
  tween_cancel(target, prop=None)
  after(seconds, fn)                — call fn() once, later
  every(seconds, fn, times=0)       — call fn() repeatedly (0 = forever)
  wait(seconds)                     — inside a generator passed to
                  start_sequence(generator): pause that sequence's flow for
                  `seconds`, so multi-step timed logic reads top-to-bottom:
                      def boss_pattern():
                          yield wait(1.0)          # telegraph
                          self.color = (255, 0, 0)
yield wait(0.25)         # wind-up
                      fire_bullet()
                  called with start_sequence(boss_pattern())
  cancel_sequence(handler)           — stop a start_sequence() early
  cancel_timer(handle)              — cancel an after()/every() timer
  timer_result(handle)              — whatever fn() most recently returned
                  (None until it's fired at least once)
  spawn(template_name, x, y, **overrides) — clone a scene object at runtime,
                  fully running its scripts. Returns an ObjectProxy.
  destroy(target=None)              — remove an object from the world now
                  (target defaults to self)
  create_part(x, y, w, h, **kw)     — build a brand-new Part from code, no
  create_sprite(x, y, w, h, **kw)   — template needed (unlike spawn() which
  create_label(x, y, w, h, **kw)    — copies an existing scene object). All
                  three return an ObjectProxy and fire scripts' on_start().
  emit(event_name, *args)           — broadcast a message; any script with
                  a matching on_<event_name>(*args) will receive it
  save          — persistent key/value storage across play sessions/builds:
                  save.get(key, default), save.set(key, value),
                  save.increment(key, amount=1), save.has(key),
                  save.delete(key), save.clear(),
                  save.get_version(), save.set_version(version),
                  save.migrate(target_version, migrations)
  game          — shared in-memory state EVERY script can read/write (not
                  just the object that declared it, unlike prop()); resets
                  each time you press Play. Same API shape as save:
                  game.get(key, default), game.set(key, value),
                  game.increment(key, amount=1), game.has(key),
                  game.delete(key), game.clear()
  time          — time.elapsed, time.frame, time.delta, time.scale (set to
                  0 to pause the game, 0.5 for slow-mo — affects on_update,
                  physics, tweens, and timers engine-wide)
  audio         — global one-shot sound/music helper, no component needed:
                  audio.play(path, volume=1.0, loop=False, fade_in=0.0),
                  audio.crossfade_music(path, duration=1.0), audio.fade_music()
  StateMachine  — tiny state machine helper class, see statemachine.py
  ObjectPool    — reusable-object pool class, see pool.py
  world.restart()                   — restart the current scene from scratch
  world.quit()                      — exit Play mode / quit the standalone build
  world.gravity / world.gravity_x   — per-scene acceleration (px/s²)
  world.find_all_by_name(prefix)    — every object whose name starts with prefix
  world.find_nearest(x, y, **kw)    — closest object to a point (by center)
  world.scene_data                  — data passed into this scene by the
                  previous scene's world.load_scene(name, data=...)
  input.gamepad_connected / gamepad_button(n) / gamepad_axis(n)
  input.mouse_x / mouse_y             — mouse position in CANVAS space
                  (same coordinate space as self.x/self.y and UI
                  positions — screen-fixed, doesn't move with the camera)
  input.mouse_world_x / mouse_world_y — mouse position in WORLD space
                  (accounts for camera pan/zoom — matches self.x/self.y
                  of whatever world object is actually under the cursor)
  input.action(name) / action_pressed(name) / action_released(name)
                  — named, rebindable input actions (see input_actions.py
                  and the Input Actions editor, F10) instead of checking
                  raw keys — one action can respond to a keyboard key, a
                  mouse button, AND a gamepad button/axis at once
  input.action_axis(neg_name, pos_name) — -1.0/0.0/1.0 from a pair of
                  actions, e.g. input.action_axis("move_left","move_right")
  self.set_position(x, y) / self.move_by(dx, dy) / self.has_tag(tag)
  self.is_touching(name) / is_touching_type(type) / get_touching()
  self.get_component(comp_type)     — access a built-in component, e.g.
                  self.get_component("Particles").burst(20)
  self.children                     — a Group's (or UIPanel's) member
                  object NAMES (read-only list of strings)
  self.get_children()               — the same members resolved to actual
                  objects you can read/write, e.g.:
                      for member in self.get_children():
                          member.color = (255, 0, 0)

Example script:
    SPEED = 200

    def on_start():
        self.color = (255, 100, 50)
        hp = prop("hp", 100, "int", "Health")

    def on_update(dt):
        if input.key("left"):
            self.x -= SPEED * dt
        if input.key("right"):
            self.x += SPEED * dt
        if input.key("space") and self.velocity_y == 0:
            self.velocity_y = -400

    def on_collision_enter(other, side):
        if other.name == "Coin":
            destroy(other)
            emit("score_changed", 10)
"""

import math as _math
import traceback
import pygame
import ast
from types import SimpleNamespace as _SimpleNamespace

# Scripts get `math` as a namespace copy of the stdlib module plus the
# procedural generators (procedural.py). Scripts cannot `import`, so this
# is the only way noise/fbm/ridged reach game code — terrain generation,
# biome classification, anything chunked and deterministic.
_MATH_NS = _SimpleNamespace(**{
    k: getattr(_math, k) for k in dir(_math) if not k.startswith("_")
})
import procedural as _procedural
_MATH_NS.noise  = _procedural.value_noise
_MATH_NS.fbm    = _procedural.fbm
_MATH_NS.ridged = _procedural.ridged


def _caller_jump_target(instance):
    """Best-effort ``(obj_name, comp_name, line_no)`` for the line of
    `instance`'s own script that is currently executing.

    Engine helpers (spawn(), ...) call this so an error they raise — e.g.
    spawning a template that doesn't exist — is attributed to the exact script
    and line that triggered it. The Console can then jump straight there and
    the AI Assistant can resolve the failing source instead of guessing."""
    code_name = getattr(instance, "_code_name", None)
    if not code_name:
        return None
    line = None
    for frame in traceback.extract_stack():
        if frame.filename == code_name:
            line = frame.lineno    # last match = the script frame doing the call
    if line is None:
        return None
    obj = getattr(instance, "_obj", None)
    if obj is not None:
        comp = getattr(instance, "_component", None)
        return (getattr(obj, "name", None),
                getattr(comp, "name", None) if comp else None, line)
    script = getattr(instance, "_script", None)
    if script is not None:
        return ("__world__", getattr(script, "name", None), line)
    return None


def extract_prop_declarations(script_text):
    """
    Statically find prop(...) / self.prop(...) declarations in a script's
    source WITHOUT running the script — this is what lets the Properties
    panel show and let you edit custom properties before you've ever
    pressed Play (like Unity's Inspector), instead of only after the
    script has actually executed once.

    Only calls whose name/default/type/label arguments are literal
    constants (strings, numbers, bools, tuples/lists) can be picked up
    this way. A prop() call with a computed default (e.g. `prop("hp",
    some_variable)`) is invisible to this static scan — it still works
    fine once you press Play, it just won't appear for editing beforehand.

    Returns an ordered dict: {key: {"value", "type", "label", "default"}}
    """
    result = {}
    try:
        tree = ast.parse(script_text)
    except (SyntaxError, ValueError):
        return result

    _MISSING = object()

    def _lit(node):
        try:
            return ast.literal_eval(node)
        except Exception:
            return _MISSING

    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        fn = node.func
        is_prop_call = (
            (isinstance(fn, ast.Name) and fn.id == "prop") or
            (isinstance(fn, ast.Attribute) and fn.attr == "prop")
        )
        if not is_prop_call:
            continue

        args = node.args
        if not args:
            continue
        key = _lit(args[0])
        if not isinstance(key, str):
            continue

        default   = _lit(args[1]) if len(args) > 1 else None
        type_hint = _lit(args[2]) if len(args) > 2 else None
        label     = _lit(args[3]) if len(args) > 3 else None

        for kw in node.keywords:
            if kw.arg == "default":
                default = _lit(kw.value)
            elif kw.arg == "type_hint":
                type_hint = _lit(kw.value)
            elif kw.arg == "label":
                label = _lit(kw.value)

        if default is _MISSING:
            continue   # computed default — can't show it without running the script
        if type_hint is _MISSING:
            type_hint = None
        if label is _MISSING:
            label = None

        if isinstance(default, list):
            default = tuple(default)

        if not type_hint or type_hint == "auto":
            if isinstance(default, bool):    type_hint = "bool"
            elif isinstance(default, int):   type_hint = "int"
            elif isinstance(default, float): type_hint = "float"
            elif isinstance(default, tuple): type_hint = "color"
            else:                            type_hint = "str"

        result[key] = {"value": default, "type": type_hint,
                        "label": label or key, "default": default}
    return result


# ─── Input Helper ─────────────────────────────────────────────────────────────

# Canonical key names. SDL/pygame reports Enter as "return" (and numpad Enter
# as "enter"/"kp_enter"), Space as "space", arrows as "arrow_left", etc. Games
# used to ship their own alias tuples for this; now both on_keydown(key) and
# input.* normalize through here, so "enter", "return" and "kp_enter" all read
# as "enter" and a plain `if key == "enter"` works everywhere.
KEY_ALIASES = {
    "return": "enter", "kp_enter": "enter", "numpad_enter": "enter",
    "kp_return": "enter",
    "spacebar": "space",
    "esc": "escape",
    "arrow_left": "left", "arrow_right": "right",
    "arrow_up": "up", "arrow_down": "down",
    "lshift": "shift", "rshift": "shift", "left shift": "shift",
    "lctrl": "ctrl", "rctrl": "ctrl", "left ctrl": "ctrl",
    "lalt": "alt", "ralt": "alt",
}


def normalize_key(name):
    """Return the canonical name for a key name from any common source."""
    if not name:
        return name
    n = str(name).strip().lower()
    return KEY_ALIASES.get(n, n)


class InputProxy:
    """Exposes keyboard/mouse/gamepad state to scripts."""

    def __init__(self):
        self._keys = {}
        self._prev_keys = ()          # snapshot of last frame for edges
        self._mouse_buttons = (False, False, False)
        self._mouse_pos = (0, 0)        # raw OS window pixels (rarely what you want — see mouse_x/y)
        self._canvas_pos = (0.0, 0.0)   # mouse position in the fixed GAME_WIDTH x GAME_HEIGHT canvas
        self._world_pos = (0.0, 0.0)    # mouse position in world space (camera pan/zoom accounted for)
        self._scroll_y = 0
        self._scroll_x = 0
        self._joysticks = {}   # index -> pygame.joystick.Joystick
        self._joy_buttons = {}   # index -> tuple(button states) this frame
        self._prev_joy_buttons = {}   # index -> tuple(button states) last frame
        # Input Action Manager (see input_actions.py) — set once per Play
        # session via set_action_map(). None means no actions are defined
        # (input.action(...) just quietly returns False rather than erroring,
        # so a project that hasn't set any up yet doesn't break).
        self._action_map = None
        self._action_states = {}
        self._prev_action_states = {}
        self._action_pressed_names = set()
        self._action_released_names = set()

    def _resolve_key(self, name):
        """Map a friendly name to a pygame key constant, or None."""
        name = normalize_key(name)
        keymap = {
            "left":   pygame.K_LEFT,
            "right":  pygame.K_RIGHT,
            "up":     pygame.K_UP,
            "down":   pygame.K_DOWN,
            "space":  pygame.K_SPACE,
            "shift":  pygame.K_LSHIFT,
            "ctrl":   pygame.K_LCTRL,
            "enter":  pygame.K_RETURN,
            "escape": pygame.K_ESCAPE,
            "w": pygame.K_w, "a": pygame.K_a,
            "s": pygame.K_s, "d": pygame.K_d,
            "q": pygame.K_q, "e": pygame.K_e,
            "r": pygame.K_r, "f": pygame.K_f,
            "0": pygame.K_0, "1": pygame.K_1, "2": pygame.K_2,
        }
        k = keymap.get(name.lower())
        if k is not None:
            return k
        # Try by pygame attribute
        attr = f"K_{name.upper()}"
        return getattr(pygame, attr, None)

    def update(self):
        # Save last frame's key snapshot BEFORE overwriting it so
        # pressed()/released() can diff. pygame.key.get_pressed() returns
        # a static snapshot of the moment it was called, so carrying the
        # previous object forward is a faithful edge signal.
        self._prev_keys = self._keys
        self._keys = pygame.key.get_pressed()
        self._mouse_buttons = pygame.mouse.get_pressed()
        self._mouse_pos = pygame.mouse.get_pos()
        self._poll_gamepad_edges()
        self._recompute_actions()

    def set_action_map(self, action_map):
        """Attach an InputActionMap (see input_actions.py) so
        input.action(name) etc. become usable. Injected once by the
        engine/launcher at startup — scripts never construct this
        themselves."""
        self._action_map = action_map
        self._prev_action_states = {}

    def set_mouse_transform(self, canvas_pos, world_pos):
        """Called once per frame by the engine/launcher (which own the
        letterbox scaling and the camera) with the mouse translated into
        canvas space and world space. Either can be None if the mouse is
        currently outside the playable canvas (over a letterbox bar, or
        an editor panel in the Studio) — in that case the previous valid
        position is kept rather than snapping to (0, 0), so scripts don't
        see a jump the instant the cursor leaves the game view."""
        if canvas_pos is not None:
            self._canvas_pos = canvas_pos
        if world_pos is not None:
            self._world_pos = world_pos

    def feed_scroll(self, dx, dy):
        """Called by the engine when a mouse-wheel event comes in this
        frame. Accumulates so multiple wheel ticks in one frame all count."""
        self._scroll_x += dx
        self._scroll_y += dy

    def _end_frame(self):
        """Called once after scripts have run this frame, so scroll deltas
        don't leak into the next frame."""
        self._scroll_x = 0
        self._scroll_y = 0

    @property
    def scroll_y(self):
        """How much the mouse wheel moved this frame. Positive = scrolled
        up/away from you, negative = scrolled down/toward you (matches
        pygame's convention). Zero on every frame with no scrolling.

        Usage — zoom the camera with the scroll wheel:
            def on_update(dt):
                if input.scroll_y != 0:
                    world.camera.zoom = max(0.2, min(5.0,
                        world.camera.zoom + input.scroll_y * 0.1))
        """
        return self._scroll_y

    @property
    def scroll_x(self):
        """Horizontal scroll this frame (e.g. a trackpad or tilt-wheel). 0 if none."""
        return self._scroll_x

    def key(self, name):
        """Check if a key is held. name can be 'left','right','up','down','space',
        'a'-'z', 'shift', 'ctrl', 'w','a','s','d', or pygame key name."""
        k = self._resolve_key(name)
        if k is not None:
            return bool(self._keys[k])
        return False

    def pressed(self, name):
        """True only on the FIRST frame a key went down (edge trigger).
        Handy instead of tracking your own was-down-either-side state:

            def on_update(dt):
                if input.pressed("space"):
                    self.burst()
                if input.released("space"):
                    self.landing = True
        """
        k = self._resolve_key(name)
        if k is None or not self._prev_keys:
            return False
        return bool(self._keys[k]) and not bool(self._prev_keys[k])

    def released(self, name):
        """True only on the FIRST frame a key came back up (edge trigger).
        Opposite of input.pressed(name)."""
        k = self._resolve_key(name)
        if k is None or not self._prev_keys:
            return False
        return not bool(self._keys[k]) and bool(self._prev_keys[k])

    def pressed_any(self, *names):
        """True the frame ANY of the given keys went down. Handy for menus that
        accept Enter or Space, or several confirm keys:

            if input.pressed_any("enter", "space", "z"):
                confirm()
        """
        if not self._prev_keys:
            return False
        for name in names:
            k = self._resolve_key(name)
            if k is not None and self._keys[k] and not self._prev_keys[k]:
                return True
        return False

    def released_any(self, *names):
        """True the frame ANY of the given keys came back up."""
        if not self._prev_keys:
            return False
        for name in names:
            k = self._resolve_key(name)
            if k is not None and not self._keys[k] and self._prev_keys[k]:
                return True
        return False

    def held_any(self, *names):
        """True while ANY of the given keys is held."""
        for name in names:
            if self.key(name):
                return True
        return False

    def mouse_button(self, btn=1):
        """Check if mouse button is held (1=left, 2=middle, 3=right)."""
        idx = max(0, min(2, btn - 1))
        return self._mouse_buttons[idx]

    @property
    def mouse_x(self):
        """Mouse X in CANVAS space (0 .. game width) — the SAME
        coordinate space as self.x, UI element positions, and everything
        else scripts already work in. This is what you want for hit-
        testing against on-screen/UI positions.

        Usage:
            def on_update(dt):
                dx = input.mouse_x - self.x
        """
        return self._canvas_pos[0]

    @property
    def mouse_y(self):
        """Mouse Y in CANVAS space — see mouse_x."""
        return self._canvas_pos[1]

    @property
    def mouse_world_x(self):
        """Mouse X in WORLD space — accounts for camera pan/zoom, so
        this lines up with self.x on whatever world object is actually
        under the cursor, unlike mouse_x/mouse_y (which are screen-fixed
        canvas coordinates and don't move with the camera).

        Usage — aim at the mouse:
            def on_update(dt):
                dx = input.mouse_world_x - self.x
                dy = input.mouse_world_y - self.y
                self.rotation = math.degrees(math.atan2(dy, dx))
        """
        return self._world_pos[0]

    @property
    def mouse_world_y(self):
        """Mouse Y in WORLD space — see mouse_world_x."""
        return self._world_pos[1]

    def mouse_world_pos(self):
        """Convenience: (x, y) tuple in world space, e.g.
        Vector2(*input.mouse_world_pos())."""
        return self._world_pos

    @property
    def mouse_screen_x(self):
        """Mouse X in raw OS WINDOW pixels — rarely what you want inside
        a script (it doesn't account for the game canvas being scaled/
        letterboxed to fit the window). Prefer mouse_x or mouse_world_x."""
        return self._mouse_pos[0]

    @property
    def mouse_screen_y(self):
        """Mouse Y in raw OS WINDOW pixels — see mouse_screen_x."""
        return self._mouse_pos[1]

    # ── Gamepad / controller ────────────────────────────────────────────────

    def _ensure_joysticks(self):
        try:
            if not pygame.joystick.get_init():
                pygame.joystick.init()
            count = pygame.joystick.get_count()
            for i in range(count):
                if i not in self._joysticks:
                    j = pygame.joystick.Joystick(i)
                    j.init()
                    self._joysticks[i] = j
        except Exception:
            pass

    @property
    def gamepad_connected(self):
        """True if at least one controller is connected."""
        self._ensure_joysticks()
        return len(self._joysticks) > 0

    def gamepad_button(self, n, index=0):
        """Is button `n` held on controller `index` (0 = first controller)?"""
        self._ensure_joysticks()
        j = self._joysticks.get(index)
        if not j:
            return False
        try:
            return bool(j.get_button(n))
        except Exception:
            return False

    def gamepad_axis(self, n, index=0):
        """Value of analog axis `n` (-1.0 to 1.0), e.g. 0/1 = left stick x/y."""
        self._ensure_joysticks()
        j = self._joysticks.get(index)
        if not j:
            return 0.0
        try:
            return float(j.get_axis(n))
        except Exception:
            return 0.0

    def gamepad_button_pressed(self, n, index=0):
        """True only on the FIRST frame gamepad button `n` went down.
        Use alongside gamepad_button() for single-steps (jump buffers,
        pause toggles) instead of polling a held flag yourself."""
        self._ensure_joysticks()
        cur = self._joy_buttons.get(index)
        prev = self._prev_joy_buttons.get(index)
        if not cur or not prev or n >= len(cur):
            return False
        return bool(cur[n]) and not bool(prev[n])

    def gamepad_button_released(self, n, index=0):
        """True only on the FIRST frame gamepad button `n` came back up."""
        self._ensure_joysticks()
        cur = self._joy_buttons.get(index)
        prev = self._prev_joy_buttons.get(index)
        if not cur or not prev or n >= len(cur):
            return False
        return not bool(cur[n]) and bool(prev[n])

    def gamepad_hat(self, index=0):
        """D-pad position as an (x, y) pair of -1/0/1 values, e.g.
        (0, -1) = down, (1, 0) = right, (-1, 1) = up-left. (0, 0) when
        no controller is available or the hat is centered."""
        self._ensure_joysticks()
        j = self._joysticks.get(index)
        if not j:
            return (0, 0)
        try:
            hx, hy = j.get_hat(0)
            return int(hx), int(hy)
        except Exception:
            return (0, 0)

    def gamepad_stick(self, stick_index=0, dead_zone=0.15, index=0):
        """Vector of one analog stick as an (x, y) float pair in [-1, 1].
        `stick_index` 0 = left stick, 1 = right stick (axes 0/1 and 2/3).
        Inputs inside `dead_zone` snap to exactly 0.0 and the zone is
        removed/rescaled, so an uncalibrated controller that rests at 0.1
        doesn't slowly drift your character.

        try:
            vx, vy = input.gamepad_stick()
            self.x += vx * 200 * dt
            self.y += vy * 200 * dt
        """
        self._ensure_joysticks()
        j = self._joysticks.get(index)
        if not j:
            return (0.0, 0.0)
        try:
            ax = float(j.get_axis(stick_index * 2))
            ay = float(j.get_axis(stick_index * 2 + 1))
        except Exception:
            return (0.0, 0.0)

        def _dist(f):
            mag = max(0.0, abs(f) - dead_zone)
            return mag / (1.0 - dead_zone) if dead_zone < 1.0 else 0.0

        return (round(_dist(ax) * (1 if ax >= 0 else -1), 4),
                round(_dist(ay) * (1 if ay >= 0 else -1), 4))

    def _poll_gamepad_edges(self):
        """Roll each controller's button snapshot forward one frame so
        gamepad_button_pressed/released can diff last frame vs this one.
        The first snapshot records prev == current (no edge)."""
        if not self._joysticks:
            return
        for idx, j in self._joysticks.items():
            try:
                state = tuple(bool(j.get_button(b)) for b in range(j.get_numbuttons()))
            except Exception:
                continue
            self._prev_joy_buttons[idx] = self._joy_buttons.get(idx, state)
            self._joy_buttons[idx] = state

    # ── Input Actions (see input_actions.py) ────────────────────────────────
    # Named, rebindable actions instead of checking raw keys — the SAME
    # action can respond to a keyboard key, a mouse button, AND a gamepad
    # button/axis at once, and can be rebound (in the Input Actions editor,
    # F10) without touching any script.

    def _binding_active(self, binding):
        t = binding.get("type")
        if t == "key":
            return self.key(binding.get("key", ""))
        if t == "mouse_button":
            return self.mouse_button(binding.get("button", 1))
        if t == "gamepad_button":
            return self.gamepad_button(binding.get("button", 0), binding.get("index", 0))
        if t == "gamepad_axis":
            val = self.gamepad_axis(binding.get("axis", 0), binding.get("index", 0))
            direction = binding.get("direction", 1)
            threshold = binding.get("threshold", 0.5)
            return (val * direction) >= threshold
        return False

    def _recompute_actions(self):
        self._action_pressed_names = set()
        self._action_released_names = set()
        if self._action_map is None:
            self._action_states = {}
            return
        new_states = {}
        for name, bindings in self._action_map.active_bindings().items():
            active = any(self._binding_active(b) for b in bindings)
            new_states[name] = active
            was_active = self._prev_action_states.get(name, False)
            if active and not was_active:
                self._action_pressed_names.add(name)
            if was_active and not active:
                self._action_released_names.add(name)
        self._prev_action_states = new_states
        self._action_states = new_states

    def action(self, name):
        """True while any binding for the named action is currently held.

        Usage:
            def on_update(dt):
                if input.action("jump") and self.velocity_y == 0:
                    self.velocity_y = -400
        """
        return self._action_states.get(name, False)

    def action_pressed(self, name):
        """True only on the exact frame the action started being held
        (like on_keydown, but for a rebindable action instead of a
        specific key)."""
        return name in self._action_pressed_names

    def action_released(self, name):
        """True only on the exact frame the action stopped being held."""
        return name in self._action_released_names

    def action_axis(self, negative, positive):
        """Convenience for movement: -1.0 / 0.0 / 1.0 from a pair of
        actions, e.g. input.action_axis("move_left", "move_right").
        If both (or neither) are held, returns 0.0."""
        v = 0.0
        if self.action(negative):
            v -= 1.0
        if self.action(positive):
            v += 1.0
        return v


# ─── Props Proxy ──────────────────────────────────────────────────────────────

class PropsProxy:
    """
    Safe dict-like access to another object's custom props.

    From a script:
        enemy = world.find("Enemy")
        enemy.props["health"] -= 10        # reduce enemy health
        print(enemy.props["health"])       # read it
        enemy.props["health"] = 50         # set it directly
    """

    def __init__(self, obj):
        self._obj = obj

    def __getitem__(self, key):
        if key in self._obj.props:
            return self._obj.props[key]["value"]
        raise KeyError(f"No prop '{key}' on {self._obj.name}. "
                       f"Declare it first with prop() in that object's script.")

    def __setitem__(self, key, value):
        if key in self._obj.props:
            self._obj.props[key]["value"] = value
            if self._obj.props[key].get("networked"):
                import builtins as _bt
                net = getattr(_bt, "_engine_network", None)
                if net is not None and net.is_connected:
                    net.sync_prop(self._obj.name, key, value)
        else:
            raise KeyError(f"No prop '{key}' on {self._obj.name}. "
                           f"Declare it first with prop() in that object's script.")

    def __contains__(self, key):
        return key in self._obj.props

    def get(self, key, default=None):
        if key in self._obj.props:
            return self._obj.props[key]["value"]
        return default

    def keys(self):
        return self._obj.props.keys()

    def __repr__(self):
        return "{" + ", ".join(
            f"{k!r}: {v['value']!r}" for k, v in self._obj.props.items()
        ) + "}"


# ─── Object Proxy ─────────────────────────────────────────────────────────────

class ObjectProxy:
    """Safe read/write proxy for a game object exposed to scripts as 'self'."""
    
    def __init__(self, obj):
        object.__setattr__(self, "_obj", obj)

    def __getattr__(self, name):
        obj = object.__getattribute__(self, "_obj")
        allowed = {
            "x", "y", "width", "height", "color", "rotation",
            "visible", "z_index", "y_sorted", "velocity_x", "velocity_y",
            "center_x", "center_y",
            "name", "object_type", "physics_enabled", "collidable",
            # Camera-specific
            "follow_target", "follow_speed", "follow_offset_x", "follow_offset_y",
            "deadzone_w", "deadzone_h", "zoom", "zoom_speed",
            "bounds_enabled", "bounds_x", "bounds_y", "bounds_w", "bounds_h",
            "shake_intensity", "shake_decay",
            # UI object properties (shared)
            "text", "font_size", "align", "bg_color", "text_color",
            "border_radius", "border_width", "alpha", "anchor_x", "anchor_y",
            "parent_panel",
            # UIButton
            "hover_color", "press_color", "on_click_fn",
            # UIBar / UISlider
            "value", "max_value", "min_value", "step", "show_text", "direction",
            "on_change_fn",
            # UIImage
            "image_path", "scale_mode", "tint",
            # UIPanel
            "title", "title_color", "draggable", "closeable",
            "padding", "gap", "layout", "clip_children", "show_shadow",
            # UIInput
            "input_type", "placeholder", "max_length", "focus_color",
            "on_submit_fn",
            # Added UI controls
            "options", "options_text", "selected_index",
            # Tilemap
            "tile_size", "columns", "rows", "tileset_path",
            "streaming", "chunk_size", "stream_radius",
            "origin_col", "origin_row", "tile_collision",
            # UI world-attachment (health bars, name tags, dialogue boxes)
            "follow_anchor", "hide_when_target_hidden",
            # UI custom textures/skins
            "bg_image_path", "bg_image_slice",
        }
        if name in allowed:
            # Safely return the attribute — UI objects may not have all world props
            return getattr(obj, name, None)
        if name == "numeric_value":
            # UIInput convenience — safe float read of a numeric field's value
            return getattr(obj, "numeric_value", 0.0)
        # Group / UIPanel children — read-only list of member names. Use
        # get_children() instead if you want the actual objects.
        if name == "children":
            return list(getattr(obj, "children", []))
        if name == "get_children":
            def _get_children():
                """Return the actual member objects of a Group (or a
                UIPanel's children) as ObjectProxy instances, resolved by
                name — skips any name that no longer matches an object.

                Usage:
                    for member in self.get_children():
                        member.color = (255, 0, 0)
                """
                import builtins as _bt
                world = getattr(_bt, "_engine_world", None)
                if world is None:
                    return []
                by_name = {o.name: o for o in world.objects}
                result = []
                for cname in getattr(obj, "children", []):
                    child = by_name.get(cname)
                    if child is not None:
                        result.append(ObjectProxy(child))
                return result
            return _get_children
        # Expose animator as a safe proxy for Sprite objects
        if name == "animator":
            anim = getattr(obj, "animator", None)
            if anim is not None:
                from animation import AnimatorProxy
                return AnimatorProxy(anim)
            raise AttributeError("This object has no animator (only Sprites do)")
        # get_component(type) — access built-in components
        if name == "get_component":
            def _get_comp(comp_type):
                for c in getattr(obj, "components", []):
                    if c.comp_type == comp_type:
                        if comp_type == "Spawner":
                            from components import SpawnerProxy
                            return SpawnerProxy(c, obj)
                        if comp_type == "Particles":
                            from particles import ParticlesProxy
                            return ParticlesProxy(c, obj)
                        if comp_type == "RigAnimator":
                            from rig_animation import RigAnimatorProxy
                            return RigAnimatorProxy(c)
                        return c
                return None
            return _get_comp

        # Expose props as a PropsProxy — always the OBJECT's props
        # This works the same whether in a legacy script or component script
        if name == "props":
            return PropsProxy(obj)
        # Allow self.prop() as a convenient alias for the global prop() function
        if name == "prop":
            # Find the prop function from the script's globals — it's injected there
            # Fall back to building one directly
            from scripting import ScriptInstance
            # Build a minimal prop fn bound to this object
            def _prop_alias(key, default=None, type_hint="auto", label=None, networked=False):
                if type_hint == "auto":
                    if isinstance(default, bool):    type_hint = "bool"
                    elif isinstance(default, int):   type_hint = "int"
                    elif isinstance(default, float): type_hint = "float"
                    elif isinstance(default, tuple): type_hint = "color"
                    else:                            type_hint = "str"
                if key not in obj.props:
                    obj.props[key] = {"value": default, "type": type_hint,
                                      "label": label or key, "default": default,
                                      "networked": bool(networked)}
                else:
                    obj.props[key]["label"] = label or key
                    obj.props[key]["type"]  = type_hint
                    obj.props[key]["networked"] = bool(networked)
                return obj.props[key]["value"]
            return _prop_alias
        # Camera methods
        if name in ("shake", "set_zoom"):
            method = getattr(obj, name, None)
            if method:
                return method
            raise AttributeError(f"This object has no method '{name}'")
        # Positioning convenience helpers
        if name == "set_position":
            def _set_position(x, y):
                obj.x = float(x)
                obj.y = float(y)
            return _set_position
        if name == "set_center":
            def _set_center(cx, cy):
                """Position this object so its CENTER (not its top-left
                corner) lands at (cx, cy) — e.g. self.set_center(400, 300)."""
                obj.set_center(cx, cy)
            return _set_center
        if name == "move_by":
            def _move_by(dx, dy):
                obj.x += float(dx)
                obj.y += float(dy)
            return _move_by
        # Face a point — self.face_toward(400, 300) points rotation at it.
        # Uses the object's center as the pivot so rotated parts/sprites
        # aim from their middle, not their top-left corner.
        if name == "face_toward":
            def _face_toward(tx, ty):
                cx = getattr(obj, "center_x", obj.x + getattr(obj, "width", 0) / 2.0)
                cy = getattr(obj, "center_y", obj.y + getattr(obj, "height", 0) / 2.0)
                obj.rotation = _math.degrees(_math.atan2(float(ty) - cy, float(tx) - cx))
            return _face_toward
        if name == "move_toward":
            def _move_toward(tx, ty, distance):
                cx = getattr(obj, "center_x", obj.x + getattr(obj, "width", 0) / 2.0)
                cy = getattr(obj, "center_y", obj.y + getattr(obj, "height", 0) / 2.0)
                dx, dy = float(tx) - cx, float(ty) - cy
                d = _math.hypot(dx, dy)
                if d > 0:
                    step = min(d, float(distance))
                    obj.x += dx / d * step
                    obj.y += dy / d * step
            return _move_toward
        # Tag query — self.has_tag("enemy") checks this object's Tag component(s)
        if name == "has_tag":
            def _has_tag(tag):
                for c in getattr(obj, "components", []):
                    if c.comp_type == "Tag" and c.enabled and tag in c.get_tags():
                        return True
                return False
            return _has_tag
        # Distance helpers — distance_to(other) or distance_to(x, y).
        if name == "distance_to":
            def _distance_to(other, oy=None):
                cx = getattr(obj, "center_x", obj.x + getattr(obj, "width", 0) / 2.0)
                cy = getattr(obj, "center_y", obj.y + getattr(obj, "height", 0) / 2.0)
                if oy is None and isinstance(other, ObjectProxy):
                    raw = object.__getattribute__(other, "_obj")
                    tx = getattr(raw, "center_x", raw.x + getattr(raw, "width", 0) / 2.0)
                    ty = getattr(raw, "center_y", raw.y + getattr(raw, "height", 0) / 2.0)
                else:
                    tx, ty = float(other), float(oy if oy is not None else 0.0)
                return _math.hypot(tx - cx, ty - cy)
            return _distance_to
        # Per-object private state — a plain dict attached to the object. This
        # is the per-entity scratchpad scripts previously had nowhere to put,
        # forcing them into module globals or the shared `game` blackboard.
        #   self.state["hp"] = 10
        #   if self.state.get("cooldown", 0) > 0: ...
        if name == "state":
            st = getattr(obj, "_script_state", None)
            if not isinstance(st, dict):
                st = {}
                try:
                    obj._script_state = st
                except Exception:
                    pass
            return st
        # Tilemap methods
        if name in ("get_tile", "set_tile", "resize_grid",
                    "stream", "set_solid", "is_solid"):
            method = getattr(obj, name, None)
            if method and getattr(obj, "object_type", None) == "Tilemap":
                return method
            raise AttributeError(f"This object has no method '{name}' (Tilemap only)")
        # Collision query helpers — delegate to the physics engine
        if name in ("is_touching", "is_touching_type", "get_touching"):
            import builtins
            physics = getattr(builtins, "_engine_physics", None)
            if physics is None:
                # Return a no-op so scripts don't crash outside play mode
                if name == "get_touching":
                    return lambda *a, **k: []
                return lambda *a, **k: False
            if name == "is_touching":
                return lambda target_name: physics.is_touching(obj, target_name)
            if name == "is_touching_type":
                return lambda t: physics.is_touching_type(obj, t)
            if name == "get_touching":
                return lambda: physics.get_touching(obj)
        # Top-down actor movement with slide against solid tiles
        if name == "move_actor":
            import builtins
            import physics as _physics_mod
            world_ref = getattr(builtins, "_engine_world", None)
            return lambda dx, dy: _physics_mod.move_actor(world_ref, obj, dx, dy)
        raise AttributeError(f"Script cannot read attribute '{name}'")

    def __setattr__(self, name, value):
        obj = object.__getattribute__(self, "_obj")
        writable = {
            "x", "y", "width", "height", "color", "rotation",
            "visible", "z_index", "y_sorted", "velocity_x", "velocity_y",
            "center_x", "center_y",
            "physics_enabled", "collidable",
            # Camera
            "follow_target", "follow_speed", "follow_offset_x", "follow_offset_y",
            "deadzone_w", "deadzone_h", "zoom", "zoom_speed",
            "bounds_enabled", "bounds_x", "bounds_y", "bounds_w", "bounds_h",
            "shake_intensity", "shake_decay",
            # UI shared
            "text", "font_size", "align", "bg_color", "text_color",
            "border_radius", "border_width", "alpha", "anchor_x", "anchor_y",
            "parent_panel",
            # UIButton
            "hover_color", "press_color", "on_click_fn",
            # UIBar / UISlider
            "value", "max_value", "min_value", "step", "show_text", "direction",
            "on_change_fn",
            # UIImage
            "image_path", "scale_mode", "tint",
            # UIPanel
            "title", "title_color", "draggable", "closeable",
            "padding", "gap", "layout", "clip_children", "show_shadow",
            # UIInput
            "input_type", "placeholder", "max_length", "focus_color",
            "on_submit_fn",
            # Added UI controls
            "options", "options_text", "selected_index",
            # Tilemap
            "tileset_path", "streaming", "chunk_size", "stream_radius",
            "tile_collision",
            # UI world-attachment (health bars, name tags, dialogue boxes)
            "follow_anchor", "hide_when_target_hidden",
            # UI custom textures/skins
            "bg_image_path", "bg_image_slice",
        }
        if name in writable:
            setattr(obj, name, value)
        elif name == "state":
            if not isinstance(value, dict):
                raise AttributeError("self.state must be assigned a dict")
            obj._script_state = dict(value)
        else:
            raise AttributeError(f"Script cannot write attribute '{name}'")

    def __repr__(self):
        obj = object.__getattribute__(self, "_obj")
        return f"<Object '{obj.name}'>"


# ─── World Proxy ──────────────────────────────────────────────────────────────

class WorldProxy:
    """Limited world access for scripts."""

    def __init__(self, world):
        self._world = world

    @property
    def language(self):
        return self._world.language

    @language.setter
    def language(self, value):
        self._world.set_language(value)

    def set_language(self, language):
        return self._world.set_language(language)

    def add_translation(self, language, key, text):
        self._world.add_translation(language, key, text)

    def translate(self, key, default=None, **values):
        return self._world.translate(key, default, **values)

    def localize_ui(self, object_name, key, default=None):
        return self._world.localize_ui(object_name, key, default)

    def find(self, name):
        """Find an object by name. Returns ObjectProxy or None."""
        for obj in self._world.objects:
            if obj.name == name:
                return ObjectProxy(obj)
        return None

    def find_all(self, object_type=None):
        """Return list of ObjectProxy for all objects, optionally filtered by type."""
        result = []
        for obj in self._world.objects:
            if object_type is None or obj.object_type == object_type:
                result.append(ObjectProxy(obj))
        return result

    def find_by_tag(self, tag):
        """Return list of ObjectProxy for all objects with the given tag."""
        return [ObjectProxy(o) for o in self._world.find_by_tag(tag)]

    def find_nearest(self, x, y, object_type=None, name=None, exclude=None):
        """Return the ObjectProxy whose CENTER is closest to point (x, y),
        or None if nothing matches the filters. Distance is measured from
        each object's center (center_x/center_y).

        Usage:
            nearest = world.find_nearest(self.x, self.y, object_type="Part",
                                         name="Enemy", exclude=self)
            if nearest and nearest.distance < 100:
                face_toward(nearest.x, nearest.y)
        """
        raw_exclude = None
        if isinstance(exclude, ObjectProxy):
            raw_exclude = object.__getattribute__(exclude, "_obj")
        elif exclude is not None:
            raw_exclude = exclude
        best, best_d = None, None
        for o in self._world.objects:
            if object_type is not None and o.object_type != object_type:
                continue
            if name is not None and o.name != name:
                continue
            if raw_exclude is not None and o is raw_exclude:
                continue
            cx = getattr(o, "center_x", o.x + getattr(o, "width", 0) / 2.0)
            cy = getattr(o, "center_y", o.y + getattr(o, "height", 0) / 2.0)
            d = (cx - x) ** 2 + (cy - y) ** 2
            if best is None or d < best_d:
                best, best_d = o, d
        return ObjectProxy(best) if best is not None else None

    def attach_ui(self, ui_name, target_name, anchor="above", offset_x=0.0, offset_y=-8.0):
        """Attach an existing UI object to a world object by name, so it
        tracks that object's screen position every frame — health bars
        over enemies, name tags, dialogue boxes over NPCs, etc.
        anchor: "above"|"center"|"below" the target's bounding box.
        Returns True on success.

        Usage:
            world.attach_ui("HealthBar1", "Enemy1", anchor="above", offset_y=-10)
        """
        return self._world.attach_ui(ui_name, target_name, anchor, offset_x, offset_y)

    def add_health_bar_for(self, target_name, width=60, height=8, offset_y=-10):
        """Create a UIBar already attached above the named object.
        Returns an ObjectProxy for the new bar, or None if not found.

        Usage (e.g. right after spawning an enemy):
            e = spawn("EnemyTemplate", x, y)
            world.add_health_bar_for(e.name)
        """
        raw = self._world.add_health_bar_for(target_name, width=width,
                                              height=height, offset_y=offset_y)
        return ObjectProxy(raw) if raw else None

    def add_dialogue_box_for(self, target_name, width=220, height=90, offset_y=-14, text="..."):
        """Create a UIPanel + UILabel already attached above the named
        object — starts hidden; toggle .visible from a script to show it
        on interaction. Returns an ObjectProxy for the new UIPanel."""
        raw = self._world.add_dialogue_box_for(target_name, width=width,
                                                height=height, offset_y=offset_y, text=text)
        return ObjectProxy(raw) if raw else None

    def show_dialogue_choices(self, prompt, choices, x=120, y=320, width=780):
        raw = self._world.show_dialogue_choices(prompt, choices,
                                                x=x, y=y, width=width)
        return ObjectProxy(raw) if raw else None

    def get_dialogue_choice(self, button_name):
        return self._world.get_dialogue_choice(button_name)

    def hide_dialogue_choices(self):
        self._world.hide_dialogue_choices()

    def play_avatar_animation(self, name, loop=None):
        """Play a named project avatar clip (for example, Wave during a cue)."""
        return self._world.play_avatar_animation(name, loop)

    def stop_avatar_animation(self):
        """Stop a forced avatar clip and resume automatic Idle/Walk poses."""
        return self._world.stop_avatar_animation()

    def find_all_by_name(self, pattern):
        """Return ObjectProxy list for every object whose name starts with
        `pattern` — handy for numbered groups like spawn(...) creates.

        Usage:
            enemies = world.find_all_by_name("Enemy_")  # Enemy_1, Enemy_2, ...
        """
        return [ObjectProxy(o) for o in self._world.objects if o.name.startswith(pattern)]

    def query_circle(self, x, y, radius, object_type=None, name=None,
                     tag=None, include_self=False, sort=False):
        """Return ObjectProxy list for every object whose CENTER lies inside
        the circle (x, y, radius). Optional filters mirror find_all/find_by_tag.

        This is the missing "who is near me?" query games kept re-implementing
        by hand (explosion damage, aggro radius, pickup range, ...).

        Usage:
            for e in world.query_circle(self.x, self.y, 120, name="Enemy"):
                e.hp = e.hp - 10
            hits = world.query_circle(cx, cy, 60, tag="breakable", sort=True)
        """
        r2 = float(radius) * float(radius)
        results = []
        for o in self._world.objects:
            if object_type is not None and o.object_type != object_type:
                continue
            if name is not None and o.name != name:
                continue
            if tag is not None:
                has = any(c.comp_type == "Tag" and c.enabled and tag in c.get_tags()
                          for c in getattr(o, "components", []))
                if not has:
                    continue
            cx = getattr(o, "center_x", o.x + getattr(o, "width", 0) / 2.0)
            cy = getattr(o, "center_y", o.y + getattr(o, "height", 0) / 2.0)
            d2 = (cx - float(x)) ** 2 + (cy - float(y)) ** 2
            if d2 <= r2:
                results.append((d2, o))
        if sort:
            results.sort(key=lambda t: t[0])
        return [ObjectProxy(o) for _, o in results]

    # ── Coordinate conversion (world ↔ screen) ────────────────────────────────
    # Scripts could not previously place a UI element / floating number at a
    # world position because the camera transform only lived in the renderer.

    def _camera(self):
        for o in self._world.objects:
            if o.object_type == "Camera":
                return o
        return None

    def world_to_screen(self, x, y):
        """Convert a WORLD point to screen (canvas) pixels using the active
        camera, zoom and shake. Returns (sx, sy).

        Usage:
            sx, sy = world.world_to_screen(self.x, self.y)
        """
        cx, cy, z = self._view_transform()
        return ((float(x) - cx) * z, (float(y) - cy) * z)

    def screen_to_world(self, sx, sy):
        """Inverse of world_to_screen — screen (canvas) pixels → world point."""
        cx, cy, z = self._view_transform()
        return ((float(sx) / z) + cx, (float(sy) / z) + cy)

    def _view_transform(self):
        """(cam_x, cam_y, zoom) the renderer is currently drawing with.
        Prefers the live values published each frame by Play mode; falls back
        to the Camera object's own x/y/zoom when running headless (tests)."""
        world = self._world
        cx = getattr(world, "_play_cam_x", None)
        cy = getattr(world, "_play_cam_y", None)
        z  = getattr(world, "_play_zoom", None)
        if cx is None or cy is None or z is None:
            cam = self._camera()
            if cam is not None:
                if cx is None: cx = getattr(cam, "x", 0.0)
                if cy is None: cy = getattr(cam, "y", 0.0)
                if z is None:  z = getattr(cam, "zoom", 1.0)
        return (cx or 0.0, cy or 0.0, (z or 1.0))

    # ── Full-screen effects (flash / fade / tint / vignette) ──────────────────

    def _fx(self):
        fx = getattr(self._world, "screen_fx", None)
        if fx is None:
            from screen_fx import FxStack
            fx = FxStack()
            try:
                self._world.screen_fx = fx
            except Exception:
                pass
        return fx

    def flash(self, color=(255, 255, 255), duration=0.18, alpha=200, on_done=None):
        """A quick full-screen colour wash that fades out. Great for hits,
        explosions, healing, a level-up bang.

        Usage:
            world.flash((255, 255, 255), duration=0.15)   # white hit flash
        """
        self._fx().flash(color, duration, alpha, on_done)

    def fade(self, color=(0, 0, 0), duration=0.5, hold=0.0, on_done=None):
        """Fade the screen TO `color` (opaque) over `duration`, hold, then run
        on_done. Use for Game Over curtains / scene changes.

        Usage:
            world.fade((0, 0, 0), 0.6, hold=0.3, on_done=restart)  # fade to black then restart
        """
        self._fx().fade(color, duration, hold, on_done)

    def fade_in(self, duration=0.5, color=(0, 0, 0), on_done=None):
        """Fade the screen back from a solid `color` to transparent."""
        self._fx().fade_in(duration, color, on_done)

    def tint(self, color=(255, 0, 0), alpha=40):
        """A persistent full-screen colour wash (alpha 0 clears it). Tint the
        screen red when the player is hurt: world.tint((255, 0, 0), 60)."""
        self._fx().set_tint(color, alpha)

    def vignette(self, strength=0.0, color=(0, 0, 0)):
        """Darken the edges of the screen (0.0 clears it, up to 1.0)."""
        self._fx().set_vignette(strength, color)

    def clear_screen_fx(self):
        """Remove every active flash/fade/tint/vignette."""
        self._fx().clear()

    @property
    def data(self):
        """Read-only host data table — a dict the project's Python build
        script attached via `world.host_data = {...}`. Scripts can read it
        (and nested values) without any string-injection hacks.

        Usage:
            for e in world.data.get("enemy_types", []):
                ...
        """
        import types as _types
        raw = getattr(self._world, "host_data", None)
        if not isinstance(raw, dict):
            return {}
        try:
            return _types.MappingProxyType(raw)
        except Exception:
            return raw

    # ── Runtime object creation (no template needed) ──────────────────────────

    def _create_object(self, raw, overrides):
        import builtins as _bt
        world = getattr(_bt, "_engine_world", None)
        scripts = getattr(_bt, "_engine_scripts", None)
        if world is None:
            return None
        existing = {o.name for o in world.objects}
        raw.name = _unique_name(raw.name, existing)
        for k, v in overrides.items():
            if hasattr(raw, k):
                setattr(raw, k, v)
        world.objects.append(raw)
        if scripts is not None:
            scripts.start_for_object(raw)
        return ObjectProxy(raw)

    def create_part(self, x=0, y=0, width=50, height=25, name="Part",
                    color=None, shape="rectangle", **overrides):
        """Build a brand-new Part entirely from code — no scene template
        needed (create_part/subclass of spawn() which clones an existing
        object). The part is added to the world immediately and any script
        assigned via script="..."/script=<str> runs its on_start().

        Returned ObjectProxy; extra keyword args set any attribute
        (script, collidable, physics_enabled, velocity_x, ...).

        Usage:
            wall = world.create_part(0, 500, width=200, height=40, color=(80,80,80), collidable=True)
            wall.script = "def on_start():\\n  print('hello from a code-built wall')"
        """
        from objects import Part
        if color is not None:
            overrides["color"] = tuple(color)
        overrides["shape"] = shape
        return self._create_object(
            Part(name=name, x=float(x), y=float(y),
                 width=float(width), height=float(height)),
            overrides)

    def create_sprite(self, x=0, y=0, width=64, height=64, name="Sprite",
                      image_path="", color=None, **overrides):
        """Build a brand-new Sprite from code (see create_part for the
        contract). Pass image_path to display an image asset."""
        from objects import Sprite
        if color is not None:
            overrides["color"] = tuple(color)
        overrides.setdefault("image_path", image_path)
        return self._create_object(
            Sprite(name=name, x=float(x), y=float(y),
                   width=float(width), height=float(height)),
            overrides)

    def create_label(self, x=0, y=0, width=180, height=28, name="Label",
                     text="Label", font_size=20, text_color=(255, 255, 255),
                     align="left", **overrides):
        """Build a brand-new UI text label from code (see create_part for
        the contract). Common tweaks: text, font_size, text_color, align,
        visible."""
        from ui_objects import UILabel
        overrides.setdefault("text", text)
        overrides.setdefault("font_size", font_size)
        overrides.setdefault("text_color", tuple(text_color))
        overrides.setdefault("align", align)
        return self._create_object(
            UILabel(name=name, x=float(x), y=float(y),
                    width=float(width), height=float(height)),
            overrides)

    def create_checkbox(self, x=0, y=0, width=180, height=28,
                        name="Checkbox", text="Checkbox", value=False,
                        **overrides):
        """Create a scriptable checkbox during Play."""
        from ui_objects import UICheckbox
        overrides.setdefault("text", text)
        overrides.setdefault("value", bool(value))
        return self._create_object(
            UICheckbox(name=name, x=float(x), y=float(y),
                       width=float(width), height=float(height)),
            overrides)

    def create_dropdown(self, x=0, y=0, width=180, height=32,
                        name="Dropdown", options=None, **overrides):
        """Create a scriptable option picker during Play."""
        from ui_objects import UIDropdown
        overrides.setdefault("options", list(options or ["Option 1", "Option 2"]))
        return self._create_object(
            UIDropdown(name=name, x=float(x), y=float(y),
                       width=float(width), height=float(height)),
            overrides)

    def restart(self):
        """Restart the current scene from scratch — reloads objects fresh
        and restarts scripts/physics/timers/tweens, same as pressing Stop
        then Play again. Great for a Game Over → Restart button."""
        import builtins as _bt
        _bt._engine_restart_request = True

    def quit(self):
        """Cleanly exit Play mode in the Studio, or quit back to the
        Launcher's home screen in a standalone build."""
        import builtins as _bt
        _bt._engine_quit_request = True

    @property
    def gravity(self):
        """Vertical gravity acceleration in px/s²; old scripts remain compatible."""
        import builtins as _bt
        physics = getattr(_bt, "_engine_physics", None)
        return physics.gravity if physics else self._world.gravity

    @gravity.setter
    def gravity(self, value):
        import builtins as _bt
        self._world.gravity = float(value)
        physics = getattr(_bt, "_engine_physics", None)
        if physics is not None:
            physics.gravity = float(value)

    @property
    def gravity_x(self):
        import builtins as _bt
        physics = getattr(_bt, "_engine_physics", None)
        return physics.gravity_x if physics else self._world.gravity_x

    @gravity_x.setter
    def gravity_x(self, value):
        import builtins as _bt
        self._world.gravity_x = float(value)
        physics = getattr(_bt, "_engine_physics", None)
        if physics is not None:
            physics.gravity_x = float(value)

    @property
    def gravity_vector(self):
        """Current gravity acceleration as an (x, y) pair in px/s²."""
        return (self.gravity_x, self.gravity)

    @gravity_vector.setter
    def gravity_vector(self, value):
        self.set_gravity(value[0], value[1])

    def set_gravity(self, x, y):
        """Set gravity acceleration on both axes, e.g. set_gravity(500, 0)."""
        self.gravity_x = x
        self.gravity = y

    def attach_to_panel(self, child_name, panel_name):
        """Attach a UI object to a panel by name."""
        child = next((o for o in self._world.objects if o.name == child_name), None)
        if child:
            self._world.attach_to_panel(child, panel_name)

    def detach_from_panel(self, child_name):
        """Remove a UI object from its parent panel."""
        child = next((o for o in self._world.objects if o.name == child_name), None)
        if child:
            self._world.detach_from_panel(child)

    def blocked(self, x, y):
        """True if the world PIXEL point (x, y) lands in a solid cell of
        any tilemap with tile_collision on. Use it for AI walkability,
        spawn placement, line-of-sight pre-checks, etc."""
        import physics as _physics_mod
        return _physics_mod.tiles_block_rect(self._world, x, y, 0.001, 0.001)

    def find_path(self, start_x, start_y, goal_x, goal_y, cell_size=32,
                  actor=None, actor_width=1, actor_height=1, max_nodes=20000,
                  clearance=8):
        """Find a 2D A* path in world pixels. Returns waypoint (x, y) tuples.

        Pass actor= self (or another object) to size the path around that
        actor's collider and ignore the actor itself as an obstacle.
        """
        from navigation import find_path
        raw_actor = (object.__getattribute__(actor, "_obj")
                     if isinstance(actor, ObjectProxy) else actor)
        if raw_actor is not None:
            actor_width = getattr(raw_actor, "width", actor_width)
            actor_height = getattr(raw_actor, "height", actor_height)
        return find_path(self._world, start_x, start_y, goal_x, goal_y,
                         cell_size=cell_size, actor_width=actor_width,
                         actor_height=actor_height, ignore=raw_actor,
                         max_nodes=max_nodes, clearance=clearance)

    def has_line_of_sight(self, x1, y1, x2, y2, ignore=None):
        """True when no solid object or collision tile blocks the segment."""
        from navigation import line_of_sight
        raw = (object.__getattribute__(ignore, "_obj")
               if isinstance(ignore, ObjectProxy) else ignore)
        return line_of_sight(self._world, x1, y1, x2, y2, ignore=raw)

    def create_navigation_agent(self, actor, speed=100, cell_size=32,
                                repath_interval=0.35, arrive_distance=5,
                                clearance=8):
        """Create a reusable path-following agent for an actor object.

        Call agent.update(dt) from that actor's on_update. Agents support
        set_destination(x, y), set_patrol([(x, y), ...]), chase(target,
        max_distance=...), stop(), is_moving, and has_path.
        """
        from navigation import NavigationAgent
        raw = object.__getattribute__(actor, "_obj") if isinstance(actor, ObjectProxy) else actor
        if raw is None or raw not in self._world.objects:
            raise ValueError("create_navigation_agent expects an object in this world")
        return NavigationAgent(self._world, raw, speed=speed,
                               cell_size=cell_size,
                               repath_interval=repath_interval,
                               arrive_distance=arrive_distance,
                               clearance=clearance)

    def raycast(self, x, y, dx, dy, max_distance=1000.0, exclude=None,
                layer=None, mask=None):
        """
        Cast a ray from (x, y) in direction (dx, dy) — need not be normalized,
        e.g. (1, 0) for straight right, or use a Vector2's .x/.y.
        Returns (hit_object_or_None, hit_x, hit_y, distance).

        Optional filters (both can be used together):
          layer — only hit objects whose Collider layer equals `layer`, or
                  opted into "all".
          mask  — only hit objects whose Collider bitmask overlaps `mask`.

        Usage:
            hit, hx, hy, dist = world.raycast(self.x, self.y, 0, 1, 200, exclude=self)
            if hit and hit.name == "Ground":
                # something solid is within 200px straight down
                ...
        """
        import builtins as _bt
        physics = getattr(_bt, "_engine_physics", None)
        if physics is None:
            return None, None, None, None
        raw_exclude = None
        if isinstance(exclude, ObjectProxy):
            raw_exclude = object.__getattribute__(exclude, "_obj")
        elif exclude is not None:
            raw_exclude = exclude
        obj, hx, hy, dist = physics.raycast(x, y, dx, dy, max_distance,
                                            exclude=raw_exclude, layer=layer,
                                            mask=mask)
        if obj is None:
            return None, None, None, None
        return ObjectProxy(obj), hx, hy, dist

    def load_scene(self, project_name, loading_time=0.0, data=None):
        """
        Switch to a different saved project (level/menu/etc.) at runtime.
        By default the switch happens right after the current frame
        finishes — Play mode stays on, but the world, physics, and all
        scripts restart fresh with the new scene's objects.

        Pass loading_time (seconds) to show a loading screen for that
        long before the switch actually happens — customize its look
        with world.loading_text / world.loading_bg first.

        Pass data=<anything> to hand the next scene information (level
        number, player HP, chosen character, ...). The receiving scene
        reads it via world.scene_data (best in a world script's
        on_start(), which runs once the new scene is live).

        Usage:
            def on_collision_enter(other, side):
                if other.name == "LevelExit":
                    world.loading_text = "Entering the dungeon..."
                    world.load_scene("Level 2", loading_time=1.5,
                                     data={"level": 2, "health": self.health})

        The project must already be saved (File > Save As / the Project
        Manager panel) — this loads a project by name, same as opening it
        from the Project Manager.
        """
        import builtins as _bt
        _bt._engine_scene_switch_request = project_name
        _bt._engine_scene_switch_delay = float(loading_time)
        _bt._engine_scene_switch_data = data

    @property
    def scene_data(self):
        """Data passed in by the PREVIOUS scene when it called
        world.load_scene(name, data=...), or None before any scene has
        switched. Read it in the receiving scene (e.g. in a world script's
        on_start()) to configure that level:
            def on_start():
                info = world.scene_data or {}
                lives = info.get("health", 3)
        Cleared when Play stops or a new Play session starts."""
        import builtins as _bt
        return getattr(_bt, "_engine_scene_data", None)

    @property
    def loading_text(self):
        """The label shown on the loading screen during a
        world.load_scene(name, loading_time>0) transition."""
        return self._world.loading_screen_text

    @loading_text.setter
    def loading_text(self, value):
        self._world.loading_screen_text = str(value)

    @property
    def loading_bg(self):
        """Background color (r,g,b) of the loading screen."""
        return self._world.loading_screen_bg

    @loading_bg.setter
    def loading_bg(self, value):
        self._world.loading_screen_bg = tuple(value)

    @property
    def input_locked(self):
        """Cutscene convention flag — YOUR player-control script should
        check `if not world.input_locked:` before handling movement, so
        a cutscene (or dialogue, or a menu) can cleanly take control away
        and hand it back. This engine doesn't force anything; it's a
        shared flag every script can read and set."""
        return self._world.input_locked

    @input_locked.setter
    def input_locked(self, value):
        self._world.input_locked = bool(value)

    @property
    def letterbox_enabled(self):
        """Black cinematic bars top/bottom of the canvas — the classic
        "this is a cutscene now" visual cue."""
        return self._world.letterbox_enabled

    @letterbox_enabled.setter
    def letterbox_enabled(self, value):
        self._world.letterbox_enabled = bool(value)

    @property
    def letterbox_ratio(self):
        """Bar height as a fraction of the canvas height (0.12 = 12%)."""
        return self._world.letterbox_ratio

    @letterbox_ratio.setter
    def letterbox_ratio(self, value):
        self._world.letterbox_ratio = max(0.0, min(0.4, float(value)))

    def set_letterbox(self, enabled, ratio=None):
        """Convenience one-liner: world.set_letterbox(True, 0.14)."""
        self._world.letterbox_enabled = bool(enabled)
        if ratio is not None:
            self._world.letterbox_ratio = max(0.0, min(0.4, float(ratio)))

    @property
    def camera(self):
        """Return the first Camera object as an ObjectProxy, or None."""
        for obj in self._world.objects:
            if obj.object_type == "Camera":
                return ObjectProxy(obj)
        return None

    @property
    def objects(self):
        return self.find_all()


# ─── Script Instance ──────────────────────────────────────────────────────────

class ScriptInstance:
    """
    Compiles and runs a script attached to one game object.
    Holds the script's namespace between calls (persistent state).
    """

    def __init__(self, obj, code, world_proxy, input_proxy, log_fn, component=None):
        self._obj = obj
        self._code = code
        self._log = log_fn
        self._valid = False
        self._error = None
        self._world_proxy = world_proxy
        self._input_proxy = input_proxy
        self._component   = component   # ScriptComponent or None
        self._source_at_compile = code
        self._reload_attempt_source = None

        # Build the script globals (single namespace — module-level scope)
        self._globals = {
            "self":      ObjectProxy(obj),
            "world":     world_proxy,
            "input":     input_proxy,
            "math":      _MATH_NS,
            "pygame":    pygame,
            "print":     self._script_print,
            "__builtins__": _safe_builtins(),
        }

    def _enabled(self):
        """Returns False if the component is disabled."""
        if self._component is not None:
            return self._component.enabled
        return True

    def _script_print(self, *args, sep=" ", end="\n"):
        msg = sep.join(str(a) for a in args)
        self._log(f"[{self._obj.name}] {msg}", "info")

    def _make_prop_fn(self):
        """
        Returns the prop() function exposed to scripts.

        Usage in a script:
            health    = prop("health",    100,   "int",   "Player Health")
            speed     = prop("speed",     200.0, "float", "Move Speed")
            is_alive  = prop("is_alive",  True,  "bool",  "Is Alive")
            team_name = prop("team",      "red", "str",   "Team Name")
            tint      = prop("tint", (255,100,50), "color", "Tint Color")

        - First call: registers the prop and returns the stored/default value
        - Subsequent Play sessions: returns the value set in the Properties panel
        - The prop shows up in the Properties panel under a "Script Properties" section
        """
        # Props ALWAYS go on the object, whether in a legacy script or component script
        # This way self.props always refers to the same dict regardless of context
        target = self._obj

        def _prop(name, default=None, type_hint="auto", label=None, networked=False):
            if type_hint == "auto":
                if isinstance(default, bool):        type_hint = "bool"
                elif isinstance(default, int):       type_hint = "int"
                elif isinstance(default, float):     type_hint = "float"
                elif isinstance(default, tuple):     type_hint = "color"
                else:                                type_hint = "str"

            if name not in target.props:
                target.props[name] = {
                    "value":   default,
                    "type":    type_hint,
                    "label":   label or name,
                    "default": default,
                    "networked": bool(networked),
                }
            else:
                target.props[name]["label"] = label or name
                target.props[name]["type"]  = type_hint
                target.props[name]["networked"] = bool(networked)

            return target.props[name]["value"]

        return _prop

    def _make_spawn_fn(self):
        """
        spawn(template_name, x=None, y=None, **overrides) — clone an object
        that exists in the scene (a "prefab") at runtime and add it to the
        world, fully running its own scripts from on_start().

        Usage:
            bullet = spawn("BulletTemplate", self.x, self.y)
            bullet.velocity_x = 400

        - template_name must be the name of an object already placed in the
          scene (it can be hidden/disabled — it's only used as a blueprint).
        - x/y default to the template's own position if omitted.
        - overrides lets you set any writable property in one call, e.g.
          spawn("Enemy", 100, 200, color=(255,0,0))
        - If the template is a Group (or any object with children, like a
          UIPanel), every member gets cloned along with it, keeping their
          relative positions, and the new group points at the new copies —
          so spawning a group duplicates the whole thing as one unit.
        - Any UI object ATTACHED to the template (a health bar/dialogue
          box via follow_target — see World.attach_ui) gets cloned too
          and re-pointed at the new copy, so e.g. spawn("Enemy", ...)
          brings its health bar along instead of leaving it pointed at
          the original template.
        Returns an ObjectProxy for the new object, or None if the template
        wasn't found.
        """
        def _spawn(template_name, x=None, y=None, **overrides):
            import builtins as _bt
            world = getattr(_bt, "_engine_world", None)
            scripts = getattr(_bt, "_engine_scripts", None)
            if world is None:
                return None
            template = next((o for o in world.objects if o.name == template_name), None)
            if template is None:
                self._log(
                    f"[spawn] No object named {template_name!r} to use as a template. "
                    f"spawn() takes the template's NAME (a string), e.g. spawn(\"Enemy\", x, y).",
                    "error", jump_target=_caller_jump_target(self))
                return None

            def _unique(base, existing):
                if base not in existing:
                    return base
                n = 1
                while f"{base}_{n}" in existing:
                    n += 1
                return f"{base}_{n}"

            existing = {o.name for o in world.objects}
            copy = template.copy()
            copy.name = _unique(template.name, existing)
            existing.add(copy.name)

            new_x = float(x) if x is not None else template.x
            new_y = float(y) if y is not None else template.y
            dx = new_x - template.x
            dy = new_y - template.y
            copy.x = new_x
            copy.y = new_y
            copy.visible = True

            child_names = list(getattr(template, "children", []))
            if child_names:
                by_name = {o.name: o for o in world.objects}
                new_children = []
                for cname in child_names:
                    child = by_name.get(cname)
                    if child is None:
                        continue
                    child_copy = child.copy()
                    child_copy.name = _unique(child.name, existing)
                    existing.add(child_copy.name)
                    child_copy.x = child.x + dx
                    child_copy.y = child.y + dy
                    if hasattr(child_copy, "parent"):
                        child_copy.parent = copy
                    world.objects.append(child_copy)
                    if scripts:
                        scripts.start_for_object(child_copy)
                    new_children.append(child_copy.name)
                copy.children = new_children

            for k, v in overrides.items():
                if hasattr(copy, k):
                    setattr(copy, k, v)

            world.objects.append(copy)

            # Bring along any UI attached to the template (health bars,
            # dialogue boxes, ...) instead of leaving it pointed at the
            # original template object.
            new_ui_names = world._duplicate_attached_ui(template.name, copy.name)
            if scripts:
                by_name2 = {o.name: o for o in world.objects}
                for uname in new_ui_names:
                    uobj = by_name2.get(uname)
                    if uobj is not None:
                        scripts.start_for_object(uobj)
            if scripts:
                scripts.start_for_object(copy)
            return ObjectProxy(copy)
        return _spawn

    def _make_destroy_fn(self):
        """
        destroy(target=None) — remove an object from the world immediately.
        target can be an ObjectProxy (e.g. another object, or `self`), or
        omitted to destroy the object this script is attached to.
        Destroying a Group also destroys everything inside it.

        Usage:
            def on_collision_enter(other, side):
                if other.name == "Bullet":
                    destroy(self)
        """
        def _destroy(target=None):
            import builtins as _bt
            world = getattr(_bt, "_engine_world", None)
            scripts = getattr(_bt, "_engine_scripts", None)
            if world is None:
                return
            if target is None:
                raw = self._obj
            elif isinstance(target, ObjectProxy):
                raw = object.__getattribute__(target, "_obj")
            else:
                raw = target

            to_remove = [raw]
            if getattr(raw, "object_type", None) == "Group":
                by_name = {o.name: o for o in world.objects}
                for cname in getattr(raw, "children", []):
                    child = by_name.get(cname)
                    if child is not None:
                        to_remove.append(child)

            for obj in to_remove:
                if obj in world.objects:
                    world.objects.remove(obj)
                if scripts:
                    scripts.stop_for_object(obj)
        return _destroy

    def _make_emit_fn(self):
        """
        emit(event_name, *args) — broadcast a global message to every running
        script. Any script that defines a matching on_<event_name>(*args)
        function will have it called this frame. Great for decoupling
        objects that shouldn't need direct references to each other
        (game-over screens, score updates, wave triggers, etc).

        Usage:
            # In the player's script when it dies:
            emit("player_died")

            # In a UI/game-manager script:
            def on_player_died():
                self.text = "GAME OVER"
        """
        def _emit(event_name, *args):
            import builtins as _bt
            scripts = getattr(_bt, "_engine_scripts", None)
            if scripts:
                scripts.call_fn(f"on_{event_name}", *args)
        return _emit

    def _get_save_data(self):
        """Return the engine's persistent SaveData instance (the `save`
        global), or a harmless no-op stand-in if used outside Play mode."""
        import builtins as _bt
        sd = getattr(_bt, "_engine_save", None)
        if sd is not None:
            return sd

        class _NoSave:
            def get(self, key, default=None): return default
            def set(self, key, value): pass
            def has(self, key): return False
            def increment(self, key, amount=1): return amount
            def delete(self, key): pass
            def clear(self): pass
            def save(self): return False
        return _NoSave()

    def compile_and_start(self):
        """Compile code and run on_start() if defined."""
        self._valid = False
        self._error = None
        # Use a SINGLE dict as both globals and locals so that all top-level
        # assignments (including those inside on_start) share one namespace.
        # This mirrors how a normal Python module works.
        import random as _random
        from vector import Vector2
        from statemachine import StateMachine
        from pool import ObjectPool
        from behavior_tree import BehaviorTree
        from cutscene_timeline import CutsceneTimeline
        from inventory import Inventory

        self._globals = {
            "self":      ObjectProxy(self._obj),
            "world":     self._world_proxy,
            "input":     self._input_proxy,
            "math":      _MATH_NS,
            "random":    _random,
            "Vector2":   Vector2,
            "vec":       Vector2,
            "pygame":    pygame,
            "print":     self._script_print,
            "prop":      self._make_prop_fn(),
            "spawn":     self._make_spawn_fn(),
            "destroy":   self._make_destroy_fn(),
            "emit":      self._make_emit_fn(),
            "save":      self._get_save_data(),
            "StateMachine": StateMachine,
            "ObjectPool":   ObjectPool,
            "BehaviorTree": BehaviorTree,
            "CutsceneTimeline": CutsceneTimeline,
            "Inventory": Inventory,
            "__builtins__": _safe_builtins(),
        }
        # Inject component proxy if this is a component script
        if self._component is not None:
            from components import ComponentProxy
            self._globals["component"] = ComponentProxy(self._component)
        else:
            self._globals["component"] = None
        # Inject tween functions
        import builtins as _bt
        tween_mgr = getattr(_bt, "_engine_tweens", None)
        if tween_mgr:
            tw_fn, twc_fn = tween_mgr.make_script_fns(self._obj)
            self._globals["tween"]        = tw_fn
            self._globals["tween_cancel"] = twc_fn
        # Inject timer functions
        timer_mgr = getattr(_bt, "_engine_timers", None)
        if timer_mgr:
            after_fn, every_fn, cancel_fn, result_fn = timer_mgr.make_script_fns()
            self._globals["after"]         = after_fn
            self._globals["every"]         = every_fn
            self._globals["cancel_timer"]  = cancel_fn
            self._globals["timer_result"]  = result_fn
        # Inject coroutine-style sequence helpers (wait + start_sequence)
        scripts_runner = getattr(_bt, "_engine_scripts", None)
        if scripts_runner is not None:
            self._globals["wait"]          = scripts_runner._make_wait_fn()
            self._globals["start_sequence"] = scripts_runner._make_start_sequence_fn()
            self._globals["cancel_sequence"] = scripts_runner.cancel_sequence

        # Inject shared game state (a "game" global every script can read
        # and write — see game_state.py)
        game_state = getattr(_bt, "_engine_game", None)
        if game_state is not None:
            self._globals["game"] = game_state
        # Inject total-elapsed/frame/timescale tracker (see time_tracker.py)
        time_tracker = getattr(_bt, "_engine_time", None)
        if time_tracker is not None:
            self._globals["time"] = time_tracker
        # Inject global one-shot sound/music helper (see audio.py)
        audio_mgr = getattr(_bt, "_engine_audio", None)
        if audio_mgr is not None:
            self._globals["audio"] = audio_mgr
        # Inject multiplayer networking (see networking.py)
        network_mgr = getattr(_bt, "_engine_network", None)
        if network_mgr is not None:
            self._globals["network"] = network_mgr
        try:
            code_name = (f"<{self._obj.name}/{self._component.name}>" if self._component
                        else f"<{self._obj.name}>")
            self._code_name = code_name
            compiled = compile(self._code, code_name, "exec")
            # Pass the SAME dict for both globals and locals → module-level scope
            exec(compiled, self._globals)
            self._valid = True
        except Exception as e:
            self._error = str(e)
            self._log(f"[{self._obj.name}] Script compile error: {e}", "error")
            return

        # Call on_start — it can freely set module-level variables
        fn = self._globals.get("on_start")
        if fn:
            self._call(fn)

    def update(self, dt):
        if not self._valid:
            return
        fn = self._globals.get("on_update")
        if fn:
            self._call(fn, dt)

    def keydown(self, key_name):
        if not self._valid:
            return
        fn = self._globals.get("on_keydown")
        if fn:
            self._call(fn, key_name)

    def keyup(self, key_name):
        if not self._valid:
            return
        fn = self._globals.get("on_key_up")
        if fn:
            self._call(fn, key_name)

    def _call(self, fn, *args):
        try:
            fn(*args)
        except Exception:
            import sys
            exc_tb = sys.exc_info()[2]
            code_name = getattr(self, "_code_name", f"<{self._obj.name}>")
            jump_line = None
            for frame in traceback.extract_tb(exc_tb):
                if frame.filename == code_name:
                    jump_line = frame.lineno   # last match = deepest frame in THIS script
            tag = f"{self._obj.name}/{self._component.name}" if self._component else self._obj.name
            jump_target = (self._obj.name,
                          self._component.name if self._component else None, jump_line)
            tb = traceback.format_exc(limit=4)
            # Log the full traceback lines (skip the outermost engine frame)
            lines = [l for l in tb.strip().splitlines() if "<module>" not in l]
            for line in lines[-3:]:
                self._log(f"[{tag}] {line.strip()}", "error", jump_target=jump_target)
            # Disable script after a runtime error so it doesn't spam every frame.
            # The script TEXT on the object is never touched — only execution stops.
            self._valid = False
            self._log(f"[{tag}] Script disabled until next Play. Fix the error and press Play again.",
                      "warn", jump_target=jump_target)


# ─── World Script (not attached to any object) ────────────────────────────────

class WorldSelfProxy:
    """
    Exposed as `self` inside a World Script — much lighter than
    ObjectProxy since it isn't attached to any object. Only exposes
    world-level custom variables (declared via prop()), the same way
    self.props works on a regular object's script.
    """

    def __init__(self, world_obj):
        object.__setattr__(self, "_world", world_obj)

    @property
    def props(self):
        return PropsProxy(object.__getattribute__(self, "_world"))

    def __repr__(self):
        return "<WorldScript self>"


class WorldScriptInstance:
    """
    Like ScriptInstance, but not attached to any GameObject — for
    world-level logic and variables (game managers, wave/level state,
    anything that doesn't belong to one specific Part/Sprite/UI object).
    Runs its own on_start/on_update/on_keydown/on_key_up, can emit()/
    receive events like any other script, and can declare its own
    prop()-style variables (stored on World.props, shown in the World
    Scripts panel instead of an object's Properties panel).
    """

    def __init__(self, world_script, world_obj, world_proxy, input_proxy, log_fn):
        self._script = world_script    # a WorldScript (name/script/enabled)
        self._world_obj = world_obj    # the raw World instance (holds .props)
        self._log = log_fn
        self._valid = False
        self._error = None
        self._world_proxy = world_proxy
        self._input_proxy = input_proxy
        self._globals = {}
        # For compatibility with ScriptRunner helpers that assume every
        # instance belongs to an object (get_instance/get_instances/etc.)
        self._obj = None
        self._component = None
        self._source_at_compile = world_script.script
        self._reload_attempt_source = None

    def _enabled(self):
        return self._script.enabled

    def _script_print(self, *args, sep=" ", end="\n"):
        msg = sep.join(str(a) for a in args)
        self._log(f"[World:{self._script.name}] {msg}", "info")

    def _make_prop_fn(self):
        target = self._world_obj  # world-level "variables" live on World.props

        def _prop(name, default=None, type_hint="auto", label=None, networked=False):
            if type_hint == "auto":
                if isinstance(default, bool):        type_hint = "bool"
                elif isinstance(default, int):       type_hint = "int"
                elif isinstance(default, float):     type_hint = "float"
                elif isinstance(default, tuple):     type_hint = "color"
                else:                                type_hint = "str"
            if name not in target.props:
                target.props[name] = {
                    "value": default, "type": type_hint,
                    "label": label or name, "default": default,
                    "networked": bool(networked),
                }
            else:
                target.props[name]["label"] = label or name
                target.props[name]["type"]  = type_hint
                target.props[name]["networked"] = bool(networked)
            return target.props[name]["value"]
        return _prop

    def _make_spawn_fn(self):
        def _spawn(template_name, x=None, y=None, **overrides):
            import builtins as _bt
            world = getattr(_bt, "_engine_world", None)
            scripts = getattr(_bt, "_engine_scripts", None)
            if world is None:
                return None
            template = next((o for o in world.objects if o.name == template_name), None)
            if template is None:
                self._log(
                    f"[spawn] No object named {template_name!r} to use as a template. "
                    f"spawn() takes the template's NAME (a string), e.g. spawn(\"Enemy\", x, y).",
                    "error", jump_target=_caller_jump_target(self))
                return None

            def _unique(base, existing):
                if base not in existing:
                    return base
                n = 1
                while f"{base}_{n}" in existing:
                    n += 1
                return f"{base}_{n}"

            existing = {o.name for o in world.objects}
            copy = template.copy()
            copy.name = _unique(template.name, existing)
            existing.add(copy.name)

            new_x = float(x) if x is not None else template.x
            new_y = float(y) if y is not None else template.y
            dx = new_x - template.x
            dy = new_y - template.y
            copy.x = new_x
            copy.y = new_y
            copy.visible = True

            child_names = list(getattr(template, "children", []))
            if child_names:
                by_name = {o.name: o for o in world.objects}
                new_children = []
                for cname in child_names:
                    child = by_name.get(cname)
                    if child is None:
                        continue
                    child_copy = child.copy()
                    child_copy.name = _unique(child.name, existing)
                    existing.add(child_copy.name)
                    child_copy.x = child.x + dx
                    child_copy.y = child.y + dy
                    if hasattr(child_copy, "parent"):
                        child_copy.parent = copy
                    world.objects.append(child_copy)
                    if scripts:
                        scripts.start_for_object(child_copy)
                    new_children.append(child_copy.name)
                copy.children = new_children

            for k, v in overrides.items():
                if hasattr(copy, k):
                    setattr(copy, k, v)

            world.objects.append(copy)

            # Bring along any UI attached to the template (health bars,
            # dialogue boxes, ...) instead of leaving it pointed at the
            # original template object.
            new_ui_names = world._duplicate_attached_ui(template.name, copy.name)
            if scripts:
                by_name2 = {o.name: o for o in world.objects}
                for uname in new_ui_names:
                    uobj = by_name2.get(uname)
                    if uobj is not None:
                        scripts.start_for_object(uobj)
            if scripts:
                scripts.start_for_object(copy)
            return ObjectProxy(copy)
        return _spawn

    def _make_destroy_fn(self):
        def _destroy(target=None):
            # A World Script has no "self object", so unlike a regular
            # object's destroy(), a target is always required here.
            import builtins as _bt
            world = getattr(_bt, "_engine_world", None)
            scripts = getattr(_bt, "_engine_scripts", None)
            if target is None:
                self._log("[destroy] World Scripts must pass an explicit "
                          "target, e.g. destroy(world.find('Enemy1'))", "warn")
                return
            if world is None:
                return
            if isinstance(target, ObjectProxy):
                raw = object.__getattribute__(target, "_obj")
            else:
                raw = target

            to_remove = [raw]
            if getattr(raw, "object_type", None) == "Group":
                by_name = {o.name: o for o in world.objects}
                for cname in getattr(raw, "children", []):
                    child = by_name.get(cname)
                    if child is not None:
                        to_remove.append(child)

            for obj in to_remove:
                if obj in world.objects:
                    world.objects.remove(obj)
                if scripts:
                    scripts.stop_for_object(obj)
        return _destroy

    def _make_emit_fn(self):
        def _emit(event_name, *args):
            import builtins as _bt
            scripts = getattr(_bt, "_engine_scripts", None)
            if scripts:
                scripts.call_fn(f"on_{event_name}", *args)
        return _emit

    def _get_save_data(self):
        import builtins as _bt
        sd = getattr(_bt, "_engine_save", None)
        if sd is not None:
            return sd

        class _NoSave:
            def get(self, key, default=None): return default
            def set(self, key, value): pass
            def has(self, key): return False
            def increment(self, key, amount=1): return amount
            def delete(self, key): pass
            def clear(self): pass
            def save(self): return False
        return _NoSave()

    def compile_and_start(self):
        self._valid = False
        self._error = None
        import random as _random
        from vector import Vector2
        from statemachine import StateMachine
        from pool import ObjectPool
        from behavior_tree import BehaviorTree
        from cutscene_timeline import CutsceneTimeline
        from inventory import Inventory

        self._globals = {
            "self":      WorldSelfProxy(self._world_obj),
            "world":     self._world_proxy,
            "input":     self._input_proxy,
            "math":      _MATH_NS,
            "random":    _random,
            "Vector2":   Vector2,
            "vec":       Vector2,
            "pygame":    pygame,
            "print":     self._script_print,
            "prop":      self._make_prop_fn(),
            "spawn":     self._make_spawn_fn(),
            "destroy":   self._make_destroy_fn(),
            "emit":      self._make_emit_fn(),
            "save":      self._get_save_data(),
            "StateMachine": StateMachine,
            "ObjectPool":   ObjectPool,
            "BehaviorTree": BehaviorTree,
            "CutsceneTimeline": CutsceneTimeline,
            "Inventory": Inventory,
            "__builtins__": _safe_builtins(),
        }

        import builtins as _bt
        tween_mgr = getattr(_bt, "_engine_tweens", None)
        if tween_mgr:
            tw_fn, twc_fn = tween_mgr.make_script_fns(None)
            self._globals["tween"]        = tw_fn
            self._globals["tween_cancel"] = twc_fn
        timer_mgr = getattr(_bt, "_engine_timers", None)
        if timer_mgr:
            after_fn, every_fn, cancel_fn, result_fn = timer_mgr.make_script_fns()
            self._globals["after"]        = after_fn
            self._globals["every"]        = every_fn
            self._globals["cancel_timer"] = cancel_fn
            self._globals["timer_result"] = result_fn
        # Inject coroutine-style sequence helpers (wait + start_sequence)
        scripts_runner = getattr(_bt, "_engine_scripts", None)
        if scripts_runner is not None:
            self._globals["wait"]          = scripts_runner._make_wait_fn()
            self._globals["start_sequence"] = scripts_runner._make_start_sequence_fn()
            self._globals["cancel_sequence"] = scripts_runner.cancel_sequence
        game_state = getattr(_bt, "_engine_game", None)
        if game_state is not None:
            self._globals["game"] = game_state
        time_tracker = getattr(_bt, "_engine_time", None)
        if time_tracker is not None:
            self._globals["time"] = time_tracker
        audio_mgr = getattr(_bt, "_engine_audio", None)
        if audio_mgr is not None:
            self._globals["audio"] = audio_mgr
        network_mgr = getattr(_bt, "_engine_network", None)
        if network_mgr is not None:
            self._globals["network"] = network_mgr

        try:
            code_name = f"<World:{self._script.name}>"
            self._code_name = code_name
            compiled = compile(self._script.script, code_name, "exec")
            exec(compiled, self._globals)
            self._valid = True
        except Exception as e:
            self._error = str(e)
            self._log(f"[World:{self._script.name}] Script compile error: {e}", "error")
            return

        fn = self._globals.get("on_start")
        if fn:
            self._call(fn)

    def update(self, dt):
        if not self._valid:
            return
        fn = self._globals.get("on_update")
        if fn:
            self._call(fn, dt)

    def keydown(self, key_name):
        if not self._valid:
            return
        fn = self._globals.get("on_keydown")
        if fn:
            self._call(fn, key_name)

    def keyup(self, key_name):
        if not self._valid:
            return
        fn = self._globals.get("on_key_up")
        if fn:
            self._call(fn, key_name)

    def _call(self, fn, *args):
        try:
            fn(*args)
        except Exception:
            import sys
            exc_tb = sys.exc_info()[2]
            code_name = getattr(self, "_code_name", f"<World:{self._script.name}>")
            jump_line = None
            for frame in traceback.extract_tb(exc_tb):
                if frame.filename == code_name:
                    jump_line = frame.lineno
            jump_target = ("__world__", self._script.name, jump_line)
            tb = traceback.format_exc(limit=4)
            lines = [l for l in tb.strip().splitlines() if "<module>" not in l]
            for line in lines[-3:]:
                self._log(f"[World:{self._script.name}] {line.strip()}", "error", jump_target=jump_target)
            self._valid = False
            self._log(f"[World:{self._script.name}] Script disabled until next Play. "
                      f"Fix the error and press Play again.", "warn", jump_target=jump_target)


# ─── Script Runner ────────────────────────────────────────────────────────────

def _unique_name(base, existing):
    """Name an object `base` unless it's taken, then base_1, base_2, ..."""
    if base not in existing:
        return base
    n = 1
    while f"{base}_{n}" in existing:
        n += 1
    return f"{base}_{n}"


class WaitToken:
    """What wait(seconds) yields inside a start_sequence() generator —
    tells the Sequence to pause that long before advancing."""
    __slots__ = ("seconds",)

    def __init__(self, seconds):
        self.seconds = float(seconds)


class Sequence:
    """Drives one start_sequence(generator) — advances the generator one
    step each time its current wait() has elapsed. Errors are logged once
    and the sequence stops (it never crashes the game)."""

    def __init__(self, generator, name, log_fn):
        self._gen = generator
        self._name = name
        self._log = log_fn
        self._remaining = 0.0
        self._done = False

    @property
    def done(self):
        return self._done

    def cancel(self):
        self._done = True

    def step(self, dt):
        if self._done:
            return
        self._remaining -= dt
        if self._remaining > 0:
            return
        try:
            yielded = next(self._gen)
            if isinstance(yielded, WaitToken):
                self._remaining = max(0.0, yielded.seconds)
            elif yielded is None:
                self._remaining = 0.0   # resume on the next frame
            else:
                self._log(f"[sequence:{self._name}] Unsupported yield {yielded!r} "
                          "— start_sequence() generators should only yield wait(...)",
                          "warn")
        except StopIteration:
            self._done = True
        except Exception:
            import traceback as _tb
            self._log(f"[sequence:{self._name}] {_tb.format_exc(limit=3).strip()}", "error")
            self._done = True


class ScriptRunner:
    """
    Manages all ScriptInstances for a play session.
    Call start() when play begins, update() each frame, stop() on stop.
    """

    def __init__(self, console_log_fn):
        self._log = console_log_fn
        self._instances = []
        self._sequences = []
        self.input = InputProxy()
        self._world_proxy = None
        self.hot_reload_enabled = True

    # ── start_sequence() / wait() support ────────────────────────────────────
    def _make_wait_fn(self):
        """wait(seconds) — only meaningful inside start_sequence():"""
        def _wait(seconds=0.0):
            return WaitToken(seconds)
        return _wait

    def _make_start_sequence_fn(self):
        """start_sequence(generator) — run a generator as scripted timing:
        each yield wait(s) pauses it, letting timed logic read top-to-bottom."""
        def _start_sequence(generator, name="sequence"):
            if not hasattr(generator, "__next__"):
                self._log("[sequence] start_sequence() needs a generator, e.g. "
                          f"start_sequence(my_animation()); got {generator!r}", "error")
                return None
            seq = Sequence(generator, name, self._log)
            self._sequences.append(seq)
            return seq
        return _start_sequence

    def cancel_sequence(self, seq):
        """Stop a sequence started via start_sequence(...)."""
        if seq is not None:
            seq.cancel()
        self._sequences = [s for s in self._sequences if s is not seq]

    def _update_sequences(self, dt):
        alive = []
        for seq in self._sequences:
            seq.step(dt)
            if not seq.done:
                alive.append(seq)
        self._sequences = alive

    def start(self, world):
        """Compile and start all object scripts and components."""
        self._instances = []
        self._sequences = []
        self._world_proxy = WorldProxy(world)
        count = 0

        # ── World Scripts (not attached to any object) ─────────────────────────
        for ws in getattr(world, "world_scripts", []):
            if not ws.enabled or not ws.script.strip():
                continue
            inst = WorldScriptInstance(ws, world, self._world_proxy, self.input, self._log)
            inst.compile_and_start()
            self._instances.append(inst)
            count += 1

        for obj in world.objects:
            # ── Legacy single script ───────────────────────────────────────────
            script = getattr(obj, "script", "").strip()
            if script:
                inst = ScriptInstance(
                    obj, script,
                    self._world_proxy, self.input, self._log,
                    component=None,
                )
                inst.compile_and_start()
                self._instances.append(inst)
                count += 1

            # ── Component scripts ──────────────────────────────────────────────
            for comp in getattr(obj, "components", []):
                if comp.comp_type not in ("Script", "Behavior") or not comp.enabled:
                    continue
                source = self._component_source(comp, world)
                if source is None:
                    if comp.comp_type == "Behavior" and comp.behavior_name:
                        self._log(f"[{obj.name}] Behavior '{comp.behavior_name}' was not found in this project's Behaviors section.", "error")
                    continue
                if not source.strip():
                    continue
                inst = ScriptInstance(
                    obj, source,
                    self._world_proxy, self.input, self._log,
                    component=comp,
                )
                inst.compile_and_start()
                self._instances.append(inst)
                count += 1

        if count:
            self._log(f"Scripts: {count} script(s) started", "info")

    def update(self, dt):
        """Call on_update(dt) on all running scripts."""
        self.input.update()
        if self.hot_reload_enabled:
            self.reload_changed_scripts()
        for inst in self._instances:
            if not inst._enabled():
                continue
            inst.update(dt)
        self._update_sequences(dt)
        self.input._end_frame()

    @staticmethod
    def _live_source(inst):
        """Return the editable source currently backing an instance."""
        if isinstance(inst, WorldScriptInstance):
            return inst._script.script
        if inst._component is not None:
            if inst._component.comp_type == "Behavior":
                from behavior_assets import load_behavior
                return load_behavior(inst._component.behavior_name,
                                     getattr(inst._world_proxy, "_world", None))
            return inst._component.script
        return getattr(inst._obj, "script", "")

    @staticmethod
    def _component_source(component, world=None):
        if component.comp_type == "Script":
            return component.script
        from behavior_assets import load_behavior
        return load_behavior(component.behavior_name, world)

    def reload_changed_scripts(self):
        """Atomically replace scripts whose editor source changed in Play.

        A replacement is only installed after it compiled successfully, so
        a typo never kills the last working version. Module locals are
        deliberately reset and ``on_start`` is run again; object/world
        properties and the shared ``game`` state remain live.
        """
        replacements = []
        for index, inst in enumerate(self._instances):
            source = self._live_source(inst)
            if source is None:
                continue
            if source == inst._source_at_compile or source == inst._reload_attempt_source:
                continue
            if isinstance(inst, WorldScriptInstance):
                candidate = WorldScriptInstance(inst._script, inst._world_obj,
                                                inst._world_proxy, inst._input_proxy, self._log)
                label = f"World:{inst._script.name}"
            else:
                candidate = ScriptInstance(inst._obj, source, inst._world_proxy,
                                           inst._input_proxy, self._log, inst._component)
                label = (f"{inst._obj.name}/{inst._component.name}"
                         if inst._component else inst._obj.name)
            candidate.compile_and_start()
            if candidate._valid:
                candidate._source_at_compile = source
                replacements.append((index, candidate, label))
            else:
                # Avoid recompiling and re-logging the same invalid edit
                # every frame. The next source change gets a fresh attempt.
                inst._reload_attempt_source = source
        for index, candidate, label in replacements:
            self._instances[index] = candidate
            self._log(f"Hot reloaded: {label}", "info")

    def keydown(self, key_name):
        """Dispatch keydown event to all scripts."""
        key_name = normalize_key(key_name)
        for inst in self._instances:
            if not inst._enabled():
                continue
            inst.keydown(key_name)

    def keyup(self, key_name):
        """Dispatch keyup event to all scripts."""
        key_name = normalize_key(key_name)
        for inst in self._instances:
            if not inst._enabled():
                continue
            inst.keyup(key_name)

    def stop(self):
        self._instances = []
        self._sequences = []
        self._world_proxy = None

    def start_for_object(self, obj):
        """Compile and start scripts (legacy + components) for ONE object
        created at runtime (e.g. via the spawn() script function). Mirrors
        the per-object logic in start(), so spawned objects behave exactly
        like objects that were already in the scene when Play was pressed."""
        if self._world_proxy is None:
            return
        script = getattr(obj, "script", "").strip()
        if script:
            inst = ScriptInstance(
                obj, script, self._world_proxy, self.input, self._log, component=None)
            inst.compile_and_start()
            self._instances.append(inst)

        for comp in getattr(obj, "components", []):
            if comp.comp_type not in ("Script", "Behavior") or not comp.enabled:
                continue
            source = self._component_source(comp, self._world_proxy._world)
            if source is None:
                if comp.comp_type == "Behavior" and comp.behavior_name:
                    self._log(f"[{obj.name}] Behavior '{comp.behavior_name}' was not found in this project's Behaviors section.", "error")
                continue
            if not source.strip():
                continue
            inst = ScriptInstance(
                obj, source, self._world_proxy, self.input, self._log, component=comp)
            inst.compile_and_start()
            self._instances.append(inst)

    def stop_for_object(self, obj):
        """Remove all script instances belonging to obj (used by destroy())."""
        self._instances = [i for i in self._instances if i._obj is not obj]

    def call_fn(self, fn_name, *args):
        """Call a named function in ALL running scripts that define it."""
        for inst in self._instances:
            if not inst._valid or not inst._enabled():
                continue
            fn = inst._globals.get(fn_name)
            if callable(fn):
                inst._call(fn, *args)

    def call_fn_on_obj(self, obj, fn_name, *args):
        """Call a function only on scripts belonging to a specific object."""
        for inst in self._instances:
            if inst._obj is not obj:
                continue
            if not inst._valid or not inst._enabled():
                continue
            fn = inst._globals.get(fn_name)
            if callable(fn):
                inst._call(fn, *args)

    def get_instance(self, obj):
        """Return the first ScriptInstance for a given object (legacy script), or None."""
        for inst in self._instances:
            if inst._obj is obj and inst._component is None:
                return inst
        return None

    def get_status(self, obj, component=None):
        """Runtime status of one script on an object (legacy field if
        `component` is None, otherwise that Script component).

        Returns "valid" while it compiled and is running, "invalid" after
        a runtime error, or None when no matching instance exists (e.g.
        the script is empty, disabled, or Play isn't running)."""
        for inst in self._instances:
            if inst._obj is obj and inst._component is component:
                return "valid" if inst._valid else "invalid"
        return None

    def get_instances(self, obj):
        """Return ALL ScriptInstances for a given object (legacy + components)."""
        return [i for i in self._instances if i._obj is obj]


# ─── Safe builtins ────────────────────────────────────────────────────────────

def _safe_builtins():
    """Return a restricted __builtins__ dict safe for script execution."""
    safe = [
        "abs", "all", "any", "bool", "chr", "dict", "divmod",
        "enumerate", "filter", "float", "format", "frozenset",
        "getattr", "hasattr", "hash", "hex", "id", "int",
        "isinstance", "issubclass", "iter", "len", "list",
        "map", "max", "min", "next", "oct", "ord", "pow",
        "print", "range", "repr", "reversed", "round",
        "set", "setattr", "slice", "sorted", "str", "sum",
        "tuple", "type", "zip", "True", "False", "None",
        "Exception", "ValueError", "TypeError", "KeyError",
        "IndexError", "AttributeError", "StopIteration",
    ]
    import builtins
    return {k: getattr(builtins, k) for k in safe if hasattr(builtins, k)}
