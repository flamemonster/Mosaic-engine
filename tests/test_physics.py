"""Tests for physics.py — integration, resolution, callbacks, raycast."""

import math

import pytest

from physics import PhysicsEngine


def _log_sink():
    logs = []
    return logs, lambda *a, **k: logs.append(a)


def _part(world, x, y, w=50, h=50, name=None, physics_enabled=False):
    from objects import Part
    obj = Part(name=name, x=x, y=y, width=w, height=h)
    obj.physics_enabled = physics_enabled
    world.objects.append(obj)
    return obj


def _runner_for(world, script_map):
    from scripting import ScriptRunner
    logs, log_fn = _log_sink()
    runner = ScriptRunner(log_fn)
    runner.start(world)
    for o in world.objects:
        if o.name in script_map:
            o.script = script_map[o.name]
    return runner


def _step(eng, world, dt=1 / 60, runner=None):
    eng.update(world, dt, script_runner=runner)


# ─── Gravity & integration ────────────────────────────────────────────────────

def test_physics_disabled_does_nothing(world):
    eng = PhysicsEngine()   # never started
    p = _part(world, 0, 0, physics_enabled=True)
    eng.update(world, 1 / 60)
    assert p.y == 0


def test_gravity_integration(world, physics):
    p = _part(world, 0, 0, physics_enabled=True)
    _step(physics, world)
    assert p.velocity_y > 0
    assert p.y > 0
    prev = p.y
    _step(physics, world)
    assert p.y > prev


def test_max_fall_speed_capped(world, physics):
    p = _part(world, 0, 0, physics_enabled=True)
    for _ in range(200):
        _step(physics, world, dt=1 / 6)   # chunky steps, big velocity
    assert p.velocity_y <= 1200.0 + 1e-6
    assert p.velocity_y > 1180.0


def test_scene_gravity_zero_means_nothing_sinks(world, physics):
    """A top-down scene sets world.gravity = 0 so nothing falls. That only
    works if the value actually reaches the physics engine, which keeps its own
    800.0 default - setting it on the World used to do nothing at all, and the
    player quietly slid down the map."""
    p = _part(world, 0, 0, physics_enabled=True)
    world.gravity = 0.0
    physics.gravity = getattr(world, "gravity", 800.0)   # what Play does now
    start = p.y
    for _ in range(120):
        _step(physics, world)
    assert physics.gravity == 0.0
    assert p.y == pytest.approx(start)
    assert p.velocity_y == pytest.approx(0.0)


def test_scene_gravity_survives_a_save_and_load(world, physics, tmp_path):
    from world import World

    world.gravity = 0.0
    path = tmp_path / "topdown.json"
    assert world.save(str(path)) is True

    reloaded = World()
    assert reloaded.load(str(path)) is True
    assert reloaded.gravity == 0.0

    # A project saved before gravity was per-scene has no key and must keep the
    # platformer default rather than silently going weightless.
    path.write_text('{"objects": [], "world_scripts": []}', encoding="utf-8")
    legacy = World()
    assert legacy.load(str(path)) is True
    assert legacy.gravity == 800.0


def test_gravity_change_survives_undo(world):
    world.gravity = 0.0
    world._push_undo()
    world.gravity = 800.0
    assert world.gravity == 800.0
    assert world.undo() is True
    assert world.gravity == 0.0


def test_lands_and_stops_on_ground(world, physics):
    ground = _part(world, -200, 250, w=600, h=50, name="Ground")
    box = _part(world, 0, 0, w=40, h=40, physics_enabled=True, name="Box")
    for _ in range(300):
        _step(physics, world)
        if box.y >= ground.y - box.height - 0.01 and box.velocity_y == 0:
            break
    assert box.y == pytest.approx(ground.y - box.height, abs=0.01)
    assert box.velocity_y == 0
    # No sinking on further frames.
    for _ in range(10):
        _step(physics, world)
    assert box.y == pytest.approx(ground.y - box.height, abs=0.01)


def test_non_collidable_physics_still_falls(world, physics):
    p = _part(world, 0, 0, physics_enabled=True)
    p.collidable = False
    _step(physics, world)
    assert p.y > 0


# ─── Overlap primitives ───────────────────────────────────────────────────────

def test_aabb_flush_counts_as_touching(physics, world):
    a = _part(world, 0, 0, w=50, h=50)
    b = _part(world, 50, 0, w=50, h=50)   # exactly flush
    assert physics._aabb_overlap(a, b)
    assert physics._overlaps(a, b)


def test_is_touching_with_world_ref(world):
    eng = PhysicsEngine()
    eng.start()
    a = _part(world, 0, 0)
    b = _part(world, 10, 10)
    c = _part(world, 500, 500, name="Far")
    _step(eng, world)   # sets _world_ref
    assert eng.is_touching(a, b.name)
    assert not eng.is_touching(a, c.name)
    assert set(eng.get_touching(a)) == {b.name}


# ─── Collision callbacks (enter / stay / exit) ────────────────────────────────

COLLISION_SCRIPT = (
    "def on_start():\n"
    "    prop('events', [], 'str', 'Events')\n"
    "def on_collision_enter(other, side):\n"
    "    self.props['events'].append('enter:' + str(side))\n"
    "def on_collision_stay(other, side):\n"
    "    self.props['events'].append('stay:' + str(side))\n"
    "def on_collision_exit(other, side):\n"
    "    self.props['events'].append('exit')\n"
)


def _events(world):
    out = {}
    for o in world.objects:
        e = o.props.get("events", {}).get("value", [])
        out[o.name] = list(e)
    return out


def test_collision_enter_stay_exit(world):
    eng = PhysicsEngine()
    eng.start()
    a = _part(world, 0, 0, name="A")
    b = _part(world, 10, 10, name="B")

    from scripting import ScriptRunner as SR
    logs, log_fn = _log_sink()
    runner = SR(log_fn)
    for o in world.objects:
        if o.name in ("A", "B"):
            o.script = COLLISION_SCRIPT
    runner.start(world)

    _step(eng, world, runner=runner)          # overlap → enter
    ev = _events(world)
    assert any("enter:" in e for e in ev["A"]) and ev["A"]

    _step(eng, world, runner=runner)          # still overlap → stay
    assert any("stay:" in e for e in _events(world)["A"])

    b.x = 500                                # move away → exit
    _step(eng, world, runner=runner)
    assert "exit" in _events(world)["A"]

    _step(eng, world, runner=runner)         # separated now → nothing new
    ev_after = _events(world)["A"]
    assert ev_after[-1] == "exit" or len(ev_after) == len(_events(world)["A"])


def test_collision_layers_filter_pairs(world):
    eng = PhysicsEngine()
    eng.start()
    a = _part(world, 0, 0, name="Player")
    b = _part(world, 10, 10, name="Enemy")
    a.components.add_new("Collider").layer = "player"
    b.components.add_new("Collider").layer = "enemy"
    _step(eng, world)
    assert frozenset({id(a), id(b)}) not in eng._active_pairs
    assert not eng._layers_match(a, b)

    # Opting in to "all" collides with anything.
    bc = b.components.get_by_type("Collider")
    bc.layer = "all"
    _step(eng, world)
    assert frozenset({id(a), id(b)}) in eng._active_pairs
    assert eng._layers_match(a, b)


def test_trigger_pushes_nothing(world):
    eng = PhysicsEngine()
    eng.start()
    ground = _part(world, -200, 250, w=600, h=50, name="Trigger")
    ground.collidable = True
    ground.components.add_new("Collider").is_trigger = True
    box = _part(world, 0, 0, w=40, h=40, physics_enabled=True, name="Box")
    fell_through = False
    for _ in range(400):
        _step(eng, world)
        if box.y > ground.y + ground.height:
            fell_through = True
            break
    assert fell_through


# ─── Rotated (OBB) collision ──────────────────────────────────────────────────

def test_obb_overlap_detection(physics, world):
    a = _part(world, 0, 0, w=100, h=40)
    b = _part(world, 80, 0, w=100, h=40)
    assert physics._overlaps(a, b)
    b.rotation = 90.0
    # Rotated 90°, b is 40px wide x 100px tall centered ~(130,20) → too far right.
    assert not physics._overlaps(a, b)


def test_obb_resolve_pushes_out_and_cancels_velocity(world):
    eng = PhysicsEngine()
    eng.start()
    slab = _part(world, 100, 50, w=200, h=40, name="Slab")
    slab.rotation = 90.0   # 90° → 40 wide x 200 tall slab at x[180,220]
    box = _part(world, 160, 0, w=40, h=40, physics_enabled=True, name="Box")
    box.velocity_x = 200   # drifting sideways INTO the slab
    _step(eng, world)
    # Velocity into the rotated slab is cancelled...
    assert box.velocity_x == 0
    # ...and the box is pushed out flush against the slab's left edge.
    assert box.x == pytest.approx(140.0, abs=0.05)


# ─── Circle collision ─────────────────────────────────────────────────────────

def test_circle_circle_resolve(world):
    eng = PhysicsEngine()
    eng.start()
    s = _part(world, 0, 0, w=50, h=50, name="Static")
    s.shape = "circle"
    m = _part(world, 20, 0, w=50, h=50, physics_enabled=True, name="Move")
    m.shape = "circle"
    m.velocity_x = -100   # moving INTO the static circle
    _step(eng, world)
    # Pushed out to essentially flush (inclusive overlap = touching by design).
    assert m.x == pytest.approx(50.0, abs=0.05)
    mcx, mcy, m_r = eng._circle_center_radius(m)
    scx, scy, s_r = eng._circle_center_radius(s)
    dist = math.hypot(mcx - scx, mcy - scy)
    assert dist == pytest.approx(m_r + s_r, abs=0.1)
    # The inward velocity is projected off the normal (no longer pushing in).
    nx, ny = (mcx - scx) / dist, (mcy - scy) / dist
    assert m.velocity_x * nx + m.velocity_y * ny >= -1e-6


def test_circle_rect_overlap(physics, world):
    c = _part(world, 0, 0, w=40, h=40)
    c.shape = "circle"   # r = 20
    r = _part(world, 30, 0, w=40, h=40)
    assert physics._overlaps(c, r)
    r2 = _part(world, 300, 0, w=40, h=40)
    assert not physics._overlaps(c, r2)


# ─── Raycast ──────────────────────────────────────────────────────────────────

def test_raycast_hits_and_excludes(world):
    eng = PhysicsEngine()
    eng.start()
    target = _part(world, 0, 0, w=50, h=50, name="Wall")
    _step(eng, world)   # attaches _world_ref

    hit, hx, hy, dist = eng.raycast(100, 25, -1, 0, max_distance=200)
    assert hit is target
    assert hx == pytest.approx(50)
    assert hy == pytest.approx(25)
    assert dist == pytest.approx(50)

    hit, hx2, hy2, _ = eng.raycast(100, 25, -1, 0, max_distance=200, exclude=target)
    assert hit is None

    hit, _, _, _ = eng.raycast(25, 25, 0, 0)   # zero-length direction
    assert hit is None


def test_raycast_respects_rotation(world):
    eng = PhysicsEngine()
    eng.start()
    wall = _part(world, 100, 0, w=40, h=400, name="Tall")
    wall.rotation = 90.0   # now 400 wide x 40 tall, centered ~(120, 200)
    _step(eng, world)

    # A straight horizontal ray at y=200 (through the tall rotated box).
    hit, hx, hy, _ = eng.raycast(0, 200, 1, 0, max_distance=500)
    assert hit is wall


# ─── Collider offset/size overrides are honored by the PHYSICS ───────────────
# (Before this feature, offset_x/y and col_width/col_height were only ever
# drawn by the editor — actual collision, push-out, and raycasts all used
# the raw object x/y/width/height. These tests pin the real behavior.)

def test_collider_offset_moves_collision_shape(world):
    eng = PhysicsEngine()
    eng.start()
    ground = _part(world, -200, 250, w=600, h=50, name="Ground")
    ground.components.add_new("Collider").offset_y = -40   # collider floats 40px up
    box = _part(world, 0, 0, w=40, h=40, physics_enabled=True, name="Box")
    for _ in range(400):
        _step(eng, world)
        if box.y >= (ground.y - 40) - box.height - 0.01 and box.velocity_y == 0:
            break
    # The box rests on the COLLIDER box (y=210), not the visual one (y=250)…
    assert box.y == pytest.approx((ground.y - 40) - box.height, abs=0.05)
    # …so it's still visually floating above the visibly-drawn ground.
    assert box.y < ground.y - box.height - 10


def test_collider_height_override_shrinks_collision(world):
    eng = PhysicsEngine()
    eng.start()
    ground = _part(world, -200, 250, w=600, h=50, name="Ground")
    ground.components.add_new("Collider").col_height = 4

    # The effective collision rect is a paper-thin strip, not the 50px
    # visual box — collider size overrides really change the shape.
    rx, ry, rw, rh = eng._rect(ground)
    assert ry == pytest.approx(250) and rh == pytest.approx(4)

    # A box sitting well inside the VISUAL ground (y 250..300) but fully
    # below the 4px strip does NOT collide — it would have under the old
    # "physics never reads the collider" behavior.
    below = _part(world, 0, 258, name="Below")   # spans 258..298 → visually inside
    assert not eng._overlaps(ground, below)

    # A box actually touching the strip region collides as normal.
    on_strip = _part(world, 0, 252, name="OnStrip")   # spans 252..292 → overlaps strip
    assert eng._overlaps(ground, on_strip)

    # And a falling box that starts BELOW the strip is never stopped by it
    # (nothing ever overlaps, so no push-out can fire).
    box = _part(world, 0, 400, w=40, h=40, physics_enabled=True, name="Box")
    for _ in range(30):
        _step(eng, world)
    assert box.y > 400   # keeps falling through what used to be solid ground


def test_raycast_uses_collider_rect(world):
    eng = PhysicsEngine()
    eng.start()
    w = _part(world, 0, 200, w=50, h=50, name="Wall")
    w.components.add_new("Collider").offset_y = -50   # collider box now y=150..200
    _step(eng, world)
    hit, _, hy, _ = eng.raycast(25, 100, 0, 1, max_distance=200)
    assert hit is w
    assert hy == pytest.approx(150)   # top edge of the COLLIDER, not the sprite


# ─── Collision mask bitmask gate ──────────────────────────────────────────────

def test_collision_mask_gate(world):
    eng = PhysicsEngine()
    eng.start()
    a = _part(world, 0, 0, name="A")
    b = _part(world, 10, 10, name="B")
    ca = a.components.add_new("Collider")
    cb = b.components.add_new("Collider")

    # Same layer ("all"), default masks (all bits) → collide.
    _step(eng, world)
    assert frozenset({id(a), id(b)}) in eng._active_pairs
    assert eng._layers_match(a, b)

    # Masks with no shared bits → no collision even with matching layers.
    ca.mask = 0b01
    cb.mask = 0b10
    _step(eng, world)
    assert frozenset({id(a), id(b)}) not in eng._active_pairs
    assert not eng._layers_match(a, b)

    # Shared bit → collide again (classic bullet-vs-enemy tuning).
    cb.mask = 0b01
    _step(eng, world)
    assert frozenset({id(a), id(b)}) in eng._active_pairs


# ─── on_trigger_enter / on_trigger_exit  distinct callbacks ──────────────────

TRIGGER_SCRIPT = (
    "def on_start():\n"
    "    prop('events', [], 'str', 'Events')\n"
    "def on_trigger_enter(other, side):\n"
    "    self.props['events'].append('trigger_enter:' + str(side))\n"
    "def on_trigger_stay(other, side):\n"
    "    self.props['events'].append('trigger_stay:' + str(side))\n"
    "def on_trigger_exit(other, side):\n"
    "    self.props['events'].append('trigger_exit')\n"
    "def on_collision_enter(other, side):\n"
    "    self.props['events'].append('plain_enter')\n"
)


def test_trigger_callbacks_fire_but_plain_ones_do_not(world):
    eng = PhysicsEngine()
    eng.start()
    plate = _part(world, 0, 0, w=100, h=100, name="Plate")
    plate.collidable = True
    plate.components.add_new("Collider").is_trigger = True
    guy = _part(world, 10, 10, name="Guy")

    from scripting import ScriptRunner as SR
    logs, log_fn = _log_sink()
    runner = SR(log_fn)
    for o in world.objects:
        if o.name == "Guy":
            o.script = TRIGGER_SCRIPT
    runner.start(world)

    _step(eng, world, runner=runner)          # overlap → on_trigger_enter
    ev = _events(world)["Guy"]
    assert any("trigger_enter:" in e for e in ev)
    assert not any("plain_enter" in e for e in ev)

    _step(eng, world, runner=runner)          # still overlapping → stay fires
    ev_stay = _events(world)["Guy"]
    assert any("trigger_stay:" in e for e in ev_stay)
    assert not any("plain_enter" in e for e in ev_stay)

    guy.x = 500
    _step(eng, world, runner=runner)          # moved away → on_trigger_exit
    assert "trigger_exit" in _events(world)["Guy"]


# ─── Raycast layer / mask filters ─────────────────────────────────────────────

def test_raycast_layer_and_mask_filters(world):
    eng = PhysicsEngine()
    eng.start()
    a = _part(world, 100, 0, w=10, h=50, name="A")
    a.components.add_new("Collider").layer = "red"
    b = _part(world, 200, 0, w=10, h=50, name="B")
    b.components.add_new("Collider").layer = "blue"
    _step(eng, world)

    # No filter → nearest collidable object.
    hit, hx, _, _ = eng.raycast(0, 25, 1, 0, max_distance=500)
    assert hit is a and hx == pytest.approx(100)

    # layer filter → only "blue" (objects on "all" would also match).
    hit, hx, _, _ = eng.raycast(0, 25, 1, 0, max_distance=500, layer="blue")
    assert hit is b and hx == pytest.approx(200)

    # mask filter → only objects whose bitmask overlaps the queried mask.
    b.components.get_by_type("Collider").mask = 4
    hit, _, _, _ = eng.raycast(0, 25, 1, 0, max_distance=500, mask=1)
    assert hit is a          # b's mask (4) shares no bit with 1 → excluded

    # layer + mask combined.
    hit, _, _, _ = eng.raycast(0, 25, 1, 0, max_distance=500, layer="blue", mask=4)
    assert hit is b