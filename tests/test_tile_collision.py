"""Tests for per-tile collision: solid cells, move_actor slide, physics
push-out, raycast, world.blocked."""

import pytest

from objects import Tilemap, Part
from physics import PhysicsEngine, move_actor, tiles_block_rect


def _solid_grid(cols=16, rows=16, ts=32, wall_col=8):
    """A tilemap with a full-height solid wall at world column
    `wall_col`, origin at 0."""
    tm = Tilemap(x=0, y=0, columns=cols, rows=rows, tile_size=ts)
    tm.tile_collision = True
    for r in range(rows):
        tm.set_solid(wall_col, r, True)
    return tm


# ─── Solid flags ─────────────────────────────────────────────────────────────

def test_set_and_is_solid(world):
    tm = _solid_grid()
    world.objects.append(tm)
    assert tm.is_solid(8, 0) is True
    assert tm.is_solid(7, 0) is False
    tm.set_solid(8, 0, False)
    assert tm.is_solid(8, 0) is False


def test_is_solid_world_point(world):
    tm = _solid_grid(ts=32)
    world.objects.append(tm)
    # Column 8 covers px 256..288
    assert tm.is_solid_world(260, 100) is True
    assert tm.is_solid_world(100, 100) is False


def test_off_map_not_solid(world):
    tm = _solid_grid()
    world.objects.append(tm)
    assert tm.is_solid(-5, -5) is False
    assert tm.is_solid(999, 999) is False


def test_solid_serialization_round_trip(world):
    tm = _solid_grid()
    from objects import object_from_dict
    tm2 = object_from_dict(tm.to_dict())
    assert tm2.is_solid(8, 5) is True
    assert tm2.is_solid(7, 5) is False


def test_solids_survive_stream_recenter():
    tm = Tilemap(x=0, y=0, columns=32, rows=32, tile_size=16)
    tm.streaming = True
    tm.chunk_size = 16
    tm.tile_collision = True
    tm.stream(0, 0)
    tm.set_solid(0, 0, True)
    tm.set_solid(5, 5, True)
    tm.stream(256, 256)           # recenter; both cells still in overlap
    assert tm.is_solid(0, 0) is True
    assert tm.is_solid(5, 5) is True


# ─── world.blocked / tiles_block_rect ───────────────────────────────────────

def test_world_blocked_via_proxy(world):
    from scripting import WorldProxy
    tm = _solid_grid(ts=32)
    world.objects.append(tm)
    proxy = WorldProxy(world)
    assert proxy.blocked(260, 100) is True
    assert proxy.blocked(100, 100) is False


def test_tile_collision_off_means_never_blocked(world):
    tm = _solid_grid()
    tm.tile_collision = False
    world.objects.append(tm)
    assert tiles_block_rect(world, 260, 100, 10, 10) is False


# ─── move_actor ─────────────────────────────────────────────────────────────

def test_move_actor_blocked_by_wall(world):
    tm = _solid_grid(ts=32)          # wall column 8 → px 256..288
    world.objects.append(tm)
    p = Part(name="hero", x=200, y=100, width=24, height=24)
    world.objects.append(p)
    # Move right into the wall: 200 + 40 = 240, right edge 264 crosses 256
    x, y = move_actor(world, p, 40, 0)
    assert x == 200                  # rejected — would enter the wall
    assert y == 100
    # Smaller step that still fits stays allowed
    x, y = move_actor(world, p, 20, 0)
    assert x == 220                  # right edge 244 < 256, clear


def test_move_actor_slides_along_wall(world):
    """Diagonal move into a wall: X rejected, Y still applies → slide."""
    tm = _solid_grid(ts=32)
    world.objects.append(tm)
    p = Part(name="hero", x=220, y=100, width=24, height=24)
    world.objects.append(p)
    x, y = move_actor(world, p, 50, 40)
    assert x == 220                  # X blocked
    assert y == 140                  # Y free
    # Next frame pure-down also free, pure-right still blocked
    x, y = move_actor(world, p, 0, 30)
    assert y == 170
    x, y = move_actor(world, p, 40, 0)
    assert x == 220


def test_move_actor_open_ground(world):
    tm = _solid_grid(ts=32)
    world.objects.append(tm)
    p = Part(name="hero", x=10, y=10, width=24, height=24)
    world.objects.append(p)
    x, y = move_actor(world, p, 30, 20)
    assert (x, y) == (40, 30)


def test_move_actor_through_proxy(world):
    tm = _solid_grid(ts=32)
    world.objects.append(tm)
    p = Part(name="hero", x=200, y=100, width=24, height=24)
    world.objects.append(p)
    import builtins
    old = getattr(builtins, "_engine_world", None)
    builtins._engine_world = world
    try:
        from scripting import ObjectProxy
        proxy = ObjectProxy(p)
        proxy.move_actor(40, 0)
        assert p.x == 200                       # blocked by the wall
        assert proxy.move_actor(0, 10) == (200.0, 110.0)
    finally:
        builtins._engine_world = old


# ─── PhysicsEngine push-out ─────────────────────────────────────────────────

def test_physics_circle_pushed_out_of_tile(world, physics):
    tm = _solid_grid(ts=32)
    world.objects.append(tm)
    # Circle actor overlapping the wall (col 8 = px 256..288)
    p = Part(name="ball", x=250, y=100, width=20, height=20)
    p.shape = "circle"
    p.physics_enabled = True
    p.collidable = True
    world.objects.append(p)
    physics.update(world, 1 / 60, None)
    # Circle (center 260, r 10) inside the tile → pushed clear
    assert p.x + p.width <= 256 + 1e-6 or p.x >= 288 - 1e-6


def test_physics_rect_pushed_out_of_tile(world, physics):
    tm = _solid_grid(ts=32)
    world.objects.append(tm)
    p = Part(name="box", x=260, y=100, width=20, height=20)
    p.physics_enabled = True
    p.collidable = True
    world.objects.append(p)
    physics.update(world, 1 / 60, None)
    assert p.x + p.width <= 256 + 1e-6 or p.x >= 288 - 1e-6


def test_physics_rests_on_tile_floor(world, physics):
    """A gravity actor lands on a solid tile row and stays there."""
    tm = Tilemap(x=0, y=0, columns=16, rows=16, tile_size=32)
    tm.tile_collision = True
    for c in range(16):
        tm.set_solid(c, 10, True)            # floor row → px y 320..352
    world.objects.append(tm)
    world.gravity = 900.0
    p = Part(name="player", x=100, y=280, width=20, height=20)
    p.physics_enabled = True
    p.collidable = True
    world.objects.append(p)
    for _ in range(120):
        physics.update(world, 1 / 60, None)
    assert p.y + p.height == pytest.approx(320, abs=0.5)
    assert p.velocity_y == 0


def test_no_tilemaps_no_crash(world, physics):
    p = Part(name="lonely", x=0, y=0, width=10, height=10)
    p.physics_enabled = True
    world.objects.append(p)
    physics.update(world, 1 / 60, None)
    # Falls under default gravity, nothing blocks
    assert p.y > 0


# ─── Raycast ────────────────────────────────────────────────────────────────

def test_raycast_hits_solid_tile(world, physics):
    tm = _solid_grid(ts=32)          # wall col 8 → px 256..288
    world.objects.append(tm)
    physics.update(world, 1 / 60, None)   # binds physics to the world
    hit, hx, hy, dist = physics.raycast(100, 100, 1, 0, 500)
    assert hit is tm
    assert hx == pytest.approx(256, abs=1.0)
    assert dist == pytest.approx(156, abs=1.0)


def test_raycast_misses_open_tile(world, physics):
    tm = _solid_grid(ts=32)
    world.objects.append(tm)
    tm.set_solid(8, 0, False)
    # Row 3 (py 96..128 contains 100) — clear the wall for that row too
    tm.set_solid(8, 3, False)
    physics.update(world, 1 / 60, None)
    hit, hx, hy, dist = physics.raycast(100, 100, 1, 0, 500)
    # May hit other world objects (none) → no hit
    assert hit is None


def test_raycast_respects_tile_collision_flag(world, physics):
    tm = _solid_grid(ts=32)
    tm.tile_collision = False
    world.objects.append(tm)
    physics.update(world, 1 / 60, None)
    hit, hx, hy, dist = physics.raycast(100, 100, 1, 0, 500)
    assert hit is None
