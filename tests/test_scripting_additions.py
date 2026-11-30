"""Tests for the scripting additions: runtime object creation, scene-data
handoff, wait()/start_sequence() coroutine sugar, vec() alias, and
world.find_nearest(). Runtime is wired exactly like test_starter.py."""

import builtins as _bt

import pytest

from game_state import GameState
from time_tracker import TimeTracker
from tween import TweenManager
from timers import TimerManager
from save_data import SaveData
from physics import PhysicsEngine
from scripting import ScriptRunner

from build_starter import build_world


def _wire_runtime(tmp_path, world):
    physics = PhysicsEngine()
    physics.start()
    tweens = TweenManager()
    tweens.start()
    timers = TimerManager()
    timers.start()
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
    _bt._engine_scene_data = None
    _bt._engine_scene_switch_data = None
    _bt._engine_scene_switch_request = None
    _bt._engine_restart_request = False
    _bt._engine_quit_request = False

    scripts.start(world)

    def cleanup():
        for name in ("_engine_physics", "_engine_tweens", "_engine_timers",
                     "_engine_save", "_engine_game", "_engine_world",
                     "_engine_scripts", "_engine_time", "_engine_scene_data",
                     "_engine_scene_switch_data", "_engine_scene_switch_request"):
            setattr(_bt, name, None)

    return physics, scripts, tweens, timers, time_tracker, logs, cleanup


@pytest.fixture
def game(tmp_path):
    world = build_world()
    phys, scripts, tweens, timers, tt, logs, cleanup = _wire_runtime(tmp_path, world)
    yield {
        "world": world, "physics": phys, "scripts": scripts, "tweens": tweens,
        "timers": timers, "time": tt, "logs": logs,
    }
    cleanup()


def _tick(game, frames, dt=1 / 60):
    for _ in range(frames):
        scaled = game["time"].tick(dt)
        game["scripts"].update(scaled)
        game["tweens"].update(scaled)
        game["timers"].update(scaled)
        game["physics"].update(game["world"], scaled, game["scripts"])


def _error_logs(logs):
    return [lg for lg in logs if isinstance(lg, (list, tuple))
            and len(lg) and "error" in str(lg)]


def _obj(game, name):
    return next(o for o in game["world"].objects if o.name == name)


# ─── vec() builtin ───────────────────────────────────────────────────────────

def test_vec_builtin_is_vector2(game):
    from vector import Vector2
    inst = game["scripts"].get_instance(_obj(game, "Player"))
    v = inst._globals["vec"](1, 2)
    assert isinstance(v, Vector2)
    assert v.distance_to(Vector2(1, 5)) == 3
    assert v.lerp(Vector2(1, 4), 0.5).y == 3.0

    winst = next(i for i in game["scripts"]._instances if i._obj is None)
    assert "vec" in winst._globals


# ─── Runtime object creation ─────────────────────────────────────────────────

def test_create_part_adds_object_with_script(game):
    world = game["world"]
    proxy = game["scripts"]._world_proxy
    wall = proxy.create_part(10, 10, 60, 20, name="Wall", color=(10, 20, 30),
                             script="def on_start():\n    print('wall alive')")
    assert wall is not None
    assert wall.name == "Wall"
    wall_raw = object.__getattribute__(wall, "_obj")
    assert wall_raw in world.objects
    assert wall.color == (10, 20, 30)
    assert any("wall alive" in str(lg) for lg in game["logs"])
    assert _error_logs(game["logs"]) == []
    assert game["scripts"].get_instance(wall_raw) is not None


def test_create_part_auto_renames_duplicates(game):
    proxy = game["scripts"]._world_proxy
    a = proxy.create_part(0, 0, 10, 10, name="Fence")
    b = proxy.create_part(0, 0, 10, 10, name="Fence")
    c = proxy.create_part(0, 0, 10, 10, name="Fence")
    names = {o.name for o in game["world"].objects if o.name.startswith("Fence")}
    assert names == {"Fence", "Fence_1", "Fence_2"}


def test_create_sprite_and_label(game):
    proxy = game["scripts"]._world_proxy
    bullet = proxy.create_sprite(100, 100, 32, 32, name="Bullet", image_path="bullet.png")
    assert bullet.name == "Bullet"
    assert bullet.object_type == "Sprite"
    raw = object.__getattribute__(bullet, "_obj")
    assert raw.image_path == "bullet.png"

    score = proxy.create_label(5, 5, 200, 30, name="ScoreText", text="0", font_size=24,
                               text_color=(255, 255, 0))
    assert score.object_type == "UILabel"
    assert score.text == "0"
    assert score.font_size == 24
    assert score.text_color == (255, 255, 0)
    assert score.align == "left"
    assert object.__getattribute__(score, "_obj") in game["world"].objects


# ─── find_nearest ────────────────────────────────────────────────────────────

def test_find_nearest_returns_closest_and_honors_exclude(game):
    proxy = game["scripts"]._world_proxy
    world = game["world"]

    # Player itself is the closest Part, then its exclusion reveals the next
    player = _obj(game, "Player")
    me = proxy.find_nearest(player.x, player.y, object_type="Part")
    assert object.__getattribute__(me, "_obj") is player

    other = proxy.find_nearest(player.x, player.y, object_type="Part", exclude=me)
    other_raw = object.__getattribute__(other, "_obj")
    assert other_raw is not player

    # Filter by name
    coin = proxy.find_nearest(player.x, player.y, name="Coin_1", )
    coin_raw = object.__getattribute__(coin, "_obj")
    assert coin_raw.name == "Coin_1"
    assert coin_raw in world.objects


def test_find_nearest_none_when_nothing_matches(game):
    proxy = game["scripts"]._world_proxy
    assert proxy.find_nearest(0, 0, name="NoSuchObjectEver") is None


# ─── Scene data handoff ──────────────────────────────────────────────────────

def test_load_scene_queues_data_and_scene_data_reads_it(game):
    proxy = game["scripts"]._world_proxy
    assert proxy.scene_data is None

    proxy.load_scene("Level 2", data={"level": 2, "health": 7})
    assert _bt._engine_scene_switch_request == "Level 2"
    assert _bt._engine_scene_switch_data == {"level": 2, "health": 7}
    # The engine moves switch→current (see Engine._switch_scene); until then
    # the receiving scene hasn't started so scene_data is still None.
    assert proxy.scene_data is None


def test_scene_data_available_in_new_scene_on_start(game):
    proxy = game["scripts"]._world_proxy
    world = game["world"]

    ws = world.add_world_script(name="LevelReader")
    ws.script = "def on_start():\n    game.set('seen', world.scene_data or {'none': True})"

    proxy.load_scene("Level 2", data={"level": 2})
    # Simulate Engine._switch_scene's handoff step
    _bt._engine_scene_data = _bt._engine_scene_switch_data
    _bt._engine_scene_switch_data = None

    game["scripts"].start(world)   # runs on_start() for LevelReader
    assert _bt._engine_game.get("seen") == {"level": 2}


# ─── wait() / start_sequence() ───────────────────────────────────────────────

def _add_sequence_world_script(world, body):
    ws = world.add_world_script(name="SeqTest")
    ws.script = (
        "def on_start():\n"
        "    start_sequence(main())\n"
        f"{body}"
    )
    return ws


def test_start_sequence_advances_through_waits(game):
    game["world"].world_scripts[:] = []

    main_fn = (
        "def main():\n"
        "    phases = game.get('phases', None)\n"
        "    if phases is None:\n"
        "        phases = []\n"
        "        game.set('phases', phases)\n"
        "    phases.append('begin')\n"
        "    yield wait(0.1)\n"
        "    phases.append('mid')\n"
        "    yield wait(0.1)\n"
        "    phases.append('end')\n"
    )
    ws = game["world"].add_world_script(name="SeqTest")
    ws.script = "def on_start():\n    start_sequence(main())\n" + main_fn

    game["scripts"].start(game["world"])

    _tick(game, 1)
    assert _bt._engine_game.get("phases") == ["begin"]

    _tick(game, 30)
    assert _bt._engine_game.get("phases") == ["begin", "mid", "end"]
    assert _error_logs(game["logs"]) == []


def test_cancel_sequence_stops_advance(game):
    game["world"].world_scripts[:] = []

    main_fn = (
        "def main():\n"
        "    game.set('count', 0)\n"
        "    yield wait(0.5)\n"
        "    game.set('count', 1)\n"
        "    yield wait(0.5)\n"
        "    game.set('count', 2)\n"
    )
    ws = game["world"].add_world_script(name="SeqTest")
    ws.script = (
        "def on_start():\n"
        "    global _seq\n"
        "    _seq = start_sequence(main())\n"
        "    game.set('cancelled', False)\n"
        f"{main_fn}\n"
        "def on_update(dt):\n"
        "    if game.get('cancelled'):\n"
        "        cancel_sequence(_seq)\n"
    )
    game["scripts"].start(game["world"])

    _tick(game, 5)
    assert _bt._engine_game.get("count") == 0
    _bt._engine_game.set("cancelled", True)
    _tick(game, 60)
    assert _bt._engine_game.get("count") == 0   # cancelled — never reached 2