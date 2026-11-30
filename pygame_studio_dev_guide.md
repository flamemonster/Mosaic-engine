# Pygame Studio — Developer & Scripting Guide

A complete reference for building games in this engine: the Studio interface, every object type and component, the full scripting API, physics, animation, UI, prefabs, save data, and multiplayer networking.

This guide assumes no prior experience with the engine. If you know a little Python, you have everything you need.

## Table of Contents

1. How the Engine Is Put Together
2. The Studio Interface
3. GameObjects
4. Coordinates & the Game Canvas
5. Components
6. Scripting 101
7. The Script API Reference
8. Input
9. Physics & Collision
10. Animation
11. Tweening
12. Timers
13. Particles
14. The UI System
15. Tilemaps
16. Prefabs
17. Save Data, Game State & Projects/Scenes
18. Audio
19. Multiplayer Networking
20. Utility Classes: Vector2, StateMachine, ObjectPool
21. The Asset Library
22. Full Example: A Tiny Platformer Player
23. Common Pitfalls & Troubleshooting

---

## 1. How the Engine Is Put Together

There are two ways to run your game:

- **The Studio** (`engine.py`) — the editor. Build your scene, write scripts, and press Play to test it right there, with all the panels (Explorer, Properties, Console) still visible.
- **The Launcher** (`launcher.py`) — a standalone player. Lists every saved project as a clickable card and runs it full-screen, exactly like the compiled game your players would see — no editor UI at all.

Both share the exact same runtime: `world.py` (the scene graph), `physics.py`, `scripting.py` (the script sandbox), `renderer.py`, `tween.py`, `timers.py`, and `networking.py`. Anything you learn about scripting works identically in both.

The golden rule: everything you build (objects, scripts, components) is saved into a **Project** — a `.json` file. A Project can represent a whole game, or one level/scene of a bigger game (see §17).

---

## 2. The Studio Interface

```
┌─────────────────────────────────────────────┐
│              TOOLBAR (3 rows)                │
├───────────────────────────┬─────────────────┤
│                           │   EXPLORER      │
│       VIEWPORT             │   (object tree) │
│       (your game)          ├─────────────────┤
│                           │   PROPERTIES    │
│                           │   (selected obj)│
├───────────────────────────┴─────────────────┤
│              CONSOLE (Output log)            │
└─────────────────────────────────────────────┘
```

### Toolbar

The toolbar has three rows, so you never need to memorize a keyboard shortcut (though the shortcuts still work, if you prefer them):

- **Row 1** — Select/Move/Rotate/Resize tools, Add Part/Sprite/Tiles, Delete/Duplicate, Snap-to-grid, Assets, Anim(ation editor), Save/Load, and Play/Stop (pinned to the far right).
- **Row 2** — Add UI widgets: Button, Label, Bar, Image, Slider, Input, Panel.
- **Row 3** — Undo/Redo, Copy/Paste/Deselect, Group/Ungroup, Script (open the Script Editor for whatever's selected), Rig (Rig Editor), Paint (Tilemap Painter), Prefabs (browser), Input (rebindable Input Actions editor), Watch (live game/save panel during Play), AI (the docked AI Assistant), and Projects (save/load named projects, open the Project Manager).

### Viewport

This is your scene, drawn to scale. Left-click to select an object, drag to move it (with the Move tool), right-click for a context menu (Add Part/Sprite, Copy/Paste, Save as Prefab, add a Health Bar / Dialogue Box for the selected object). Scroll to zoom, middle-click-drag (or right-drag) to pan.

Everything is rendered onto a fixed-size canvas first (see §4) and then scaled to fit the viewport — so what you see here is exactly what players will see, just possibly a different size on screen.

### Explorer

A tree of every object in the scene, plus a **World Scripts** section at the top (scripts that aren't attached to any object — see §6). Drag a row onto another to re-parent it (see §3); drag a UI object onto a UIPanel to make it a child; drag a UI object onto a world object to attach it (health bars, name tags — see `world.attach_ui`).

**Rows start collapsed.** An object's components and its Script node are tucked away until you click its ▶ arrow, and expanding is a peek rather than a sticky setting: the moment you select a different object — or click empty space / press Esc to deselect, or press Stop, which deselects for you — the tree collapses back to fully closed. So the object list stays readable while you work, and nothing is left hanging open when you move on.

### Properties

Shows every field of the selected object — position, size, color, physics flags — and, once your script declares any (`prop(...)`), a **Script Properties** section for tuning custom values right in the editor, even before you press Play (and, cautiously, live while Play is running too — see §6.4).

### AI Assistant

The bottom-right dock has two tabs: **Properties** and **AI**. Click the **AI** tab (or press **F1**, or the Row-3 **AI** button) to open the assistant. It's a plain-language helper for the engine itself — ask it why something isn't working, how a feature behaves, or what a console error means.

It is **advisory**: it answers and explains. It never edits your scripts on its own. If its answer includes a Python snippet, you'll see a code block and two buttons: **Replace** overwrites the whole target script with that code, and **Add** appends it to the end. The assistant names the destination itself with a `TARGET:` line above the code — an `ObjectName/ScriptName`, a bare `ObjectName`, or `__world__/WorldScriptName` — chosen from your selection, an `@Name` mention, or the failing script it's explaining. So you never have to open the script first: the code is written straight into that script (the Script Editor only opens if you already had it open on the same script). If no target can be resolved it falls back to the open script, then the selected object. Nothing is ever inserted without that explicit click. **An answer may contain more than one `TARGET:` + code block** (e.g. "give the Bird a script and the Pipe a script"); one Replace or Add click routes **every** block to its own target (blocks sharing a target are joined, and untargeted blocks fall back to the open/selected script). The footer shows `Replace/Add all N scripts` when there's more than one.

The assistant keeps a short **rolling chat memory** (the last 10 question/answer pairs, per project session) so follow-up questions like "now make it jump higher" have what was already said; each question still re-loads a fresh snapshot of your scene, selection and console so it stays anchored to current state. The `Clear` button in the footer wipes that memory. In the answer, code blocks are shown as styled monospace blocks on a dark background so they read differently from the surrounding prose.

It can also **change the scene for you**: for requests like "add an enemy on the left" or "make the coins smaller and green", the answer includes an `ACTIONS:` block and an **Apply** button. Clicking Apply runs those actions against the live world — creating objects (`create`), editing their properties (`set`, on real attributes or custom props), and attaching scripts (`add_script`) — and logs each result to the Output console. Actions use only literal values (numbers, strings, colours) and exact names from the context, never arbitrary code, and require the same explicit click as Replace/Add. Script fixes still use the `TARGET:` + code-block path above; use Apply for scene/layout changes and Replace/Add for behaviour inside a script. If a provider forgets the `ACTIONS:` header and drops the calls straight into a ```python block, the panel still recognises well-formed `create`/`set`/`add_script` calls and shows Apply (those calls are also kept out of the code that Replace/Add would insert).

The assistant is given a compact snapshot of what you're looking at each time you ask: the current scene, the object you have selected, and the tail of the Output console (so it can see errors as they happen). To point it at something specific, type an **`@Name` mention** — e.g. *"why does `@Enemy` never collide with `@Wall`?"*. Names with spaces work as `@Lava Pit` or `@Lava_Pit`. Mentioned objects include their attached script source, and world scripts can be mentioned by name too.

The answer area scrolls (mouse wheel over it). The question box owns the keyboard only while it's focused — click into it to type, click elsewhere in the panel to release focus so the editor's shortcuts work again. **Esc** clears the box (or cancels an in-flight request while it's thinking).

The assistant talks to an LLM provider and needs an API key. Pick the provider with **`AI_PROVIDER`** in `ai_config.py` (or the environment): `"gemini"` (default, Google's native API — key in `GEMINI_API_KEY`, model in `GEMINI_MODEL`) or any OpenAI-compatible provider — `"mistral"`, `"groq"`, `"openrouter"`, `"cerebras"`, `"openai_compatible"`, or `"local"` (a local Ollama/LM Studio server). For those, set the key with **`AI_API_KEY`** (or `MISTRAL_API_KEY`), and optionally `AI_BASE_URL` and `AI_MODEL` to override the built-in endpoint/model for the named providers. With no key, the panel still opens and explains that it's offline rather than failing silently. The backend is stdlib-only (`urllib`) — no extra dependencies — and there's also a separate, code-generation-only prompt built into the Script Editor itself (`Ctrl+K`), which is a different, older tool.

To try Mistral: set `AI_PROVIDER = "mistral"` and `MISTRAL_API_KEY = "your-key"` in `ai_config.py` (or set those as environment variables), then reopen the AI panel. Mistral defaults to `codestral-latest` (a code model that works on the free tier); override with `AI_MODEL` — e.g. `ministral-14b-latest`, `ministral-8b-latest`, or `mistral-small-latest` if your plan allows it. On Mistral's free "Experiment" tier, larger models like `mistral-small-latest` often return HTTP 429 (rate limited); the `ministral`/`codestral` models are the reliable free choices.

**The API the assistant is told about is generated from the engine itself.** `engine_api.py` is the single source of truth: it holds `API_GLOBALS`, `API_MEMBERS`, `API_SIGNATURES` and `API_DOCS` (the same tables the Script Editor's autocomplete / parameter hints / hover docs use), and `api_reference()` renders them into a compact, accurate block. `ui.py` imports those tables and `gemini_ai.py` appends `api_reference()` to its `_SYSTEM`/`_ADVISORY` prompts, so every provider sees the same, correct API. This matters: the old hand-written summary had drifted and taught methods that don't exist (e.g. `input.is_down` / `input.was_pressed` — the real API is `input.key` / `input.pressed` / `input.released`). When you add or rename a runtime method in `scripting.py`, update the tables in `engine_api.py` and the assistant stays accurate for free.

### Console

Every `print()` from your scripts and every engine log line shows up here. Errors are clickable — click one to jump straight to the failing line in the Script Editor.

### Resizing panels

The gaps between the panels are draggable. There are three of them:

- **Vertical** gap between the viewport and the Explorer/Properties column — drag left/right to change the column's width.
- **Horizontal** gap between the Explorer and the Properties panel — drag up/down to change the split.
- **Horizontal** gap between the body and the Console — drag up/down to change the console's height.

Hovering a gap changes your mouse cursor into a resize arrow, so the gaps are easy to spot. Panels can't be dragged shut: each one has a minimum size, and the viewport always keeps enough room to work in. The **▸/▾ arrow** in a panel's header still tucks that panel away entirely, and your dragged sizes are remembered when you tuck and restore it.

**F12** resets every panel back to its default size.

### Project templates

**Projects → New Project** offers four starting points. You name the project, pick a template, and the Studio builds the whole scene, saves it, and renders a thumbnail card for it — so you land with something playable and can take it apart in the Explorer:

| Template | What you get |
|---|---|
| **Blank** | An empty canvas, one Camera, nothing else. |
| **Coin Dash** | A one-screen reflex game: a runner, a drifting hazard field, and a coin to collect. Good for learning input + UI. |
| **Skyfall Platformer** | A scrolling platformer with a jump-and-double-jump character, patrolling enemies, coins, and a goal flag. |
| **Emberfall (RPG)** | A full top-down action RPG (see below). |

A fresh Studio session opens on **Blank**, not on one of these — you get an
empty canvas with a single Camera, and pick a template from New Project if you
want one. (An unknown template key also falls back to Blank rather than quietly
building a demo you didn't ask for.)

### The Robbery Bob project

Not a New Project template — it's a generated project, so it shows up as a card
in the **Launcher** (`python launcher.py`) and opens in the Studio like any
other saved project. Rebuild it with `python build_heist.py`.

A single-level stealth heist. You are Bob, outside Voltigrove Bank with a
yellow jacket and no plan. Four bags, three guards, two cameras, one vault
door, and a getaway car that will not leave without the lot. Original code and
art throughout — nothing is lifted from the commercial game of the same name.

**Controls**

| Input | Action |
|---|---|
| `WASD` / arrows | Move (walk 150 / sneak 96 / sprint 300 px per second) |
| `Shift` | Sneak — quiet and slower, and the only way to cross an open room safely |
| `Space` | Sprint — fast, and **loud**: it emits a 300px `noise` event every 0.32s |
| `E` | Lift a bag / press the keypad / get in the car |
| `R` | Restart, once you've been busted or escaped |
| any key, or a click | Start the run; dismiss the end cards |

**Systems in the scene**

- **Map & camera** — a 2000×1500 world with `gravity = 0`, so the physics engine
  does nothing but keep people out of walls. A Camera follows Bob with a
  deadzone and map bounds.
- **Guards** — three patrollers, each with its own waypoint loop. Vision is
  distance + cone angle + a `world.raycast` line that walls and furniture
  actually block, so hiding behind the lobby counter genuinely works. A guard
  needs `REACTION_DELAY` (0.35s) of continuous sight before it gives chase,
  which is the window you're meant to break line of sight in. Losing you sends
  it to the last place it saw you, then back to patrol.
- **Patrol trails** — every guard's route is drawn as a dotted line of small
  non-colliding circles, with a brighter, fatter dot on each corner where it
  turns. Guards walk closed loops, so the trail includes the leg from the last
  waypoint back to the first; leaving that out puts the biggest gap in the map
  exactly where a guard doubles back. The dots sit at `z = -8`: above the room
  floors so they read against them, below cover (`z = 1`) and the guards
  (`z = 8`) so they're properly hidden behind a counter rather than floating
  over it. 100 dots for the three routes at `PATH_DOT_SPACING = 46`.
- **Cameras** — two wall-mounted cones that sweep on a sine wave. No reaction
  delay and no memory: a camera sees you or it doesn't.
- **Noise** — sprinting emits `noise`; any guard within 300px walks over to
  look. Sneaking never does. This is the whole tension of the movement choice.
- **The alarm** — a `UIBar` that fills at `ALARM_UP` while anyone can see you
  and drains at `ALARM_DOWN` once nobody can. Hit 100 and the run is busted.
- **The vault** — the door is a solid collider until you press the keypad with
  `E`, which hides the keypad and drops the door. The $1000 bag is inside it.
- **The getaway** — reach the car with fewer than four bags and it refuses. All
  four and you escape with the loot plus a time bonus, saved to `heist_best`.

**How the scripts talk to each other**

Nothing reaches into anything else's script. Bob broadcasts `noise`, guards
broadcast `guard_saw` / `guard_lost`, cameras broadcast `cam_saw` / `cam_lost`,
and one manager script keeps a list of who can currently see him:

```
Bob ──noise──▶ every guard within 300px walks over to look
guard ──guard_saw(name)──▶ manager adds the name to seen_names
guard ──guard_lost(name)─▶ manager removes it
manager ──watchers──▶ game.set("watchers", n)
Bob reads game.get("watchers") to decide whether to freeze
```

Bob freezes the instant he's seen — being spotted is meant to feel like the
floor drops out — which is why he reads shared state out of `game` rather than
the manager calling into his script. The script sandbox has no `emit_to`, so
one side can't address a specific object; `emit` reaches every instance and the
receiver filters by name instead.

That last detail is the easiest thing in a project like this to get wrong. When
the manager lifts a bag it emits `taken(name)`, and **all four** bag scripts
receive it — so each one checks `if name != self.name: return` before
vanishing. Getting the arity or the self-filter wrong fails silently at best
and empties the whole vault at worst.

**Building it yourself**

```
python build_heist.py
```

Writes `projects/RobberyBob.json` (166 objects) and `projects/RobberyBob.png`.
`tests/test_heist.py` drives it headlessly — 37 tests covering zero-gravity,
wall collision, both ways of starting a run, sneak-vs-sprint, guard detection
raising the alarm, the alarm draining and busting you, the vault keypad, every
bag, the car refusing a partial haul, and the full win. It also parses the five
script templates with `ast` and asserts every `emit("name", ...)` has a matching
`on_name` handler with the same argument count, which is the mistake above
turned into a test.

The trail tests are worth calling out, because a dotted line is only useful if
it's *true*. One runs 40 simulated seconds of patrol and checks each guard
actually turns up at all four marked waypoints — the trail and the route
script agreeing with each other, not just with themselves. Another asserts no
dot sits inside a wall or counter, since a dot buried in geometry reads as the
path stopping for no reason.

### The Emberfall RPG template

A complete little game, built entirely out of engine features — no external assets, so it opens instantly and works headlessly. Four regions to explore (village → wheat fields → hollow woods → ember cave), a combat loop, loot, NPCs, a shop, and a three-phase boss.

**Controls**

| Input | Action |
|---|---|
| `WASD` / arrows | Move (8-way, with acceleration and friction) |
| `J` or left click | Attack — a 78px sword arc, ~145° cone, with knockback |
| `Shift` | Dash — 0.15s burst, ~0.21s of i-frames, 0.85s cooldown |
| `E` | Talk to an NPC / open a chest (walk up close first) |
| `Q` | Drink a potion (heals 45) |
| `1` `2` `3` | Buy potion / Sharpen blade / Reinforce |
| `R` | Restart, once you've won or died |
| `Esc` | Cancel a dialogue or close the shop |
| any key, or a click | Advance dialogue pages; dismiss the title and end cards |

Dialogue, the shop, the title card and the win/defeat cards all read the same
`ADVANCE_KEYS` tuple — `e`, `return`, `space` and their aliases. `return` is
what pygame calls the Enter key (`pygame.key.name(pygame.K_RETURN)`); there is
no `K_ENTER`, which is why `Enter` in a script has to be written as `"return"`.
Clicks come in through the global `on_global_click(button, x, y)` hook, so
clicking anywhere works even when the player is frozen by a dialogue.

**Systems in the scene**

- **Map & camera** — a 2600×1800 world with `gravity = 0` so the top-down PhysicsBody slides along walls instead of falling. A Camera follows the Player with a deadzone, zoom 1.15, and bounds clamped to the map.
- **Combat** — `sword_swing` / `hit_player` / `player_hurt` events connect the Player script, the enemy scripts, and the floating damage numbers without any of them knowing about each other. Enemies stop dead and flash for half a second before striking, so you can back off. Getting hit shakes the camera, pops a red number, and starts 0.65s of i-frames.
- **Enemies** — 12 slimes in the fields, 8 skeletons and 6 wraiths in the hollow woods. Each winds up, lunges, and recovers. All of them give XP and gold.
- **Progression** — XP → levels (each one is +2 damage, +12 max HP, and a full heal), gold, and a `UIBar` HP gauge. Kills feed a HUD line of level, HP, gold, and potions.
- **Loot** — chests hold gold, a potion, or an Emberblade shard (+1 damage and +2 potions, once).
- **Shop & NPCs** — Merchant Vex sells potions and two permanent upgrades — Sharpen blade (+3 damage) and Reinforce (+20 max HP) — each costing more every time you buy it. Elder Bram gives you the quest; Sister Nym heals you for free. All three idle in place with a small bob. Talking to any of them opens a dialogue box, and while a box is up the Player is frozen and input is locked.
- **Boss** — **Grimlock** wakes in the cave. Three phases, gated by HP thresholds, and every phase mixes a telegraphed claw with a slam that throws out an expanding shockwave; from phase 2 it also calls up adds. Each phase is faster than the last and takes less damage per hit, so the fight ramps. The shockwave is a spawned Part that records its own centre and damages whatever it overlaps.
- **Persistence** — wins, your best level, and your best time go through `save`, so they survive closing the Launcher (§17.1). Gold, potions, and upgrades are per-run and reset when you restart.

Everything above is one world script (`GameManager` — game state, HUD, toasts, dialogue, shop) plus small per-object scripts, all visible in the Explorer once you open the project.

**Building it yourself**

The template is generated from `build_rpg.py`, the same way the platformer template comes from `build_platformer.py`:

```
python build_rpg.py
```

That writes `projects/Emberfall.json` (228 objects, 1 world script) and `projects/Emberfall.png`, then tells you to `python launcher.py` and click the Emberfall card. `build_rpg.py` also has a `main()` you can call from a test, and `tests/test_rpg.py` drives the built project headlessly to check the scripts compile, the events fire, and saving works.

`tests/test_rpg.py` also guards the checked-in artifact: one test rebuilds the
world and asserts it matches `projects/Emberfall.json` field for field, so a
change to `build_rpg.py` that isn't regenerated fails loudly instead of
silently shipping a stale project. Close the project in an open Studio window
before regenerating — saving from a window that still has the old version in
memory overwrites the fresh file.

**Adding your own template** — drop a `build_world()` next to `build_platformer.py` and register it:

```python
# build_my_game.py
def build_world():
    world = World()
    ...
    return world

def render_thumbnail(world, path):
    """Save a PNG card for the project. Best-effort — never fail the build."""
```

```python
# engine.py
from build_my_game import build_world as build_my_world
from build_my_game import render_thumbnail as render_my_thumbnail

NEW_PROJECT_TEMPLATES = [
    ...
    {"key": "my_game", "label": "My Game",
     "desc": "One line for the New Project dialog.",
     "color": (70, 70, 90), "build": build_my_world,
     "thumb": render_my_thumbnail},
]
```

The thumbnail function runs the world headlessly for a moment and saves a real gameplay frame, so the card shows the game rather than a title screen. `build_rpg.render_thumbnail` is a good reference: it hides the splash, steps the camera the way the Launcher does, draws one frame, and always cleans up the engine globals it borrowed in a `finally`.

---

## 3. GameObjects

Every object you place is one of these types:

| Type | What it is |
|---|---|
| **Part** | A colored shape: rectangle, circle, triangle, or hexagon. Collision is always the rectangular bounding box regardless of visual shape (except circle-vs-circle, see §9). |
| **Sprite** | Displays an image, or a sprite-sheet/sequence animation via its built-in Animator. |
| **Camera** | Controls what's visible during Play — follow target, zoom, bounds, screen shake. |
| **Group** | An invisible container that holds other objects as children — move/rotate/resize it and its members follow, pivoting around the group's origin. |
| **Tilemap** | A grid of tiles sliced from a tileset image — for building levels efficiently instead of placing hundreds of Parts. Supports multiple layers and autotiling ("terrains"). |
| **UI objects** (UIPanel, UIButton, UILabel, UIBar, UIImage, UISlider, UIInput) | Screen-space HUD elements — see §14. |

Every non-UI object shares these base fields (visible in the Properties panel): `name`, `x`, `y`, `width`, `height`, `center_x`, `center_y`, `color`, `rotation`, `z_index`, `visible`, `locked`, `physics_enabled`, `collidable`.

### Parent/child hierarchy

Any object can be a child of any other (drag it onto its future parent in the Explorer, or `world.reparent(child, parent)`). Moving, rotating, or resizing the parent carries every child along, pivoting around the parent's own origin — but a child you move independently (by script, physics, or a manual drag) isn't snapped back; its stored offset just quietly updates, so next time the parent moves, the child follows from wherever it currently is.

This is different from UI attachment (`world.attach_ui`), which is for sticking a screen-space UI element (a health bar, name tag) to a world object's on-screen position — UI objects can't use the rotation/scale hierarchy above (their rotation/size aren't even meaningful the same way).

---

## 4. Coordinates & the Game Canvas

### The fixed canvas

The Studio's viewport (with its side panels) and the Launcher's full-screen window are different sizes — but every object's position always means the same thing in both. That's because the whole game is rendered to a fixed **1020×628** canvas first, then scaled (preserving aspect ratio, with letterbox bars if needed) to whatever space is actually available. An object at canvas position (100, 50) is in exactly the same relative spot whether you're editing it in the Studio or playing it in the Launcher.

### x/y is top-left, but you don't have to think in those terms

`obj.x` / `obj.y` is the object's top-left corner — this is what physics, rendering, and the parent/child hierarchy all use internally. But you rarely need to do `x + width/2` math yourself:

```python
self.center_x            # read the object's center X
self.center_y            # read the object's center Y
self.center_x = 400       # move it so its CENTER lands at x=400
self.set_center(400, 300) # move it so its CENTER lands at (400, 300)
```

These are also editable directly in the Properties panel, right next to width/height.

### World space vs. canvas space vs. screen space

- **World space** — where `self.x`/`self.y` live; affected by the camera's pan/zoom.
- **Canvas space** — fixed 1020×628 pixels, not affected by camera pan/zoom. UI object positions live here.
- **Screen space** — actual window pixels, affected by whatever size the window/viewport currently is. You almost never need to think about this; the engine handles the conversion.

`input.mouse_x`/`mouse_y` gives you canvas-space mouse position (matches UI positions); `input.mouse_world_x`/`mouse_world_y` gives you world-space (matches `self.x`/`self.y` of whatever's under the cursor).

---

## 5. Components

Instead of one big script per object, you can attach multiple **components**, each with its own name and its own enable/disable toggle. Add one from the Explorer's `+ Add` button on an object's row, or the Properties panel.

| Component | Purpose |
|---|---|
| **Script** | A named Python script — you can have several per object. |
| **PhysicsBody** | Gravity scale, mass, bounce, drag, freeze X/Y. Adding one auto-enables `physics_enabled`. |
| **Collider** | Trigger zones (no physics push, just callbacks), a custom collision box, and named collision layers ("PlayerBullets" only hits "Enemies", etc. — "all" collides with everything). |
| **Tag** | Up to 3 labels for `world.find_by_tag(...)` / `self.has_tag(...)`. |
| **AudioSource** | A sound this specific object owns — volume, loop, play-on-start, simple spatial fade. |
| **Light** | A soft radial glow drawn around the object — radius, color, intensity, flicker. |
| **Spawner** | Spawns copies of a named template object at an interval — the classic "obstacle generator" pattern. |
| **Particles** | An emitter — rate, lifetime, size/color fade, speed/spread/direction, gravity. |
| **RigAnimator** | Object-based skeletal animation — see §10.2. |
| **Networked** | Marks this object for multiplayer sync — see §19. |

Access any built-in component from a script:

```python
fx = self.get_component("Particles")
fx.burst(30)

spawner = self.get_component("Spawner")
spawner.interval = 1.5
spawner.spawn_now()

net = self.get_component("Networked")
print(net.owner_id)
```

---

## 6. Scripting 101

### 6.1 Where scripts live

- **Legacy object script** — the simplest case: select an object, click **Script** (row 3 of the toolbar, or the Properties panel's "Edit Script" button), write code, click **Apply** (or Ctrl+S).
- **Script components** — an object can have several named scripts (useful for splitting "movement" from "health" from "UI hookups").
- **World Scripts** — code not attached to any object at all: game managers, wave/level state, score tracking. Live in the Explorer's World Scripts section at the top.

All three run the exact same way and share the exact same API described below.

### 6.2 Lifecycle hooks

Define any of these functions at the top level of your script — the engine calls them automatically:

```python
def on_start():
    """Runs once, the instant Play begins."""

def on_update(dt):
    """Runs every frame. dt = seconds since the last frame (already
    scaled by time.scale — see §17.3)."""

def on_keydown(key):     # e.g. key == "space"
def on_key_up(key):

def on_click(button):        # THIS object was clicked (mouse down+up on it)
def on_mouse_down(button):   # mouse pressed while over this object
def on_mouse_up(button):

def on_collision_enter(other, side):  # first frame two objects touch
def on_collision_stay(other, side):   # every frame they remain touching
def on_collision_exit(other, side):   # first frame after they stop touching
# side is "top" | "bottom" | "left" | "right" | "none" (on exit)

def on_spawned(copy):    # fired on a Spawner object when it makes a new copy

def on_<event_name>(*args):
    """Fired by emit("event_name", *args) from ANY script — see §6.6."""
```

### 6.3 The `self` object

Inside any script, `self` is the object (or component's owner) the script is attached to.

**Read/write fields:** `x`, `y`, `center_x`, `center_y`, `width`, `height`, `color`, `rotation`, `visible`, `z_index`, `velocity_x`, `velocity_y`, `physics_enabled`, `collidable`. (Camera-only: `follow_target`, `follow_speed`, `zoom`, `bounds_*`, `shake_intensity`. UI-only: `text`, `value`, and other UI-specific fields — see §14.)

**Read-only:** `name`, `object_type`.

**Methods:**

```python
self.set_position(x, y)
self.move_by(dx, dy)
self.set_center(cx, cy)
self.has_tag("enemy")                # checks this object's Tag component(s)
self.is_touching("Ground")           # by name
self.is_touching_type("Enemy")       # by object_type
self.get_touching()                  # -> list of names currently overlapping
self.get_component("Particles")      # access a built-in component
self.children                        # (Group/UIPanel) member NAMES — read-only
self.get_children()                  # the same members as real objects you can edit
self.animator                        # (Sprite only) — see §10.1
self.shake(intensity=8.0, duration=None)  # (Camera only)
self.set_zoom(zoom, instant=False)        # (Camera only)
```

### 6.4 Custom properties with `prop()`

Declare a value that shows up in the Properties panel (like Unity's Inspector) and is editable before you even press Play:

```python
health = prop("health", 100, "int", "Player Health")
speed  = prop("speed", 200.0, "float", "Move Speed")
alive  = prop("is_alive", True, "bool", "Is Alive")
team   = prop("team", "red", "str", "Team Name")
tint   = prop("tint", (255, 100, 50), "color", "Tint Color")
```

- First call registers it and returns the stored (or default) value.
- Later Play sessions return whatever was set in the Properties panel.
- Type is inferred automatically if you omit `type_hint` (or pass `"auto"`).
- Read/write it anywhere with `self.props["health"]`.
- Multiplayer: pass `networked=True` and every write auto-broadcasts to every connected machine — see §19.3.

While Play is running, the Properties panel lets you live-tweak these values for quick experimentation — but they revert when you press Stop unless you click the panel's "Save Live" button first, which bakes the current values in as the new baseline. (Code you edit and Apply in the Script Editor, by contrast, is never lost on Stop — see §6.7.)

### 6.5 Finding & controlling other objects — `world`

```python
world.find("Enemy1")                 # -> object, or None
world.find_all("Sprite")             # -> every Sprite (or every object if omitted)
world.find_by_tag("enemy")
world.find_all_by_name("Enemy_")     # every "Enemy_1", "Enemy_2", ... spawn() created
world.camera                         # the active Camera, or None
world.objects                        # every object

world.raycast(x, y, dx, dy, max_distance=1000.0, exclude=None)
# -> (hit_object_or_None, hit_x, hit_y, distance)

world.attach_ui("HealthBar1", "Enemy1", anchor="above", offset_y=-10)
world.add_health_bar_for("Enemy1")          # quick-create + attach a UIBar
world.add_dialogue_box_for("NPC1", text="Hello!")  # quick-create + attach a UIPanel+UILabel

world.gravity = 0            # per-scene gravity (0 = zero-g / top-down)
world.restart()              # restart the current scene from scratch
world.quit()                 # exit Play (Studio) / return to Launcher home
world.load_scene("Level 2", loading_time=1.5)   # switch to a different saved project
world.input_locked = True    # convention flag for cutscenes — your player
                              # script should check `if not world.input_locked:`
world.set_letterbox(True, 0.14)   # cinematic black bars
```

A UI object with `follow_target` set is *drawn* wherever its target is, but its
own `x`/`y`/`anchor_x`/`anchor_y` are never written to. Reading `obj.x` gives
you where you placed it, not where the camera currently sees it. (It used to
be overwritten on every frame, which quietly corrupted any project saved after
a Play session.)

### 6.5a Text weight, shadow, and the light-face trap

Every UI widget has three extra fields, all editable in the Properties panel:

| Field | Default | What it does |
|---|---|---|
| `font_name` | `"Segoe UI"` | Family name, or a path to a `.ttf`/`.otf`/`.ttc` |
| `font_size` | `14` | Pixel size |
| `bold` | `False` | Use the family's bold face |
| `text_shadow` | `False` | 1px dark copy behind every glyph |
| `shadow_color` | `(0,0,0)` | Colour of that copy |

**Why they exist.** On Windows, `match_font("Segoe UI")` returns `seguili.ttf`
— *Segoe UI Light* — and `match_font("Calibri")` returns `calibril.ttf`. Those
are around 9–14% ink coverage at 14–18px, which is why default text looked
washed out. `ui_objects.load_ui_font()` now spots a light weight and swaps in
the family's regular file beside it (`segoeui.ttf`, `calibri.ttf` — about
14–18% ink) before falling back to `SysFont()`. Only those two families are
affected; Arial, Verdana, Consolas, Georgia and friends are left alone.

**Rule of thumb.** Anything drawn straight on the scene with no panel behind it
— chest markers, floating damage numbers, NPC name tags, toasts, the HUD —
should set `bold` and `text_shadow` to `True`. Text on a panel already has a
background to contrast against and can stay regular. The pattern in
`build_rpg.py` is `add_label(..., bold=True, shadow=True)`.

**Why the shadow is the one that matters.** Measured contrast of Emberfall's
chest marker (`?`, `(255,226,120)`) against the terrain it floats over:

| Background | Ratio | |
|---|---|---|
| grass `(110,200,110)` | 1.6:1 | effectively invisible |
| dirt `(150,120,80)` | 3.2:1 | fails AA for body text |
| stone `(120,120,130)` | 3.4:1 | fails AA |
| cave `(70,60,70)` | 8.2:1 | fine |

No amount of bolding fixes a 1.6:1 ratio — the text and the grass are simply
the same brightness. The 1px black shadow is what actually separates them: it
puts a 16.4:1 boundary against the glyph on *any* background. Bold thickens the
strokes so that boundary doesn't get eaten at small sizes. If you author a
world-space label, pick a colour and add the shadow; don't rely on the weight
alone.

### 6.6 Spawning, destroying & events

```python
bullet = spawn("BulletTemplate", self.x, self.y)   # clone a scene object at runtime
bullet.velocity_x = 400
# Any object with .children (a Group, a UIPanel) spawns its members too,
# keeping relative positions. Any UI attached to the template comes along too.

destroy(other)          # remove an object now (defaults to self)
destroy()               # destroy self

emit("score_changed", 10)          # broadcast to every script
def on_score_changed(amount):      # any script with a matching on_<event> gets it
    game.increment("score", amount)
```

`emit` doesn't know who is listening, so **every** `on_<event>` in the project has to accept exactly the arguments the event carries. A handler that doesn't is a play-time `TypeError`, and per §6.7 the script gets disabled until the next Play — silently, because nothing else fails and the game looks fine. If a listener is optional, give it `*args`:

```python
def on_score_changed(*args):       # tolerant of any payload
    ...
```

Two habits that keep this honest: derive the payload from one place (`emit("interact_request", self.x, self.y)` next to the handler that defines what it means), and press the key yourself once after changing an event. A test that only calls `on_<event>(...)` directly can mirror the bug instead of catching it.

### 6.7 Hot reload & script persistence

While Play is running, editing a script and clicking **Apply** hot-reloads it immediately — module-level variables reset and `on_start()` runs again, but object/world properties and the shared `game` state stay live. Your edited script text always survives pressing Stop, even though everything else about the scene reverts to how it looked before Play started.

If a script throws an error, it's disabled until you fix it and press Play again — the console message is clickable and jumps you straight to the failing line.

### 6.8 The sandboxed environment

Scripts run with a restricted set of Python builtins (no `open()`, `exec()`, `__import__`, etc.) — this is deliberate, not a bug, so a script can't do anything unsafe to the host machine. Everything you need for gameplay code is available; see the reference below.

---

## 7. The Script API Reference

Every script (legacy, component, or World Script) has these globals available with zero setup:

| Global | What it is |
|---|---|
| `self` | The attached object (or a lightweight world-props proxy, for a World Script) |
| `world` | Scene queries & control — §6.5 |
| `input` | Keyboard/mouse/gamepad/Input Actions — §8 |
| `math`, `random` | Standard Python modules |
| `pygame` | For constants like `pygame.K_LEFT` |
| `Vector2(x, y)` | Lightweight 2D vector — §20.1 |
| `print(...)` | Logs to the Console, prefixed with the object's name |
| `prop(...)` | Declare a custom property — §6.4 |
| `spawn(...)` / `destroy(...)` / `emit(...)` | §6.6 |
| `tween(...)` / `tween_cancel(...)` | §11 |
| `after(...)` / `every(...)` / `cancel_timer(...)` / `timer_result(...)` | §12 |
| `save` | Persistent key/value storage across sessions — §17.1 |
| `game` | Shared in-memory state, resets each Play — §17.2 |
| `time` | `time.elapsed`, `.frame`, `.delta`, `.scale` — §17.3 |
| `audio` | Global one-shot sound/music helper — §18 |
| `network` | Host/client multiplayer — §19 |
| `StateMachine` | Tiny FSM helper class — §20.2 |
| `ObjectPool` | Reusable-object pool class — §20.3 |
| `component` | The ScriptComponent this code is running as (or `None` for a legacy script) |

---

## 8. Input

```python
input.key("left")           # held? "left/right/up/down/space/shift/ctrl/
                             #   enter/escape/a-z/0-2", or any pygame key name
input.mouse_button(1)       # 1=left, 2=middle, 3=right
input.mouse_x / mouse_y                  # canvas-space (matches self.x/UI)
input.mouse_world_x / mouse_world_y      # world-space (camera-aware)
input.mouse_screen_x / mouse_screen_y    # raw OS window pixels (rarely needed)
input.scroll_x / input.scroll_y          # mouse wheel delta THIS frame only
input.gamepad_connected
input.gamepad_button(n, index=0)
input.gamepad_axis(n, index=0)           # -1.0 .. 1.0
```

### Input Actions (rebindable)

Instead of hard-coding raw keys, define named actions in the Input panel (toolbar row 3) — one action can respond to a keyboard key, a mouse button, and a gamepad button/axis simultaneously, and can be rebound (by you, or by the player) without touching a single script:

```python
if input.action("jump") and self.velocity_y == 0:
    self.velocity_y = -400

input.action_pressed("jump")      # True only the exact frame it started
input.action_released("jump")     # True only the exact frame it stopped
input.action_axis("move_left", "move_right")   # -1.0 / 0.0 / 1.0
```

Actions live in named profiles (e.g. "Default", "Left-Handed", "Gamepad") — swap profiles instantly from a script if you want (e.g. when a controller connects).

---

## 9. Physics & Collision

Turn on physics for an object with the `physics_enabled` checkbox (or add a **PhysicsBody** component, which turns it on automatically) — it then falls under gravity and pushes out of anything it overlaps that ISN'T also `physics_enabled` (the "static" objects, like your ground and platforms).

```python
def on_update(dt):
    if input.key("space") and self.velocity_y == 0:
        self.velocity_y = -400
```

**Collision shapes:**

- Unrotated rectangle Parts (and everything else by default) use fast axis-aligned box collision.
- A rotated Part/Sprite/Group collides as a true rotated rectangle.
- Two Parts both set to `shape="circle"` collide as real circles.
- A circle vs. a rectangle uses closest-point circle-vs-box collision.

**Collision layers** — add a Collider component and set its `layer` field; two objects only collide if either has no Collider (defaults to "all"), either explicitly says "all", or their layer names match exactly. Set `is_trigger = True` on a Collider to get the callbacks below without any physics push (great for pickup zones, checkpoints, damage zones).

```python
def on_collision_enter(other, side):
    if other.name == "Coin":
        destroy(other)
        emit("score_changed", 10)

def on_collision_stay(other, side):
    if other.name == "Lava" and side == "bottom":
        print("standing on lava!")
```

---

## 10. Animation

### 10.1 Sprite-sheet / image-sequence animation (Animator)

Every Sprite has a built-in Animator. Build clips visually with the **Anim** button (Row 1) — either slicing a sprite sheet into a grid, or stringing together a folder of individual images — then control them from script:

```python
self.animator.play("run")
self.animator.play("jump", loop=False)
self.animator.stop()
self.animator.current_clip      # -> str
self.animator.frame             # -> int
self.animator.is_playing        # -> bool
self.animator.set_flip(h=True)  # horizontal flip
```

You can also save a clip as a standalone, named asset (Asset Library → Animations tab) and apply it to any other Sprite — handy for a walk cycle or hit-flash shared across multiple characters.

### 10.2 Rig (skeletal) animation

For anything built from multiple parts (a torso + arms + legs, a door with hinges, machinery) rather than a pre-drawn sprite sheet: group the pieces (Group button), select the Group, open **Rig** (Row 3). Pose the bones by dragging them in the viewport, click **+ Keyframe**, scrub the timeline, repose, keyframe again.

```python
rig = self.get_component("RigAnimator")
rig.play("walk_cycle")
rig.stop()
rig.speed = 1.5
rig.is_playing
rig.current_clip
```

---

## 11. Tweening

Animate any numeric property smoothly over time:

```python
tween(self, "x", 400, 0.5)                         # move x to 400 over 0.5s
tween(self, "x", 400, 0.5, "ease_out")              # with easing
tween(self, "alpha", 0, 1.0, "linear", on_done=fn)  # callback when finished

tween_cancel(self, "x")     # cancel one property's tween
tween_cancel(self)          # cancel every tween on this object
```

Easings: `"linear"`, `"ease_in"`, `"ease_out"` (default), `"ease_inout"`, `"bounce"`, `"elastic"`, `"back"`.

---

## 12. Timers

```python
after(1.5, lambda: print("1.5 seconds later"))

h = every(2.0, lambda: print("tick"))        # forever
every(1.0, do_thing, times=5)                # exactly 5 times
cancel_timer(h)

# Getting a value out of a timer callback (they're fire-and-forget):
h = after(1.0, lambda: 42)
value = timer_result(h)   # None until it has actually fired
```

Timers are per-Play-session — they're all cleared automatically on Stop.

---

## 13. Particles

Add a **Particles** component to any object and it becomes an emitter positioned at that object (rate, lifetime, size/color fade, speed, spread, direction, gravity scale — all editable in the Properties panel).

```python
fx = self.get_component("Particles")
fx.play()          # resume continuous emission (uses emit_rate)
fx.stop()          # pause continuous emission
fx.burst(30)        # instantly spawn 30 particles right now
fx.clear()          # remove all live particles instantly

def on_collision_enter(other, side):
    if other.name == "Player":
        self.get_component("Particles").burst(40)
        self.visible = False
```

---

## 14. The UI System

UI objects always render in screen space, on top of everything else. Add them from Toolbar Row 2.

- **UIPanel** — container: title bar, drag-to-move, children, layout ("free", "vbox", "hbox").
- **UIButton** — `on_click()` fires on the button's own script; `on_button_click(button_name)` fires globally on every script. Set `border_radius` to half the height for a pill-shaped button, or half the width/height of a square button for a circle — the fill, border, gloss, shadow and any custom `bg_image_path` all follow that silhouette (no square block behind a round face).
- **UILabel** — `.text`, word-wrap.
- **UIBar** — health/progress bar with low/mid/full color zones.
- **UIImage** — `.image_path`, scale modes (stretch/fit/fill/tile/none).
- **UISlider** — `.value` between `.min_value`/`.max_value`; `on_slider_change(slider_name, value)`.
- **UIInput** — text or numeric entry; `on_input_change`/`on_input_submit`.

```python
world.find("HealthBar").value = 50
world.find("ScoreLabel").text = f"Score: {game.get('score', 0)}"
world.find("MainMenu").visible = False
```

**Anchors** — set `anchor_x`/`anchor_y` ("left"/"center"/"right", "top"/"center"/"bottom") and `x`/`y` become an offset from that anchor point — e.g. `anchor_x="right", x=-10` sits 10px from the right edge, staying put if the window resizes.

Attaching UI to world objects (health bars over enemies, name tags, dialogue boxes) — see `world.attach_ui` in §6.5.

---

## 15. Tilemaps

Add one from Toolbar Row 1's **Tiles** button, then open the **Paint** tool (Row 3) to paint with Brush/Rect/Fill/Eraser/Eyedropper tools, manage multiple layers, and set up autotiling ("terrains" — paint a terrain and the correct edge/corner tile is picked automatically based on neighbors).

```python
self.get_tile(col, row, layer=0)
self.set_tile(col, row, tile_id, layer=0)
```

**Streaming (infinite worlds)** — enable `streaming` on a tilemap and call `stream()` whenever the player crosses a chunk boundary; the fixed grid recenters, the overlapping tiles are kept, and far tiles are forgotten, so a small tilemap behaves like an endless world. Tile access uses world tile coordinates even after recentering. Scripts can generate tiles on the fly with `math.fbm` / `math.noise`:

```python
# in the manager script's on_update
tm = world.find("Terrain")
cx, cy = int(hero.center_x // tm.tile_size), int(hero.center_y // tm.tile_size)
if (cx, cy) != (game.get("last_c"), game.get("last_cy")):
    tm.stream()
    # fill newly-revealed cells around the player, e.g.:
    # h = math.fbm(col * 0.08, row * 0.08)
    # tm.set_tile(col, row, 1 if h > 0.5 else 2); tm.set_solid(col, row, h > 0.7)
```

Turn on the tilemap's **Tile Collision** flag and solid tiles block `self.move_actor(dx, dy)` (axis-separated sliding), physics bodies, and `world.raycast` — no per-wall objects needed. Per-tile solidity is edited from scripts with `set_solid(col, row, True/False)`.

Tilemaps only cost what's actually visible on screen, so a huge map is cheap. Register an animated tile (e.g. flowing water) so any cell painted with that tile id cycles through frames automatically, in both editor preview and Play.

---

## 16. Prefabs

Right-click any object (or a Group) → **Save as Prefab** to turn it into a reusable template stored on disk. Open the Prefabs panel (Row 3) and drag a card onto the viewport (or double-click) to place instances anywhere, repeatedly.

Each placed instance stays linked to the template:

- Editing a property on one instance only affects that instance (recorded as a per-instance override) and survives future updates.
- Click **🔄 Update** on the prefab card to re-apply the current template to every placed instance, keeping each instance's own overrides, name, and position untouched.
- Click **⛓ Unlink** (in the Properties panel, when a prefab instance is selected) to detach it and make it fully independent.

Nested prefabs (a Group prefab containing members that are themselves prefab instances) work too — the nested instances stay linked to their own templates.

---

## 17. Save Data, Game State & Projects/Scenes

Three different kinds of "state" exist, and it matters which one you use:

### 17.1 `save` — persists to disk, survives forever

```python
save.set("high_score", 4200)
best = save.get("high_score", 0)
save.increment("coins", 10)
save.has("high_score")
save.delete("temp_flag")
save.clear()
save.set_slot("player2")     # separate save file for a second profile
```

Use this for things a player expects to persist between sessions: high scores, unlocks, settings.

### 17.2 `game` — shared in memory, resets every Play

```python
game.set("score", 0)
game.increment("score", 10)
score = game.get("score", 0)
```

Same API shape as `save`, but it lives only in memory and resets the instant you press Play again — perfect for a running score, wave number, or game-over flag that many different objects need to see. (It does survive a `world.load_scene()` switch within the same Play session.)

Contrast with `self.props` (via `prop()`): that belongs to ONE object. `game` is the shared blackboard every script can read and write.

### 17.3 `time` — elapsed time, frame count, timescale

```python
time.elapsed    # seconds since Play started (scaled by time.scale)
time.frame      # frame count since Play started
time.delta      # last frame's dt, after time.scale was applied
time.scale      # 0 = paused, 0.5 = slow-mo, 2.0 = double speed — affects
                #   on_update dt, physics, tweens, and timers engine-wide
```

### Projects, Scenes & the Launcher

Every save is a named **Project** (`.json`). A project can be flagged as a **scene** — a level belonging to a bigger game, reached via `world.load_scene()` rather than played directly — flagged projects still work normally in the Studio, they're just hidden from the Launcher's home screen (which should show one card per playable game, not per level). Toggle the flag from the Project Manager panel.

---

## 18. Audio

Two ways to play sound:

**Global, no component needed** (UI clicks, one-off stingers, music):

```python
audio.play("sounds/explosion.wav")
audio.play("sounds/jump.wav", volume=0.5)
audio.stop_all()
audio.set_music("sounds/theme.mp3", loop=True)
audio.stop_music()
```

**Per-object, via an AudioSource component** (volume, loop, play-on-start, basic spatial fade):

```python
self.get_component("AudioSource").play()
self.get_component("AudioSource").stop()
```

---

## 19. Multiplayer Networking

One machine hosts; everyone else connects to it. The host is the single source of truth for object positions and networked variables — clients receive updates and interpolate smoothly toward them rather than re-simulating independently (which would drift out of sync).

### 19.1 Connecting

```python
def on_start():
    network.host(7777)                        # OR:
    network.connect("192.168.1.20", 7777)      # OR, on the same LAN:
    network.auto_connect()                     # discover + connect automatically
```

```python
network.is_host / network.is_client / network.is_connected
network.local_id            # this machine's id (0 = host)
network.client_count        # host only
network.disconnect()

def on_network_client_joined(client_id): ...
def on_network_client_left(client_id): ...
def on_network_disconnected(): ...
```

**LAN auto-discovery** — a client doesn't have to type in the host's IP address. Any machine currently hosting also answers a small broadcast ping, so you can find it automatically:

```python
def on_start():
    hosts = network.discover_hosts(timeout=1.5)   # blocks briefly — fine for a one-off call
    if hosts:
        h = hosts[0]
        network.connect(h["ip"], h["port"])
    else:
        print("No hosts found on LAN")

# Or the one-liner — discover and connect to the first host found:
def on_start():
    if not network.auto_connect():
        print("No hosts found — hosting instead")
        network.host()
```

`discover_hosts(port=7777, timeout=1.5)` returns a list of dicts: `{"ip", "port", "name", "players"}`, one per host that responded. `auto_connect(port=7777, timeout=1.5)` is the convenience wrapper that connects to the first one found and returns `True`/`False`.

This only works between machines on the **same local network** — it can't discover a host across the internet or through most routers, the same limitation any LAN "Find Game" list has. For anything beyond a single LAN, fall back to `network.connect(ip, port)` with a manually shared IP.

### 19.2 Object sync

Add a **Networked** component (see §5) to anything that should look the same everywhere — players, projectiles, pickups. The host broadcasts its transform ~20×/sec; clients smooth toward it. On a client, an object with this component generally shouldn't also have `physics_enabled` actively driving it locally — let the network do the moving there.

```python
net = self.get_component("Networked")
if network.local_id == net.owner_id:
    # this is MY player — read local input here
```

### 19.3 Networked variables

Add `networked=True` to any `prop()` and every write auto-broadcasts:

```python
hp = prop("hp", 100, "int", "Health", networked=True)

def on_update(dt):
    if took_damage:
        self.props["hp"] -= 10   # every connected machine sees this update
```

### 19.4 RPCs

Call a function on every connected machine (or route a decision through the host):

```python
network.rpc("player_scored", "Alice", 10)          # target="all" is default
def on_player_scored(name, amount):
    game.increment("score", amount)

network.rpc("buy_item", item_id, target="host")     # only the host decides
```

### 19.5 Host-only spawning

```python
enemy = network.spawn("EnemyTemplate", x=200, y=100)
network.despawn(enemy)   # or network.despawn("EnemyTemplate_copy")
```

Use this (instead of the plain `spawn()`) for anything that needs to exist identically on every connected machine — it replicates with the exact same name so Networked-component sync (which matches by name) lines up.

**Note:** this is TCP/JSON over a LAN-friendly transport, host-authoritative, with no client-side prediction — a solid foundation for co-op/small multiplayer, not built for internet-scale matchmaking with hundreds of players. Host discovery (`discover_hosts`/`auto_connect`) is LAN-only for the same reason.

---

## 20. Utility Classes: Vector2, StateMachine, ObjectPool

### 20.1 Vector2

```python
d = Vector2(self.x, self.y) - Vector2(target.x, target.y)
if d.length() < 50:
    ...
direction = d.normalized()
self.x += direction.x * SPEED * dt

Vector2.zero, Vector2.one, Vector2.up, Vector2.down, Vector2.left, Vector2.right
a.lerp(b, 0.1)       # move 10% of the way from a to b
a.distance_to(b)
a.dot(b)
a.angle()            # radians
Vector2.from_angle(radians, length=1.0)
```

### 20.2 StateMachine

```python
sm = StateMachine("idle")
sm.add("idle",   on_enter=enter_idle,   on_update=update_idle)
sm.add("attack", on_enter=enter_attack, on_update=update_attack, on_exit=exit_attack)

def on_update(dt):
    sm.update(dt)
    if input.key("space"):
        sm.transition("attack")

def enter_idle():
    self.animator.play("idle")
```

### 20.3 ObjectPool

For bullet-hell shooters or anything spawning lots of short-lived copies — pre-creates a batch once (hidden) instead of creating/destroying every frame:

```python
pool = ObjectPool("BulletTemplate", size=20)

def on_update(dt):
    if input.key("space"):
        b = pool.get(self.x, self.y)
        if b:
            b.velocity_x = 400

def on_collision_enter(other, side):
    if other.name.startswith("BulletTemplate"):
        pool.release(other)
```

---

## 21. The Asset Library

One place for everything reusable: Images, Audio, Fonts, Animations, Prefabs, and Scripts — plus a Favorites tab aggregating starred items across all of them, and search. Open it with the **Assets** button or **F4**; the Script Editor also has its own **📦 Assets** button (and F4 works there too), so you can pull a saved snippet out of the library without closing the script you're editing. Select an object first so the library knows what to assign a click to (a Sprite's image, a UI element's background texture/font, an AudioSource's file, an animation clip, or a script snippet). On the Scripts tab, **Insert** drops the snippet at the cursor of the open editor — or, if no editor is open, it opens the selected object's script with the snippet already in place (then click **Apply** to keep it).

---

## 22. Full Example: A Tiny Platformer Player

```python
SPEED = 220
JUMP_SPEED = -420

def on_start():
    hp = prop("hp", 100, "int", "Health", networked=True)
    self.animator.play("idle")

def on_update(dt):
    moving = False
    if input.action("move_left"):
        self.x -= SPEED * dt
        self.animator.play("run")
        self._flip = True
        moving = True
    elif input.action("move_right"):
        self.x += SPEED * dt
        self.animator.play("run")
        self._flip = False
        moving = True

    if not moving and self.velocity_y == 0:
        self.animator.play("idle")
    self.animator.set_flip(h=getattr(self, "_flip", False))

    if input.action_pressed("jump") and self.velocity_y == 0:
        self.velocity_y = JUMP_SPEED
        audio.play("sounds/jump.wav")

def on_collision_enter(other, side):
    if other.name == "Coin":
        destroy(other)
        emit("score_changed", 10)
        audio.play("sounds/coin.wav")
    elif other.name == "Spike" and side != "bottom":
        self.props["hp"] -= 10
        if self.props["hp"] <= 0:
            world.restart()

def on_score_changed(amount):
    game.increment("score", amount)
    label = world.find("ScoreLabel")
    if label:
        label.text = f"Score: {game.get('score', 0)}"
```

---

## 23. Common Pitfalls & Troubleshooting

- **My script edit while playing disappeared when I stopped.** It shouldn't — code you Apply in the Script Editor always survives Stop. If a numeric `prop` value you tweaked live reverted, that's expected: click **Save Live** in the Properties panel before stopping if you want that to stick.
- **My object teleported to a weird position when I resized it.** Check whether you meant to edit `x`/`y` (top-left) vs. `center_x`/`center_y`.
- **Two physics objects pass through each other.** Confirm both have `physics_enabled` off/on as intended — two moving (physics-enabled) objects don't push each other apart, only a moving object against a static one does. Also check Collider layers aren't excluding each other.
- **My collision callback never fires.** Make sure both objects have `collidable = True` and aren't UI objects or the Camera (those never participate in collision), and that a Collider layer mismatch isn't the cause.
- **A `prop()` I declared doesn't show in the Properties panel.** It only appears once the engine can statically see the call in your script text — make sure the arguments (name/default/type/label) are literal values, not computed from a variable, if you want it visible before pressing Play. It'll still work fine once Play starts either way.
- **My multiplayer object jitters/teleports on clients.** Make sure it does NOT also have `physics_enabled` actively simulating on the client — let the Networked component's interpolation be the only thing moving it there.
- **`network.discover_hosts()`/`auto_connect()` finds nothing.** Confirm the host has actually called `network.host()` first (discovery only works while a host is listening), that both machines are on the same LAN/subnet, and that no firewall is blocking UDP broadcast traffic. Discovery never crosses the internet or most routers — fall back to `network.connect(ip, port)` with a manually shared IP if it can't find anything.
- **A World Script and an object with a similar name are getting confused.** World Scripts live in a totally separate list — they never collide with object names, but keep names descriptive so your Console logs stay readable.

---

Happy building. If a feature you need isn't covered above, the engine's own docstrings (top of each `.py` file) go into more implementation detail than this guide does — this file is the map, the source is the territory.
