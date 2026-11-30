# web3d — a 3D engine that runs Python in the browser

A starter 3D game engine for the browser. Game logic is written in **Python**
and runs inside **Pyodide** (CPython on WebAssembly); **three.js** renders the
scene. There is nothing to install and no server needed — you just open
`index.html` (an internet connection is required for the CDN libraries on
first load).

```
web3d/
├─ index.html            ← run this (regenerated from the sources below)
├─ index.template.html   ← page shell; Python embedded at <!-- PY-BLOCKS -->
├─ build.py              ← regenerates index.html from py/ + boot.py
├─ engine.js             ← three.js renderer, input, audio/storage/net bridge
├─ style.css
├─ selfcheck.py          ← headless test: boots engine + demo, steps frames
├─ boot.py               ← last block: builds the World, starts all scripts
└─ py/
   ├─ engine.py          ← engine core (World3D, GameObject3D, physics, input)
   ├─ scripting.py       ← sandboxed object scripts (hooks + proxies)
   ├─ input_actions.py   ← default action bindings (WASD / space / shift)
   └─ game.py            ← the demo: player, gems, obstacles, camera
```

## Run it

1. `python build.py` — after editing any `py/*.py`, re-embed the Python.
2. Open `index.html` in Chrome/Edge/Firefox (Pyodide + three.js load from CDN).
3. Click the canvas to lock the mouse, then play:
   - `W A S D` / arrow keys move · `Space` jump · `Shift` sprint · mouse look
   - collect the gold spheres; the best score persists via `localStorage`.

### Build your own world — no terminal needed

Hit **Ctrl+E** (or the **Edit** button, top-right). A panel opens showing every
Python block (engine.py, scripting.py, input_actions.py, game.py, boot.py).
Type in any block and press **Apply & Play** — the engine recompiles and
restarts *in place*, no page reload, no `build.py`. Edits are saved to
`localStorage` and survive refresh.

- **"Starter: empty world"** replaces `game.py` with a minimal buildable
  template (ground + player + camera) to fork from.
- **"Reset this block"** restores the shipped demo for that block.
- Script changes that crash go the on-screen error box; fix and Apply again.

Your world lives in `game.py` → `build(eng)`. Writing `build(eng)` is how you
are an engine user: create meshes, registers templates, spawn the player,
attach scripts, tweak `gravity`. For the full Python API, see below and the
editor's own inline examples (open `game.py` in the panel).

## How it works

Each `.py` file is a `<script type="text/plain">` block in `index.html`.
`engine.js` concatenates them in order and runs them in **one shared Python
namespace**, so `engine.py`, `scripting.py`, `game.py` and `boot.py` act as a
single module. `engine_boot()` builds the world and starts every object
script. Then the game loop is:

1. JS collects input (keys, mouse deltas, pointer-locked look, click raycast,
   scroll, gamepad) into a plain object.
2. `engine_frame(input, dt)` feeds it into the Python engine, runs one update
   tick (timers → tweens → spawners → parents → scripts → physics →
   collisions → network) and returns a render snapshot.
3. JS syncs a mesh cache to the snapshot (objects, camera yaw/pitch, HUD)
   and renders with three.js.

The bridge module (`registerJsModule("enginebridge", …)`) surfaces browser
capabilities to Python as an object called `BRIDGE`:
`console_log`, `audio_tone/play/stop_all`, `load/save` (localStorage),
`net_broadcast/net_poll` (BroadcastChannel across browser tabs).

## Python API (per-object scripts)

An object gets a `ScriptInstance` when its `script` field is non-empty.
Scripts are sandboxed: only whitelisted attributes of `self` are visible
(`x y z rx ry rz sx sy sz`, `name mesh radius height size_*`, `color alpha
visible collidable pitch`, `props`).

Globals injected into every script:
`self`, `world`, `input`, `game`, `save`, `time`, `audio`, `network`,
`engine`, `prop`, `spawn`, `destroy`, `emit`, `tween`, `after`, `every`,
`cancel_timer`, `ui_set`, `math`, `random`, `Vector3`/`vec`.

Lifecycle hooks:
`on_start()` · `on_update(dt)` · `on_keydown(key)` / `on_key_up(key)` ·
`on_click(button)` · `on_collision_enter/stay/exit(other)` ·
`on_trigger_enter/stay/exit(other)` · `on_spawned(copy)` · `on_<event>(…)`
(via `emit`).

| Concept (2D engine)          | web3d equivalent                              |
| ---------------------------- | --------------------------------------------- |
| `world.add_rect/…`           | `world.add_box/sphere/plane/cylinder/cone/capsule` |
| scene objects                | `GameObject3D` (mesh + components)            |
| `world.define_template`+spawn | `define_template(name, builder_fn)` + `spawn(name, x, y, z)` |
| `collidable`/trigger         | `collidable` flag (+ optional `Collider` component) |
| physics moves                | `PhysicsBody` (velocity, gravity_scale, bounce, drag, freeze_y) |
| `input.key / action_axis`    | same, plus `input.action(name)`, `mouse_dx/dy`, `mouse_x/y` (0..1) |
| `game` / `save`              | `game` (in-memory dict) / `save` (localStorage) |
| `props` per object           | `self.props["name"]`, `prop("name", default, "float", "Label")` |
| `load`, `build`              | `boot.py` → `engine_boot()` → `build(eng)` and `start_scripts()` |
| components `Spawner`, `AudioSource`, `Tag`, `Light` | present (Light → future renderer hook) |
| networking (remote)          | `network.rpc/broadcast` over BroadcastChannel (same-browser tabs) |
| `EngineSnapshot`             | `engine.snapshot()` consumed by `engine.js`   |

Input actions are defined in `input_actions.py`; `input.action("jump")` maps
to any of its bindings.

## Deliberate limits (v0)

- No asset importer — meshes are built-in shapes; `audio_play` is a stub
  (audio `tone` works).
- Physics is lightweight AABB separation, not rigid-body resolve (no
  rotation-driven physics, no per-axis collision response control).
- `Light` components exist but the renderer uses a fixed sun + ambient.
- Networking demo is same-browser multi-tab only (no remote server protocol).
- Pointer lock + one canvas = no touch controls yet.
- JS is written for modern Chrome/Edge/Firefox. No Node toolchain required.

## Extend it

- Edit `py/game.py` (set up world in `build`, or write scene scripts). Re-run
  `python build.py` and refresh the page.
- Add new object types by giving `GameObject3D` extra fields and handling
  their geometry in `geometryFor()` in `engine.js`.
- `.py` sources are the source of truth; `index.template.html` is only a shell
  regenerated by `build.py`.

Run `python selfcheck.py` after changes to verify the Python core still boots
and steps frames headlessly.