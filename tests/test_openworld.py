"""Headless integration test: an Echo-Wilds-style open world built from
the Tier-1 engine features — streaming tilemap + math.fbm terrain +
per-tile solids + move_actor.

This is the acceptance test for the milestone: sandboxed scripts must be
able to generate infinite deterministic terrain, collide with it, and
slide along it, using only the public API."""

import builtins as _bt

import pytest

from game_state import GameState
from time_tracker import TimeTracker
from tween import TweenManager
from timers import TimerManager
from save_data import SaveData
from physics import PhysicsEngine, move_actor
from scripting import ScriptRunner, ObjectProxy
from objects import Part, Tilemap


TILE = 32
WINDOW = 64  # tiles

MANAGER_SCRIPT = f"""
tm = None

def on_start():
    global tm
    tm = world.find("Terrain")

def on_update(dt):
    if tm is None:
        return
    hero = world.find("Hero")
    if hero is None:
        return
    if tm.stream(hero.x, hero.y):
        oc, orow = tm.origin_col, tm.origin_row
        cols, rows = tm.columns, tm.rows
        for rr in range(orow, orow + rows):
            for cc in range(oc, oc + cols):
                if tm.get_tile(cc, rr) == -1:
                    n = math.fbm(cc * 0.08, rr * 0.08, 7)
                    tid = 1 if n < 0.45 else 2
                    tm.set_tile(cc, rr, tid)
                    tm.set_solid(cc, rr, n > 0.85)
"""

HERO_SCRIPT = """
def on_update(dt):
    self.move_actor(120.0 * dt, 0.0)
"""


def _build_world():
    world_objects = []
    from world import World
    w = World()
    tm = Tilemap(name="Terrain", x=0, y=0, columns=WINDOW, rows=WINDOW, tile_size=TILE)
    tm.streaming = True
    tm.chunk_size = 16
    tm.tile_collision = True
    w.objects.append(tm)
    hero = Part(name="Hero", x=100, y=100, width=24, height=24)
    hero.script = HERO_SCRIPT
    w.objects.append(hero)
    mgr = Part(name="Manager", x=-1000, y=-1000, width=1, height=1)
    mgr.script = MANAGER_SCRIPT
    w.objects.append(mgr)
    return w


def _wire(tmp_path, world):
    physics = PhysicsEngine(); physics.start()
    tweens = TweenManager(); tweens.start()
    timers = TimerManager(); timers.start()
    time_tracker = TimeTracker()
    save_data = SaveData(tmp_path)
    logs = []
    scripts = ScriptRunner(lambda *a, **k: logs.append(a))
    _bt._engine_physics = physics
    _bt._engine_tweens = tweens
    _bt._engine_timers = timers
    _bt._engine_save = save_data
    _bt._engine_game = GameState()
    _bt._engine_world = world
    _bt._engine_scripts = scripts
    _bt._engine_time = time_tracker
    _bt._engine_restart_request = False
    _bt._engine_quit_request = False
    _bt._engine_scene_switch_request = None
    scripts.start(world)

    def cleanup():
        for name in ("_engine_physics", "_engine_tweens", "_engine_timers",
                     "_engine_save", "_engine_game", "_engine_world",
                     "_engine_scripts", "_engine_time"):
            setattr(_bt, name, None)
    return physics, scripts, tweens, timers, time_tracker, logs, cleanup


def _run(physics, scripts, tweens, timers, tt, world, frames, dt=1 / 60):
    for _ in range(frames):
        scaled = tt.tick(dt)
        scripts.update(scaled)
        tweens.update(scaled)
        timers.update(scaled)
        physics.update(world, scaled, scripts)


@pytest.fixture
def game(tmp_path):
    world = _build_world()
    phys, scripts, tweens, timers, tt, logs, cleanup = _wire(tmp_path, world)
    yield {
        "world": world, "physics": phys, "scripts": scripts, "tweens": tweens,
        "timers": timers, "time": tt, "logs": logs,
    }
    cleanup()


def _tilemap(world):
    return next(o for o in world.objects if o.object_type == "Tilemap")


def _count_filled(tm):
    return sum(1 for t in tm.layers[0]["tile_data"] if t != -1)


def test_streams_and_generates_terrain(game):
    _run(game["physics"], game["scripts"], game["tweens"], game["timers"],
         game["time"], game["world"], 3)
    tm = _tilemap(game["world"])
    assert tm.origin_col != 0 or tm.origin_row != 0   # window recentered
    filled = _count_filled(tm)
    assert filled > 1000                              # terrain generated
    # Window follows the hero (still near start)
    hero = next(o for o in game["world"].objects if o.name == "Hero")
    cx = tm.x + tm.width / 2
    cy = tm.y + tm.height / 2
    assert abs(cx - hero.x) < TILE * 8
    assert abs(cy - hero.y) < TILE * 8


def test_generation_is_deterministic(tmp_path):
    tiles_a = []
    tiles_b = []
    for bucket in (tiles_a, tiles_b):
        world = _build_world()
        phys, scripts, tweens, timers, tt, logs, cleanup = _wire(tmp_path, world)
        try:
            _run(phys, scripts, tweens, timers, tt, world, 3)
            tm = _tilemap(world)
            bucket.extend(tm.layers[0]["tile_data"])
        finally:
            cleanup()
    assert tiles_a == tiles_b


def test_hero_walks_and_slides_on_generated_terrain(game):
    _run(game["physics"], game["scripts"], game["tweens"], game["timers"],
         game["time"], game["world"], 3)
    tm = _tilemap(game["world"])
    hero = next(o for o in game["world"].objects if o.name == "Hero")
    x0 = hero.x
    _run(game["physics"], game["scripts"], game["tweens"], game["timers"],
         game["time"], game["world"], 30)
    # The HERO script moves it right every frame; either it advanced
    # (open ground) or it's pinned against a generated solid — both
    # must leave it INSIDE the window and never inside a solid cell.
    assert hero.x >= x0
    assert not tm.is_solid_world(hero.x + 1, hero.y + 1)
    assert not tm.is_solid_world(hero.x + hero.width - 1,
                                 hero.y + hero.height - 1)


def test_world_blocked_agrees_with_solids(game):
    _run(game["physics"], game["scripts"], game["tweens"], game["timers"],
         game["time"], game["world"], 3)
    tm = _tilemap(game["world"])
    from scripting import WorldProxy
    proxy = WorldProxy(game["world"])
    checked = 0
    for rr in range(tm.origin_row, tm.origin_row + tm.rows, 4):
        for cc in range(tm.origin_col, tm.origin_col + tm.columns, 4):
            px = cc * TILE + TILE // 2
            py = rr * TILE + TILE // 2
            assert proxy.blocked(px, py) == tm.is_solid(cc, rr)
            checked += 1
    assert checked > 0


def test_move_actor_into_generated_wall(game):
    _run(game["physics"], game["scripts"], game["tweens"], game["timers"],
         game["time"], game["world"], 3)
    tm = _tilemap(game["world"])
    # Find a solid cell adjacent to a non-solid one
    solid = None
    for rr in range(tm.origin_row, tm.origin_row + tm.rows):
        for cc in range(tm.origin_col, tm.origin_col + tm.columns):
            if tm.is_solid(cc, rr) and not tm.is_solid(cc - 1, rr):
                solid = (cc, rr)
                break
        if solid:
            break
    if solid is None:
        pytest.skip("noise produced no left-edge wall this seed")
    cc, rr = solid
    hero = Part(name="Probe", x=(cc - 1) * TILE + 2, y=rr * TILE + 2,
                width=24, height=24)
    game["world"].objects.append(hero)
    move_actor(game["world"], hero, TILE, 0)   # shove right into the wall
    assert hero.x + hero.width <= cc * TILE + 1e-6
