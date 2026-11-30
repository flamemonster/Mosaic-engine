"""Headless integration tests for the Skyfall Platformer project.

These wire up the runtime exactly like launcher.py's Player._start() does
(builtins._engine_* singletons, physics, script runner, tweens, timers, the
shared GameState and TimeTracker), then run the game's real scripts through
the engine and assert the game actually plays: the player lands, coins and
the goal register, enemies patrol, and falling costs a life.
"""

import builtins as _bt

import pytest

from game_state import GameState
from time_tracker import TimeTracker
from tween import TweenManager
from timers import TimerManager
from save_data import SaveData
from physics import PhysicsEngine
from scripting import ScriptRunner

from build_platformer import build_world


def _wire_runtime(tmp_path, world):
    """Mirror launcher.Player._start(): set the engine singletons, start
    physics and return everything a caller needs to tick frames."""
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


def _tick(physics, scripts, tweens, timers, time_tracker, world, frames=1, dt=1 / 60):
    for _ in range(frames):
        scaled = time_tracker.tick(dt)
        scripts.update(scaled)
        tweens.update(scaled)
        timers.update(scaled)
        physics.update(world, scaled, scripts)


def _error_logs(logs):
    return [lg for lg in logs if isinstance(lg, (list, tuple)) and len(lg) and "error" in str(lg)]


def _instances_with_scripts(runner):
    return [i for i in runner._instances if i._obj.object_type == "Part"]


# ─── Setup / wiring ──────────────────────────────────────────────────────────

@pytest.fixture
def game(tmp_path):
    world = build_world()
    phys, scripts, tweens, timers, tt, logs, cleanup = _wire_runtime(tmp_path, world)
    yield {
        "world": world, "physics": phys, "scripts": scripts, "tweens": tweens,
        "timers": timers, "time": tt, "logs": logs,
    }
    cleanup()


def _run(game, frames, dt=1 / 60):
    _tick(game["physics"], game["scripts"], game["tweens"], game["timers"],
          game["time"], game["world"], frames, dt)


def _obj(game, name):
    return next(o for o in game["world"].objects if o.name == name)


# ─── Tests ───────────────────────────────────────────────────────────────────

def test_project_builds_and_loads_round_trip(tmp_path):
    import json
    from world import World
    path = tmp_path / "Platformer.json"
    game = build_world()
    game.save(str(path))
    data = json.loads(path.read_text())
    assert len(data["objects"]) == 45
    assert data["world_scripts"][0]["name"] == "GameManager"

    loaded = World()
    assert loaded.load(str(path))
    assert len(loaded.objects) == 45
    assert any(o.name == "Player" and o.script for o in loaded.objects)
    assert any(ws.name == "GameManager" and ws.script for ws in loaded.world_scripts)


def test_scripts_compile_and_player_rests_on_ground(game):
    _run(game, 180)
    assert _error_logs(game["logs"]) == []

    for inst in game["scripts"]._instances:
        assert inst._valid, f"script on {inst._obj.name} was disabled"

    player = _obj(game, "Player")
    assert abs((player.y + player.height) - 560) < 5   # pinned on Ground1
    assert abs(player.x - 120) < 5                     # no input → didn't drift


def test_coin_collection_increments_score(game):
    _run(game, 30)   # let the player settle on the ground
    coin = _obj(game, "Coin_1")
    player = _obj(game, "Player")
    # Move the coin directly into the player's box and watch it get collected.
    coin.x = player.x + 11
    coin.y = player.y
    _run(game, 2)
    assert coin not in game["world"].objects
    assert game["scripts"].get_instance(coin) is None   # script unloaded too
    assert _bt._engine_game.get("score") == 10
    assert _obj(game, "ScoreLabel").text == "Score: 10"
    assert _error_logs(game["logs"]) == []


def test_enemy_patrol_stays_in_range(game):
    enemy = _obj(game, "Enemy1")
    start_x = enemy.x
    _run(game, 120)
    lo = enemy.props["patrol_min"]["value"]
    hi = enemy.props["patrol_max"]["value"]
    assert lo <= enemy.x <= hi
    assert enemy.x > start_x + 50   # moved right before flipping


def test_falling_costs_a_life_and_respawns(game):
    player = _obj(game, "Player")
    _run(game, 30)
    assert _bt._engine_game.get("lives") == 3

    player.y = 10000
    _run(game, 5)
    assert _bt._engine_game.get("lives") == 2
    assert player.y < 600   # back at spawn, falling toward the ground again


def test_goal_triggers_level_complete(game):
    player = _obj(game, "Player")
    _run(game, 30)
    # Move the coins near the goal out of the way so only the goal itself
    # responds this frame (pair callback order is otherwise arbitrary).
    for coin in [o for o in game["world"].objects if o.name.startswith("Coin_")]:
        coin.y = 9000
    _bt._engine_game.set("score", 42)
    player.x = 3140
    player.y = 502
    _run(game, 2)
    assert _bt._engine_game.get("state") == "win"
    assert _obj(game, "WinLabel").visible
    assert _bt._engine_save.get("platformer_highscore", 0) == 42


def test_game_over_when_lives_reach_zero(game):
    player = _obj(game, "Player")
    _bt._engine_game.set("lives", 1)
    player.y = 10000
    _run(game, 5)
    assert _bt._engine_game.get("lives") == 0
    assert _bt._engine_game.get("state") == "gameover"
    assert _obj(game, "GameOverLabel").visible
    assert _error_logs(game["logs"]) == []


def test_player_cant_move_or_jump_after_game_over(game):
    player = _obj(game, "Player")
    _bt._engine_game.set("state", "gameover")
    player.velocity_x = 300
    _run(game, 5)
    # on_update zeroes velocity once the state leaves "playing"
    _run(game, 1, dt=0.01)
    assert player.velocity_x == 0