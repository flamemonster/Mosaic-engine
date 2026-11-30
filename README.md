# Mosaic engine
A 2D game engine


# Engine Scripting Guide

Everything you can do from a script attached to an object, a component, or a World Script.
Copy this file to your Drive / Notes if you want — it's the full reference, written from the actual engine code.

---

## 1. How scripts work

Every object can carry a Python script. When you press **Play** the engine:

1. **Compiles** the script (a sandboxed `exec()` — your global variables, `import math`, etc. all work).
2. Runs **`on_start()`** once.
3. Calls **`on_update(dt)`** every frame with the time since the last frame in seconds.
4. Fires the other `on_*` hooks when events happen (keys, clicks, collisions, triggers, own `emit`s).

If a script throws an error the engine logs it and **disables just that script** until you fix it and press Play again — one broken script never takes down the whole game.

There are three kinds of script, all written the same way:

| Kind | Attached to | `self` is | You also get |
|---|---|---|---|
| **Object script** | any object (Part, Sprite, Group, UI) | that object | `component = None` |
| **Component script** | a built-in component (e.g. Collider) | the object you're attached to | `component` — the component you live on |
| **World script** | the whole scene | a slim proxy: only `self.props` | everything else, plus a scene-wide point of view |

---

## 2. Lifecycle & event hooks

Define any of these at the top level of your script. `dt` is seconds, `key` is a key *name* string (see §6), `button` is the mouse button number (1 = left, 2 = middle, 3 = right).

| Hook | When it fires | Signature |
|---|---|---|
| `on_start` | once when Play begins | `on_start()` |
| `on_update` | every frame | `on_update(dt)` |
| `on_keydown` | a key first goes down | `on_keydown(key)` |
| `on_key_up` | a key comes back up | `on_key_up(key)` |
| `on_click` | mouse released over **this own object/button** after pressing on it | `on_click(button)` |
| `on_mouse_down` / `on_mouse_up` | mouse pressed / released while over this object | `on_mouse_down(button)` |
| `on_global_click` | mouse pressed **anywhere** on the canvas (even empty space / UI) | `on_global_click(button, x, y)` |
| `on_global_click_up` | same, on release | `on_global_click_up(button, x, y)` |
| `on_collision_enter` / `_stay` / `_exit` | first frame two solid colliders touch / each frame while touching / first frame after parting | `on_collision_enter(other, side)` |
| `on_trigger_enter` / `_stay` / `_exit` | like collision, but only when one side has **Is Trigger** on (zones, pressure plates) | `on_trigger_enter(other, side)` |
| `on_spawned` | a **Spawner** component creates a new copy | `on_spawned(copy)` |
| `on_<event>` | a script calls `emit("<event>", *args)` | `on_<event>(*args)` |
| `on_panel_close` | a `closeable` UIPanel is closed | `on_panel_close(name)` |
| `on_network_client_joined` / `_left` | a client connects / disconnects (host) | `on_network_client_joined(client_id)` |
| `on_network_disconnected` | this machine lost the connection | `on_network_disconnected()`) |

UI callbacks are covered in §12 and expect exact argument counts — see their signatures there.

---

## 3. Globals cheat sheet

Inside any script these are always available (no imports needed):

| Global | What it is |
|---|---|
| `self` | your object (read/write its position, color, velocity, …) — see §4 |
| `world` | the whole scene: find objects, camera, raycasts, scene switching — see §5 |
| `input` | keyboard / mouse / gamepad / actions — see §6 |
| `component` | the component hosting a component script (or `None`) — see §7 |
| `prop(name, default, type, label)` | declare an editable custom property — see §9 |
| `game` | in-memory blackboard shared by ALL scripts, resets each Play |
| `save` | persistent storage that survives closing the game |
| `time` | elapsed / frame / delta / scale (global timescale, pause & slow-mo) |
| `audio` | one-shot sounds + background music |
| `network` | multiplayer host/client + RPCs |
| `spawn(name, x, y, **kw)` | clone a scene object at runtime |
| `destroy(target)` | remove an object (defaults to `self`) |
| `emit(event, *args)` | broadcast a message to every `on_<event>` handler |
| `tween(target, prop, end, dur, …)` / `tween_cancel` | animate any numeric property |
| `after(sec, fn)` / `every(sec, fn)` | run a function once / repeatedly later |
| `timer_result(handle)` | the last value a timer's function returned |
| `wait(sec)` / `start_sequence(gen)` / `cancel_sequence(h)` | timed sequences ("coroutines") |
| `Vector2(x, y)` / `vec(x, y)` | 2D vector (see §14) |
| `StateMachine` | tiny state machine class (see §14) |
| `BehaviorTree` | reusable AI conditions, actions, sequences and selectors (see §14) |
| `CutsceneTimeline` | schedule timed story cues and skip the remaining cues (see §14) |
| `ObjectPool` | reusable-object pool class (see §14) |
| `math`, `random`, `pygame` | the Python modules — `math` also has `noise(x, y, seed, salt)`, `fbm(x, y, …)`, `ridged(x, y, …)` for procedural generation (deterministic, no imports needed) |

**Print to the console** with `print(...)` — seen in the log pane while playing.

---

## 4. `self` — the object your script is attached to

### 4.1 Read/write properties

Position, size and look (all object types):

| Property | Type | Example |
|---|---|---|
| `x`, `y` | float px | `self.x += 100 * dt` |
| `width`, `height` | float px | `self.width = 64` |
| `color` | `(r, g, b)` | `self.color = (255, 80, 40)` |
| `rotation` | degrees | `self.rotation = 45` |
| `visible` | bool | `self.visible = False` |
| `z_index` | int | `self.z_index = 5` |
| `y_sorted` | bool — at equal `z_index`, draw by feet (bottom edge) for top-down depth | `self.y_sorted = True` |
| `center_x`, `center_y` | float (settable — repositions you) | `self.center_x = 400` |
| `velocity_x`, `velocity_y` | px/sec (only moves you if `physics_enabled`) | `self.velocity_y = -400` |
| `physics_enabled`, `collidable` | bool | `self.physics_enabled = False` |

UI extras: `text`, `font_size`, `font_name`, `align`, `text_color`, `bg_color`, `border_radius`, `border_width`, `alpha`, `anchor_x`, `anchor_y`, `parent_panel`.

Button: `hover_color`, `press_color`, `on_click_fn` · Bar/Slider: `value`, `max_value`, `min_value`, `step`, `show_text`, `direction`, `on_change_fn` · Image: `image_path`, `scale_mode`, `tint` · Panel: `title`, `title_color`, `draggable`, `closeable`, `padding`, `gap`, `layout`, `clip_children`, `show_shadow` · Input: `input_type`, `placeholder`, `max_length`, `focus_color`, `on_submit_fn`, and the safe-read `numeric_value` (float, `0.0` if not a number).

Tilemap: `tileset_path`, `streaming`, `chunk_size`, `stream_radius`, `tile_collision` (writable); `columns`, `rows`, `tile_size`, `origin_col`, `origin_row` are read-only — resize with `self.resize_grid(cols, rows)`. With streaming enabled, `get_tile`/`set_tile`/`set_solid`/`is_solid` use world tile coordinates (the origin recenters as you move).

Read-only: `name`, `object_type`, `children` (list of child names), `props`.

> Not accessible from scripts: `script`, `components`, `id`, `shape`, `locked`. Use components via `get_component()` (§7), custom state via `props` (§9).

### 4.2 Methods

| Method | Does |
|---|---|
| `set_position(x, y)` | move top-left corner to `(x, y)` |
| `set_center(cx, cy)` | position so the center lands there |
| `move_by(dx, dy)` | translate |
| `face_toward(tx, ty)` | set `rotation` to aim at a point (from your center) |
| `move_toward(tx, ty, distance)` | step at most `distance` px toward a point |
| `has_tag(tag)` | is this object tagged (Tag component)? |
| `is_touching(name)` | overlapping the object named `name` (solid only) |
| `is_touching_type(t)` | overlapping any object of type `t` (`"Part"`, …) |
| `get_touching()` | currently overlapping object **names** (list of str) |
| `get_component("Type")` | the component or `None` — see §7 |
| `get_children()` | your child objects as proxies you can read/write |
| `shake(intensity=8, duration=None)` | on a camera only |
| `set_zoom(zoom, instant=False)` | on a camera only |
| `move_actor(dx, dy)` | slide by `(dx, dy)` px, stopping at solid tiles and solid colliders (moves one axis at a time so you slide along walls) |
| `get_tile(col, row, layer=0)` / `set_tile(col, row, id, layer=0)` / `resize_grid(c, r)` | tilemap editing |
| `set_solid(col, row, solid)` / `is_solid(col, row)` / `stream()` | tilemap collision & streaming (world tile coords) |
| `self.props` | dict-like custom properties — see §9 |

**Sprite animation** — `self.animator`:
`play(name)`, `play_from(name, frame, loop=None)`, `stop()`, `resume()`, `set_frame(f)`, `set_flip(h=False, v=False)`, `has_clip(name)`; read-only `current_clip`, `frame`, `is_playing`, `finished`, `clip_names`. (Only Sprites have an animator.)

Animation state transitions can be registered with `add_transition(trigger, target_clip, from_clip="*")`, then run with `trigger(name)`. Frame events are added with `add_event(clip, frame, name)` and handled on the sprite with `on_animation_event(clip_name, frame, event_name)`.

```python
def on_start():
    self.animator.add_transition("move", "Run", from_clip="Idle")
    self.animator.add_transition("stop", "Idle", from_clip="Run")
    self.animator.add_event("Run", 2, "footstep")

def on_update(dt):
    self.animator.trigger("move" if input.key("right") else "stop")

def on_animation_event(clip_name, frame, event_name):
    if event_name == "footstep":
        audio.play("sounds/step.wav", volume=0.4)
```

---

## 5. `world` — everything outside your object

### 5.1 Finding objects

| Call | Returns |
|---|---|
| `world.find("Player")` | proxy for the exact-named object, or `None` |
| `world.find_all(object_type=None)` | list of all objects (filter: `"Part"`, `"Sprite"`, `"UIButton"`, …) |
| `world.find_all_by_name("Enemy_")` | every object whose **name starts with** the prefix |
| `world.find_by_tag("boss")` | every object with a Tag component containing `boss` |
| `world.find_nearest(x, y, object_type=None, name=None, exclude=None)` | closest object **by center** |
| `world.objects` | same as `find_all()` |

### 5.2 Creating / attaching objects at runtime

| Call | Does |
|---|---|
| `world.create_part(x, y, width, height, name, color=None, shape="rectangle", **overrides)` | brand-new Part, scripts already running |
| `world.create_sprite(x, y, width, height, name, image_path="", color=None, **overrides)` | brand-new Sprite |
| `world.create_label(x, y, width, height, name, text, font_size=20, text_color, align="left")` | brand-new UILabel |
| `spawn("TemplateName", x, y, **overrides)` | clone an existing scene object (its Group children and attached UI come along) |
| `world.attach_ui("HealthText", "Boss", anchor="above", offset_x=0, offset_y=-8)` | make a UI object track a world object |
| `world.add_health_bar_for("Boss", width=60, height=8, offset_y=-10)` | green UIBar above an object |
| `world.add_dialogue_box_for("NPC", width=220, height=90, text="Hi!")` | UIPanel + UILabel above an object (starts hidden — set `.visible = True`) |
| `world.attach_to_panel(child_name, panel_name)` / `world.detach_from_panel(child)` | parent/unparent a UI object |

`spawn()` / `create_*` **fire the new object's `on_start()`** immediately.

### 5.3 Scene & game control

| Call | Does |
|---|---|
| `world.restart()` | reload the current scene from scratch (like Stop then Play) |
| `world.quit()` | exit Play mode / quit the exported exe |
| `world.load_scene("Level2", loading_time=0.0, data=anything)` | switch to another **saved** project at runtime |
| `world.scene_data` | whatever the previous scene passed via `data=` (read it in `on_start`) |

Scene properties you can set:
- `world.gravity = 400` — vertical gravity (px/s²; `0` = no vertical pull)
- `world.gravity_x = -400` or `world.set_gravity(x, y)` — set horizontal or two-axis gravity; `world.gravity_vector` reads/writes `(x, y)` acceleration
- `world.loading_text = "Loading…"`, `world.loading_bg = (10, 10, 20)` — loading screen overrides
- `world.input_locked = True` — cutscene flag *you* must check in your player script (`if not world.input_locked:`)
- `world.letterbox_enabled = True`, `world.letterbox_ratio = 0.12`, or `world.set_letterbox(True, 0.12)` — cinematic bars

### 5.4 Localization

Translations belong to the project and are saved with it. Add language tables in a world script's `on_start()`, bind labels or buttons by name, and switch the active language at runtime:

```python
def on_start():
    world.add_translation("en", "menu.play", "Play")
    world.add_translation("es", "menu.play", "Jugar")
    world.localize_ui("Play Button", "menu.play")

def on_button_click(name):
    if name == "Spanish":
        world.set_language("es")
```

`world.translate("greeting", default="Hello, {name}", name="Alex")` returns translated text or the fallback, with optional `{placeholder}` formatting. `world.language` reads or changes the current language. `world.localize_ui(name, key, default=None)` binds UILabels and UIButtons; their text updates automatically when the language changes. You can also bind an explicit fallback with `default=`. See the **Localization Demo** project for a complete example.

### 5.5 Raycasting

```
hit = world.raycast(x, y, dx, dy, max_distance=1000, exclude=None, layer=None, mask=None)
if hit[0]:                  # hit = (object_proxy, hit_x, hit_y, distance)
    print("I see", hit[0].name, "at distance", hit[3])
```

Only collidable, visible objects are tested, plus solid tiles of any tilemap with **Tile Collision** on. `exclude` is usually `self`. Outside Play returns `(None, None, None, None)`.

### 5.6 Tile queries

```
if world.blocked(px, py):        # point inside a solid tile (collision-enabled tilemaps)
    ...
```

Tilemap methods (`set_solid`, `is_solid`, `stream`) are on the tilemap object itself — see §4.2.

### 5.7 Navigation and NPC agents

The engine includes grid-based A* over solid object colliders and collision-enabled tilemaps. Paths and positions use world pixels. Trigger colliders do not block navigation. Agents leave an 8-pixel gap around solid geometry by default; set `clearance=0` for paths that should run right up to an obstacle.

```
path = world.find_path(self.center_x, self.center_y, 500, 260,
                       cell_size=32, actor=self)
if path:
    print("waypoints:", len(path))

if world.has_line_of_sight(self.center_x, self.center_y,
                           player.center_x, player.center_y, ignore=self):
    print("player is visible")
```

For a reusable path follower, create an agent once and update it each frame:

```
def on_start():
    global ai
    ai = world.create_navigation_agent(self, speed=90, cell_size=32)
    ai.set_patrol([(160, 160), (420, 160), (420, 320), (160, 320)])

def on_update(dt):
    ai.update(dt)
```

Agents also support `ai.set_destination(x, y)`, `ai.chase(target, max_distance=300)`, `ai.stop()`, and the read-only `ai.is_moving` / `ai.has_path` flags. Chase pauses when the target leaves range or line of sight; moving obstacles are included when the agent replans. The existing `StateMachine` global can coordinate higher-level states such as patrol, alert, chase, and attack.

### 5.8 `world.camera`

| Control | Example |
|---|---|
| Pan | `world.camera.x = 300`; `world.camera.set_position(0, 0); move_by(10, 0)` |
| Zoom (smooth) | `world.camera.set_zoom(2.0)` / `set_zoom(2.0, instant=True)` |
| Zoom (sticky, wheel-friendly) | `world.camera.zoom = max(0.2, min(5.0, world.camera.zoom + input.scroll_y * 0.1))` |
| Follow | `world.camera.follow_target = "Player"`; `follow_speed = 5.0` (0 = snap), `follow_offset_x/y` |
| Deadzone | `world.camera.deadzone_w = 40`, `deadzone_h = 40` |
| Bounds | `bounds_enabled=True`, `bounds_x`, `bounds_y`, `bounds_w`, `bounds_h` |
| Shake | `world.camera.shake(intensity=8, duration=0.4)`; also direct `shake_intensity` / `shake_decay` |

---

## 6. `input` — keyboard, mouse, gamepad, actions

### 6.1 Keyboard

| Call | Meaning |
|---|---|
| `input.key("left")` | held down this frame (smooth movement) |
| `input.pressed("space")` | only the **first** frame it went down (jumps, one-shots) |
| `input.released("space")` | only the **first** frame it came back up |

Key names: `"left" "right" "up" "down" "space" "shift" "ctrl" "enter" "escape"`, letters (`"w" "a" "s" "d" "q" "e" "r" "f"`…), digits, and **any pygame key name** (`"k"`, `"lshift"`, `"kp_enter"`…). Case-insensitive.

### 6.2 Mouse

| Call | Space |
|---|---|
| `input.mouse_button(1)` | is button held (1=left, 2=middle, 3=right) |
| `input.mouse_x` / `mouse_y` | **canvas** space — same coords as `self.x` & UI positions |
| `input.mouse_world_x` / `mouse_world_y` | **world** space (lines up with your objects under the cursor, camera accounted for) |
| `input.mouse_world_pos()` | `(x, y)` tuple in world space |
| `input.mouse_screen_x` / `mouse_screen_y` | raw OS window pixels (usually not what you want) |
| `input.scroll_x` / `scroll_y` | wheel delta this frame (0 if none) |

Aiming example:

```python
def on_update(dt):
    dx = input.mouse_world_x - self.x
    dy = input.mouse_world_y - self.y
    self.rotation = math.degrees(math.atan2(dy, dx))
```

### 6.3 Gamepad / controller

| Call | Meaning |
|---|---|
| `input.gamepad_connected` | any controller plugged in |
| `input.gamepad_button(0)` | button `n` held (Xbox: 0=A, 1=B, 2=X, 3=Y, 9=start…) |
| `input.gamepad_button_pressed(0)` / `_released` | edge triggers |
| `input.gamepad_axis(0)` / `(1)` | left stick x / y analog −1..1 |
| `input.gamepad_stick(stick_index=0, dead_zone=0.15)` | `(x, y)` pair, dead-zone removed & rescaled |
| `input.gamepad_hat()` | `(x, y)` of −1/0/1 (D-pad): `(0, -1)` = down, `(1, 0)` = right |

Every gamepad call takes an optional `index` for the controller (default 0; add `index=1` per extra pad).

### 6.4 Input actions (rebindable, F10)

One **action** can be bound to a key and/or mouse button and/or gamepad button/axis at once, and players can rebind it without touching your code:

```python
def on_update(dt):
    if input.action("jump") and self.velocity_y == 0:
        self.velocity_y = -400
    if input.action_pressed("jump"):    # edge, like a jump buffer
        ...
    if input.action_released("jump"):
        ...
    self.x += input.action_axis("move_left", "move_right") * 300 * dt
```

`action_axis(neg, pos)` returns −1.0 / 0.0 / 1.0 so one line drives left-right movement for keyboard *and* gamepad across every player's layout.

---

## 7. Components

Get one with `self.get_component("Type")` — returns `None` if not attached. Special wrappers for Spawner / Particles / RigAnimator; every other component is the raw object (all fields read/write).

| `"Type"` | What you get |
|---|---|
| `"Collider"` | `is_trigger`, `offset_x/y`, `col_width/col_height` (0 = auto), `layer` (`"all"` or named), `mask`, surface `friction` and `bounce` |
| `"PhysicsBody"` | signed `gravity_scale` (0 = float, -1 = reverse gravity), `mass` (heavier bodies move less when hit), `bounce` (0–1 restitution), `friction` (0 = slippery, 1 = high grip), `drag` (air damping), `freeze_x`, `freeze_y`, `enabled` |
| `"Tag"` | `tag`, `tag2`, `tag3` |
| `"AudioSource"` | `audio_path`, `volume`, `loop`, `play_on_start`, `spatial`, `max_dist`; `.play()` / `.stop()` |
| `"Light"` | `radius`, `color`, `intensity`, `flicker` |
| `"Spawner"` | **SpawnerProxy** — see below |
| `"Particles"` | **ParticlesProxy** — see below |
| `"RigAnimator"` | **RigAnimatorProxy** — see below |
| `"Networked"` | `owner_id`, `sync_transform`, `smoothing` |
| `"Script"` | `name`, `enabled`, `script` |
| `"Behavior"` | `behavior_name` — name of a shared asset in the Explorer's **Behaviors** section |

Examples:

```python
self.get_component("PhysicsBody").gravity_scale = 0        # float in place
body = self.get_component("PhysicsBody")
body.mass = 3.0          # heavier than a body with mass 1
body.friction = 0.7      # reduce sideways sliding while touching a surface
# World Script or object script: acceleration toward the left
world.set_gravity(-500, 0)
self.get_component("Collider").is_trigger = True           # make a zone
self.get_component("AudioSource").play()
```

### Reusable behavior assets

Click **+ Add** in the Explorer's **Behaviors** section to create an asset and
edit it in the built-in Script Editor. Then add a **Behavior** component to
objects and set its **Behavior Asset** field to the asset's name. Assets are
saved inside the project. Each attachment gets its own script state and can
declare per-object settings with `prop()`. Editing the asset while Play is
running hot-reloads every attached object. The green dot in the Behaviors
section enables or disables that asset everywhere it is attached.

```python
# Reusable behavior asset named "Spin"
speed = prop("spin_speed", 60.0, "float", "Spin Speed (deg/s)")

def on_update(dt):
    self.rotation = (self.rotation + speed * dt) % 360
```

Set each object's `spin_speed` in its Script Properties to configure it
without making another copy of the behavior script. The **Reusable Behaviors
Demo** project in `projects/` shows the same asset attached to three objects.

**Spawner** (`SpawnerProxy`): read/write `enabled`, `template_name`, `interval`, `offset_x/y`, `max_count`, `auto_destroy_x`; read-only `spawned_count`. Methods `spawn_now()` (returns the new object), `reset()`.

```python
if input.pressed("e"):
    self.get_component("Spawner").spawn_now()
```

**Particles** (`ParticlesProxy`): read/write `emit_rate`, `max_particles`, `lifetime`, `start_size`, `end_size`, `speed`, `spread_deg`, `direction_deg`, `gravity_scale`, `enabled`. Methods `play()`, `stop()`, `clear()`, `burst(count)` (instant puff, ignores the rate).

```python
def on_click(button):
    self.get_component("Particles").burst(20)
```

**RigAnimator**: `play(name, restart=True)`, `stop()`, `resume()`, `has_clip`; read-only `current_clip`, `is_playing`, `clip_names`; read/write `speed`.

**Component scripts** also get a `component` global for the component they live on: `component.name` (read-only), `component.enabled` (read/write).

> Tip: `emit_rate` (not `rate`), `gravity_scale`, and no one-way-collider flag — those are the names to remember.

---

## 8. Timers, tweens, sequences

| Call | Meaning |
|---|---|
| `after(1.5, fn)` | call `fn()` once, 1.5 s from now — returns a `handle` |
| `every(0.2, fn, times=5)` | call `fn()` every 0.2 s, 5 times (`times=0` = forever) — returns a handle |
| `cancel_timer(handle)` | stop an `after`/`every` |
| `timer_result(handle)` | the last value `fn()` returned (`None` until it fires once) |
| `tween(self, "x", end=600, duration=2, easing="ease_out")` | animate a numeric property |
| `tween_cancel(self, "x")` | stop a tween (cancel all for the object if `prop` omitted) |

`tween` resolves a string property name, so you can tween `"x"`, `"y"`, `"rotation"`, `"alpha"`, `"width"`, or any registered `prop()`. `easing` options include `"linear"`, `"ease_in"`, `"ease_out"`, `"ease_in_out"`, `"bounce"`, `"elastic"`.

**Sequences read top-to-bottom** instead of nesting timers:

```python
def boss_pattern():
    yield wait(1.0)            # telegraph
    self.color = (255, 0, 0)
    yield wait(0.25)           # wind-up
    fire_salvo()

def on_start():
    start_sequence(boss_pattern())
```

`cancel_sequence(handler)` stops one early. Timers and tweens respect `time.scale` (slow-mo slows them, pause stops them).

---

## 9. Custom properties, shared state, saves

### `prop()` — editable values on one object

```python
def on_start():
    hp = prop("hp", 100, "int", "Health")   # (name, default, type, label)
    prop("speed", 200.0, "float")
    prop("invincible", False, "bool")
    prop("glow", (255, 200, 80), "color")
```

Types: `"auto"` (inferred from the default), or explicit `"int"`, `"float"`, `"bool"`, `"str"`, `"color"` (an `(r, g, b)` tuple). Bools get a toggle and colors a swatch+HSV picker in the editor; anything else edits as text. `prop()` returns the current value and shows the property in the Properties panel — where you can edit it *before* ever pressing Play. Read/write it from any script:

```python
other = world.find("Enemy")
other.props["hp"] -= 10
print(other.props["hp"])
if "hp" in other.props: ...
other.props.get("ammo", 0)
```

### `game` — shared, resets every Play

`game.set("score", 0)`, `game.increment("score", 10)`, `game.get("wave", 1)`, `game.has("game_over")`, `game.delete("k")`, `game.clear()`, `game.keys()`.

Any script can read it (player dies → HUD updates itself → enemy spawner scales), and it survives scene switches.

### `save` — permanent, across sessions and builds

Same API: `save.set("best", 1400)`, `save.get("best", 0)`, `save.increment("coins", 25)`, plus `save.has/delete/clear`. Use `save.set_slot("profile2")`, `save.current_slot()`, and `save.list_slots()` for separate profiles. Values are stored to the `saves/` folder automatically.

Save files carry a schema version. Older plain JSON saves load as version `0`.
When an update changes the data shape, add one function per new version and
run migrations during startup:

```python
def move_coins_to_gems(data):
    data["gems"] = data.pop("coins", 0)

def on_start():
    save.set_slot("player1")
    if save.get_version() < 1:
        ok = save.migrate(1, {1: move_coins_to_gems})
        if not ok:
            print("Save migration failed")
```

For a later format change, add `2: migrate_v2` to the map and call
`save.migrate(2, {...})`. Migrations run in order, receive a copy of the
save dictionary, and commit only if every step succeeds. `save.get_version()`
reads the version, while `save.set_version(n)` marks a compatible save as
already using version `n`.

---

## 10. Audio & time

```python
audio.play("sounds/jump.wav", volume=0.5, fade_in=0.1)
audio.stop_all(fade_out=0.25)                 # fade out all SFX
audio.set_music("sounds/theme.ogg", loop=True, volume=0.8, fade_in=1.0)
audio.crossfade_music("sounds/calm.ogg", duration=2.0, volume=0.7)
audio.fade_music(1.5)                         # fade music out
audio.set_music_volume(0.5)                   # music master volume
audio.set_sfx_volume(0.8)                     # sound-effects master volume
audio.stop_music()                            # stop immediately
```

`crossfade_music` overlaps the new track with the old one during the fade.
Music is loaded into memory like sound effects, so keep long tracks compressed
and reasonably sized.

Global time:

```python
time.elapsed, time.frame, time.delta          # seconds / frame count / last dt
time.scale = 0.0                              # pause EVERYTHING (scripts, physics, tweens, timers)
time.scale = 0.5                              # slow-mo
```

---

## 11. Networking (host-authoritative multiplayer)

```python
# host side
network.host()                                # :7777
# client side — discover a LAN game or connect directly
network.auto_connect(timeout=1.5)             # discover + connect
network.connect("192.168.1.20", timeout=5.0)
```

Status: `network.role` (`"offline"|"host"|"client"`), `is_host`, `is_client`, `is_connected`, `client_count`, `local_id` (0 = host), `client_ids()`.

Messaging:
- `network.rpc("player_scored", 100)` — calls `on_player_scored(points)` on every machine (incl. yours). `target="host"` to route one-way.
- `network.spawn("Bullet", x, y)` / `network.despawn(obj)` — host only, replicates to clients.
- Declare a prop with `prop(..., networked=True)`; writing it broadcasts automatically.
- Hooks: `on_network_client_joined(client_id)`, `on_network_client_left(client_id)`, `on_network_disconnected()`.

**Host-authoritative**: clients usually send input (via `rpc`) and let the host move objects; anything spread by `Networked` components is smoothed client-side.

---

## 12. UI scripting

UI objects are just objects with a script — same globals, same `on_start/on_update`. Find them with `world.find("Button1")` and read/write all the properties from §4.

### UI callbacks

| Component | Own script | Global (rebindable) |
|---|---|---|
| **UIButton** | `on_click(button)` — button arg is the mouse button | `on_button_click(name)` (`on_click_fn`) |
| **UISlider** | — | `on_slider_change(name, value)` (`on_change_fn`) |
| **UIInput** | `on_change(value)`, `on_submit(value)` — value = current text | `on_input_change(name, value)` every keystroke, `on_input_submit(name, value)` on Enter |
| **UICheckbox** | `on_change(value)` | `on_checkbox_change(name, value)` |
| **UIDropdown** | `on_change(value)` | `on_dropdown_change(name, value)` |
| **UIPanel** | — | `on_panel_close(name)` when closed |
| **UIBar** | read `value` / `max_value` | — |

### Input boxes

```python
def on_input_submit(name, value):
    print(f"{name} says:", value)          # exactly two args

def on_start():
    inp = world.find("PlayerName")
    inp.placeholder = "Enter your name"
    inp.text_color = (0, 200, 255)
    inp.font_name = "Consolas"
    inp.font_size = 18
    if inp.numeric_value > 10: ...         # safe float of a number field
```

Layout help: `anchor_x`/`anchor_y` (`left/center/right` × `top/center/bottom`), `world.attach_ui(...)` to pin UI to a world object, `world.add_health_bar_for(...)` / `add_dialogue_box_for(...)` for instant HUD.

Checkboxes and dropdowns can be added from the UI toolbar or at runtime with `world.create_checkbox(...)` and `world.create_dropdown(...)`. Read or set checkbox `.value`; set dropdown `.options_text` to options separated by `|` (for example `"Easy | Normal | Hard"`) and read its selected `.value`.

---

## 13. Putting it together — 5 reusable patterns

**Walk-jump platformer body:**

```python
def on_update(dt):
    ax = input.action_axis("move_left", "move_right")
    self.velocity_x = ax * 250
    if input.pressed("jump") and self.velocity_y == 0:
        self.velocity_y = -420
```

**Bullet pool (ObjectPool):**

```python
BULLETS = None

def on_start():
    global BULLETS
    BULLETS = ObjectPool("BulletTemplate", size=12)

def on_update(dt):
    if input.pressed("space"):
        b = BULLETS.get(self.x, self.y)
        if b:
            b.color = (255, 220, 80)
            b.rotation = self.rotation
```

**Health bar synced to a prop:**

```python
def on_update(dt):
    bar = world.find("BossBar")
    bar.value = self.props.get("hp", 0)
    bar.visible = self.props.get("hp", 0) > 0
```

**Detached game-over broadcast:**

```python
# on the cat: 
def on_collision_enter(other, side):
    if other.has_tag("pizza"):
        game.increment("score", 10)
        destroy(other)
        emit("score_changed")

# on the HUD:
def on_score_changed():
    world.find("ScoreText").text = f"Score: {game.get('score', 0)}"
```

**Dialogue that pauses the game:**

```python
def on_start():
    prop("lines", ["Hi!", "How are you?"], "choice")

def on_global_click(button, x, y):
    box = world.find("Dialogue")
    if box.visible:
        box.visible = False
        time.scale = 1.0            # unpause the world part of the game
    else:
        box.visible = True
        time.scale = 0.0            # pause gameplay, dialogue keeps running
```

---

## 14. Handy libraries

**Vector2** (`vec` is an alias): `a + b`, `a - b`, `a * 5`, `.length()`, `.normalized()`, `.dot(v)`, `.distance_to(v)`, `.lerp(v, t)`, `.rotated(deg)`, `Vector2.zero`.

```python
dir = vec(input.mouse_world_x, input.mouse_world_y) - vec(self.x, self.y)
dir = dir.normalized()
self.velocity_x, self.velocity_y = dir.x * 300, dir.y * 300
```

**StateMachine:**

```python
sm = StateMachine("idle")                          # or Initial state later
sm.add("idle", on_update=idle_update)
sm.add("attack", on_enter=enter_attack, on_update=attack_update, on_exit=exit_attack)
def on_update(dt):
    sm.update(dt)
def on_keydown(key):
    if key == "space": sm.transition("attack")
```

**BehaviorTree:** conditions are checked each frame, so a higher priority
behavior such as chasing can interrupt a lower priority behavior such as
patrolling. Call `tree.update(dt)` from `on_update`:

```python
def can_see_player(dt):
    return world.has_line_of_sight(self.center_x, self.center_y,
                                   player.center_x, player.center_y, ignore=self)

def chase(dt):
    agent.chase(player)
    agent.update(dt)
    return BehaviorTree.RUNNING

tree = BehaviorTree(BehaviorTree.selector(
    BehaviorTree.sequence(
        BehaviorTree.condition(can_see_player),
        BehaviorTree.action(chase)),
    BehaviorTree.action(patrol)))

def on_update(dt):
    tree.update(dt)
```

An action returns `BehaviorTree.RUNNING` while it is working,
`BehaviorTree.SUCCESS` when it finishes, or `BehaviorTree.FAILURE` if it
cannot run. A Sequence requires each child to succeed; a Selector uses the
first child that succeeds or is still running.

**CutsceneTimeline:** schedule ordinary script functions at times in seconds.
This keeps the story beats in one small, readable list. Call `update(dt)` from
`on_update`; `skip()` fires all remaining cues, which is useful for a skip key.

```python
def show_line():
    world.find("DialogueText").text = "We should get moving."

def finish_scene():
    world.load_scene("Next Scene", loading_time=0.7)

def on_start():
    global scene
    scene = CutsceneTimeline()
    scene.at(0.0, show_line)
    scene.at(3.0, finish_scene)
    scene.start()

def on_update(dt):
    scene.update(dt)

def on_keydown(key):
    if key == "space":
        scene.skip()
```

The player's saved avatar can use clips from the Avatar Animation Editor in a
cutscene. `world.play_avatar_animation("Wave", loop=False)` plays a one-shot
gesture even while the player is standing still. Call
`world.stop_avatar_animation()` to return to the automatic Idle/Walk clips.

For branching dialogue, call `world.show_dialogue_choices(prompt, choices)`.
Choices can be simple labels or `(id, label)` pairs. The script receives
`on_dialogue_choice(button_name)` when the player clicks one:

```python
def offer_choice():
    world.show_dialogue_choices("Which way should we go?", [
        ("bridge", "Cross the bridge"),
        ("forest", "Take the forest path"),
    ])

def on_dialogue_choice(button_name):
    choice = world.get_dialogue_choice(button_name)
    world.hide_dialogue_choices()
    if choice == "bridge":
        world.load_scene("Bridge Scene")
    elif choice == "forest":
        world.load_scene("Forest Scene")
```

**Inventory:** create stack-based slots, then save the returned dictionary to
the persistent `save` store:

```python
def on_start():
    global bag
    save.set_slot("My Game")
    bag = Inventory.from_dict(save.get("inventory", {}))

def collect_gem():
    if bag.add("Gem", 1):
        save.set("inventory", bag.to_dict())
```

`bag.add()` and `bag.remove()` return True when the full amount fits or exists.
Use `bag.get_items()` for occupied slots, and `bag.count("Gem")` or
`bag.has("Key")` to check contents. Set `capacity` and `stack_limit` when you
create a new inventory.

**Random / math**: standard modules — `random.randint(0, 100)`, `math.sin(time.elapsed * 3)`, `pygame.K_LEFT` for constants.

---

## 15. Troubleshooting

| Symptom | Cause → fix |
|---|---|
| `TypeError: on_input_submit() takes 0 positional arguments but 2 were given` | UI callbacks are called with fixed args — match the signature in §12 |
| `AttributeError: Script cannot read/write attribute '…'` | name isn't in the safe allowlist — use a component/prop instead |
| `nearest.distance` → AttributeError | no `distance`; measure with `math.hypot(dx, dy)` |
| `face_toward(...)` → NameError | it's a method: `self.face_toward(x, y)` |
| `world.gravity = 0` seems ignored | set it in `on_start` (physics must be running) |
| Particles won't stop | use `get_component("Particles").stop()`, and check `emit_rate` spelling |
| Script disabled every Play | an error is logged in the console — the script stays off until fixed |
| `create_part` → NameError | it's on world: `world.create_part(...)` (module docstring is older than the code) |
