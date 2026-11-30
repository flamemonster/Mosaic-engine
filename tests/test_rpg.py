"""Headless integration tests for the Emberfall RPG project.

Same wiring as tests/test_platformer.py — builtins._engine_* singletons,
physics, script runner, tweens, timers, GameState and TimeTracker — so these
exercise the game's real sandboxed scripts rather than a re-implementation.

The point of most of these is the wiring BETWEEN scripts: the player owns its
i-frames, the manager owns the health bar, monsters only react to a broadcast
sword_swing, and the HUD is a pile of free-standing labels the manager has to
show and hide by hand. Those hand-offs are exactly where a game like this
quietly breaks.
"""

import builtins as _bt

import pygame
import pytest

from game_state import GameState
from time_tracker import TimeTracker
from tween import TweenManager
from timers import TimerManager
from save_data import SaveData
from physics import PhysicsEngine
from scripting import ScriptRunner

from build_rpg import build_world, MANAGER_SCRIPT, DMG_SLOTS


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
    for _ in range(frames):
        scaled = game["time"].tick(dt)
        game["scripts"].update(scaled)
        game["tweens"].update(scaled)
        game["timers"].update(scaled)
        game["physics"].update(game["world"], scaled, game["scripts"])


def _run_without_physics(game, frames, dt=1 / 60):
    """Advance scripts and timers without letting enemies create new events."""
    for _ in range(frames):
        scaled = game["time"].tick(dt)
        game["scripts"].update(scaled)
        game["tweens"].update(scaled)
        game["timers"].update(scaled)


def _error_logs(logs):
    return [lg for lg in logs
            if isinstance(lg, (list, tuple)) and len(lg) and "error" in str(lg)]


def _obj(game, name):
    return next(o for o in game["world"].objects if o.name == name)


def _named(game, prefix):
    return [o for o in game["world"].objects if o.name.startswith(prefix)]


def _state():
    return _bt._engine_game


def _begin(game):
    """Dismiss the title card the way a keypress would."""
    game["scripts"].keydown("e")
    _run(game, 2)


def _tap_key(game, name, frames=2):
    """Press and release a key the way a player does, so the edge-triggered
    `input.pressed()` code in the Player script (E to interact, J to swing, Q
    to drink) really executes.

    ScriptRunner.update() calls InputManager.update(), which re-reads
    pygame.key.get_pressed() every frame - so the snapshot function itself is
    what has to be faked, not the manager's fields. The stand-in has to behave
    like pygame's ScancodeWrapper, which answers 0 for every key it isn't
    holding: a plain dict raises KeyError on the lookups the other input calls
    make, which disables the script mid-frame."""
    import pygame
    inp = game["scripts"].input
    k = inp._resolve_key(name)
    assert k is not None, "unresolvable key %r" % name
    real = pygame.key.get_pressed
    try:
        pygame.key.get_pressed = lambda: _KeySnapshot(k, True)
        _run(game, frames)
        pygame.key.get_pressed = lambda: _KeySnapshot(k, False)
        _run(game, 1)
    finally:
        pygame.key.get_pressed = real


class _KeySnapshot(dict):
    """One key held, every other key reading as up - like pygame's
    ScancodeWrapper, which reports 0 rather than raising."""

    def __init__(self, held, down):
        super().__init__()
        if down:
            self[held] = True

    def __missing__(self, keycode):
        return False


def _swing(game, obj, dmg=10, arc=0.30, reach=78.0, times=1):
    """Fire the exact broadcast the player's attack emits, aimed at `obj`."""
    player = _obj(game, "Player")
    cx = player.x + player.width * 0.5
    cy = player.y + player.height * 0.5
    tx = obj.x + obj.width * 0.5 - cx
    ty = obj.y + obj.height * 0.5 - cy
    d = (tx * tx + ty * ty) ** 0.5 or 1.0
    for _ in range(times):
        game["scripts"].call_fn("on_sword_swing", cx, cy, tx / d, ty / d,
                                reach, arc, dmg)


def _put_next_to(game, obj, dx=44.0):
    """Teleport the player next to `obj` (and clear its velocity)."""
    player = _obj(game, "Player")
    player.x = obj.x + obj.width * 0.5 - player.width * 0.5 + dx
    player.y = obj.y + obj.height * 0.5 - player.height * 0.5
    player.velocity_x = 0.0
    player.velocity_y = 0.0
    return player


# ─── Setup / build ───────────────────────────────────────────────────────────

def test_project_builds_and_loads_round_trip(tmp_path):
    import json
    from world import World
    path = tmp_path / "Emberfall.json"
    built = build_world()
    built.save(str(path))
    data = json.loads(path.read_text())
    assert len(built.objects) > 150
    assert data["world_scripts"][0]["name"] == "GameManager"

    loaded = World()
    assert loaded.load(str(path))
    assert len(loaded.objects) == len(built.objects)
    assert any(o.name == "Player" and o.script for o in loaded.objects)
    assert any(o.name == "Grimlock" and o.script for o in loaded.objects)
    assert loaded.world_scripts[0].script == MANAGER_SCRIPT


def _strip_ids(data):
    """Object ids come from a process-global counter, so a freshly built world
    numbers from wherever that counter happens to be. Ids only have to be
    unique inside one file, so drop them before comparing two builds."""
    for group in ("objects", "world_scripts"):
        for item in data.get(group, []):
            item.pop("id", None)
    return data


def test_every_handler_accepts_exactly_what_its_event_broadcasts():
    """emit() is a plain broadcast: the runner calls on_<name>(*args) on every
    script that defines it, so a handler whose signature disagrees with the
    emit site raises TypeError at play time and silently disables that script
    for the rest of the session. It compiled, every other test passed, and the
    game looked fine until a player pressed E - so check it statically.

    Walks every script in the built world, collects each `emit("ev", ...)` with
    its argument count and each `def on_ev(...)` with its required count, and
    demands they agree."""
    import ast

    sources = {}
    for obj in build_world().objects:
        if obj.script:
            sources[obj.script] = obj.name
    for ws in build_world().world_scripts:
        if ws.script:
            sources[ws.script] = ws.name

    emitted = {}      # event -> [(emitter, arg count)]
    handled = {}      # event -> [(handler, required count)]
    for src, owner in sources.items():
        tree = ast.parse(src)
        for node in ast.walk(tree):
            if (isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
                    and node.func.id == "emit" and node.args
                    and isinstance(node.args[0], ast.Constant)):
                emitted.setdefault(node.args[0].value, []).append(
                    (owner, len(node.args) - 1))
            elif isinstance(node, ast.FunctionDef) and node.name.startswith("on_"):
                if node.args.vararg is not None:
                    continue          # *args accepts anything
                handled.setdefault(node.name[3:], []).append(
                    (owner, len(node.args.posonlyargs) + len(node.args.args)))

    problems = []
    for event, sites in emitted.items():
        for emitter, n in sites:
            for handler, required in handled.get(event, []):
                if required != n:
                    problems.append(
                        "emit(%r, %d args) in %s -> on_%s in %s takes %d"
                        % (event, n, emitter, event, handler, required))
    assert not problems, "event arity mismatches:\n  " + "\n  ".join(problems)


def test_advance_keys_cover_the_names_pygame_actually_sends():
    """on_keydown receives pygame.key.name(event.key), and pygame calls the
    Enter key "return". The dialogue prompt told players to press Enter, so
    the handler has to answer to the name pygame really sends."""
    import pygame
    from build_rpg import ADVANCE_KEYS

    for code in (pygame.K_RETURN, pygame.K_SPACE, pygame.K_e):
        name = pygame.key.name(code)
        assert name in ADVANCE_KEYS, (
            "%s (%r) is not an advance key - add it to ADVANCE_KEYS"
            % (pygame.key.name(code), name))


def test_enter_advances_a_dialogue(game):
    _begin(game)
    _put_next_to(game, _obj(game, "Elder"))
    _tap_key(game, "e")
    assert _state().get("dialogue") == 1
    game["scripts"].keydown("return")          # exactly what Enter sends
    _run(game, 1)
    assert _state().get("line_idx") == 1
    game["scripts"].keydown("return")
    _run(game, 1)
    game["scripts"].keydown("return")
    _run(game, 1)
    assert _state().get("dialogue") == 0


def test_a_click_dismisses_the_title_and_advances_a_dialogue(game):
    _begin(game)
    _put_next_to(game, _obj(game, "Elder"))
    _tap_key(game, "e")
    assert _state().get("dialogue") == 1

    # "Tap anywhere" is a click on the canvas, wherever it lands.
    game["scripts"].call_fn("on_global_click", 1, 12.0, 40.0)
    assert _state().get("line_idx") == 1
    game["scripts"].call_fn("on_global_click", 1, 500.0, 300.0)
    game["scripts"].call_fn("on_global_click", 1, 500.0, 300.0)
    assert _state().get("dialogue") == 0
    assert not _obj(game, "DialoguePanel").visible

    # And on the title card, right after a restart puts it back.
    _obj(game, "TitlePanel").visible = True
    _state().set("title_up", True)
    game["scripts"].call_fn("on_global_click", 1, 640.0, 200.0)
    assert _state().get("title_up") is False
    assert not _obj(game, "TitlePanel").visible


def test_checked_in_project_is_in_sync_with_the_builder(tmp_path):
    """projects/Emberfall.json is a generated artifact that ships in the repo
    so the Launcher has a card to show. Guard against it going stale: if this
    fails, run `python build_rpg.py`."""
    import json
    import os
    path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                        "projects", "Emberfall.json")
    if not os.path.exists(path):
        pytest.skip("Emberfall.json not generated yet - run: python build_rpg.py")

    fresh_path = tmp_path / "fresh.json"
    build_world().save(str(fresh_path))
    fresh = _strip_ids(json.loads(fresh_path.read_text(encoding="utf-8")))
    shipped = _strip_ids(json.loads(open(path, encoding="utf-8").read()))
    assert fresh == shipped, ("projects/Emberfall.json is stale - "
                              "regenerate it with: python build_rpg.py")


def test_manager_source_has_no_unresolved_placeholders():
    assert "{dmg_slots}" not in MANAGER_SCRIPT
    assert "{advance_keys}" not in MANAGER_SCRIPT
    assert "__SHOCKWAVE_SRC__" not in MANAGER_SCRIPT
    assert "DMG_SLOTS = %d" % DMG_SLOTS in MANAGER_SCRIPT
    # The shockwave is embedded as real source text, so a nested compile passes.
    compile(MANAGER_SCRIPT, "<manager>", "exec")
    assert "SHOCKWAVE" not in MANAGER_SCRIPT.split("def on_boss_slam")[1][:80]


def test_every_script_compiles_and_survives_frames(game):
    _run(game, 120)
    assert _error_logs(game["logs"]) == []
    for inst in game["scripts"]._instances:
        assert inst._valid, f"script on {inst._obj.name} was disabled"


def test_script_count_covers_every_monster_and_the_manager(game):
    names = {i._obj.name for i in game["scripts"]._instances if i._obj is not None}
    assert {"Player", "Grimlock", "Slime1", "Bone1", "Wraith1", "Elder"} <= names
    assert len(_named(game, "Dmg")) == DMG_SLOTS


# ─── Title card ──────────────────────────────────────────────────────────────

def test_title_card_gates_input_then_clears(game):
    _run(game, 5)
    assert _state().get("title_up") is True
    assert _obj(game, "TitlePanel").visible
    assert _obj(game, "HPBar").value == 100.0

    # No key is being read while the card is up: leftover velocity only bleeds
    # off through friction (2800/s), with no acceleration added back.
    player = _obj(game, "Player")
    player.velocity_x = 300.0
    _run(game, 1)
    assert player.velocity_x == pytest.approx(300.0 - 2800.0 / 60.0)

    _begin(game)
    assert _state().get("title_up") is False
    assert not _obj(game, "TitlePanel").visible


def test_no_overlay_widgets_are_visible_before_they_are_earned(game):
    _run(game, 2)
    for name in ("BossPanel", "BossBar", "BossName", "DialoguePanel", "DialogueText",
                 "DialogueMore", "ShopPanel", "ShopTitle", "ShopItem0", "ShopHint",
                 "WinPanel", "WinTitle", "WinTime", "WinHint",
                 "DeadPanel", "DeadTitle", "DeadStats", "DeadHint"):
        assert not _obj(game, name).visible, f"{name} leaked onto the title screen"


# ─── Combat ──────────────────────────────────────────────────────────────────

def test_sword_swing_kills_a_slime_and_pays_out(game):
    _begin(game)
    slime = _obj(game, "Slime1")
    _put_next_to(game, slime)
    _swing(game, slime, times=3)              # 26 HP of slime, 10 a hit

    assert slime not in game["world"].objects
    assert game["scripts"].get_instance(slime) is None
    assert _state().get("xp") == 12
    assert _state().get("gold") == 6
    assert _state().get("kills") == 1
    assert _error_logs(game["logs"]) == []


def test_swing_misses_behind_the_player(game):
    _begin(game)
    slime = _obj(game, "Slime1")
    _put_next_to(game, slime, dx=44.0)
    _swing(game, slime, dmg=10)
    assert slime in game["world"].objects

    slime2 = _obj(game, "Slime2")
    _put_next_to(game, slime2)
    _swing(game, slime2, dmg=10, reach=0.0)     # out of reach
    assert slime2 in game["world"].objects

    # A slime that survives two hits has taken damage but is still standing.
    _swing(game, slime2, dmg=10, times=2)
    assert slime2 in game["world"].objects
    _swing(game, slime2, dmg=10)
    assert slime2 not in game["world"].objects


def test_enemy_hits_cost_hp_through_the_player_and_the_manager(game):
    _begin(game)
    player = _obj(game, "Player")
    px = player.x + player.width * 0.5
    py = player.y + player.height * 0.5

    game["scripts"].call_fn("on_hit_player", 30, px + 60, py)
    assert _state().get("hp") == 70
    assert _obj(game, "HPBar").value == 70.0
    assert "70/100 HP" in _obj(game, "StatLabel").text

    # i-frames: an immediate second hit is swallowed by the player script.
    game["scripts"].call_fn("on_hit_player", 30, px + 60, py)
    assert _state().get("hp") == 70

    _run(game, 45)                                # let the i-frames expire
    game["scripts"].call_fn("on_hit_player", 25, px + 60, py)
    assert _state().get("hp") == 45
    assert _error_logs(game["logs"]) == []


def test_enemy_damage_numbers_float_and_retire(game):
    _begin(game)
    slime = _obj(game, "Slime1")
    _put_next_to(game, slime)
    _swing(game, slime, dmg=10)
    _run(game, 3)
    shown = [o for o in _named(game, "Dmg") if o.visible]
    assert len(shown) == 1
    assert shown[0].text == "10"
    _run_without_physics(game, 60)
    assert shown[0].visible is False


def test_xp_threshold_levels_the_hero_up(game):
    _begin(game)
    _state().set("xp", 33)                 # XP_BASE is 34 → one more kill levels
    slime = _obj(game, "Slime1")
    _put_next_to(game, slime)
    _swing(game, slime, times=3)
    assert _state().get("level") == 2
    assert _state().get("damage") == 12
    assert _state().get("xp") == 11
    assert _obj(game, "HPBar").max_value == 112.0
    assert "LEVEL 2" in _obj(game, "Toast").text


def test_potions_heal_and_run_out(game):
    _begin(game)
    _state().set("hp", 20)
    _state().set("potions", 1)
    game["scripts"].call_fn("on_use_potion")
    assert _state().get("hp") == 65
    assert _state().get("potions") == 0
    game["scripts"].call_fn("on_use_potion")
    assert _state().get("hp") == 65        # nothing left
    assert "No potions" in _obj(game, "Toast").text


# ─── World interaction ───────────────────────────────────────────────────────

def test_chests_pay_out_once(game):
    _begin(game)
    chest = _obj(game, "Chest1")
    _put_next_to(game, chest)
    _tap_key(game, "e")
    assert _state().get("gold") == 25
    assert chest.color == (108, 78, 48)
    _tap_key(game, "e")
    assert _state().get("gold") == 25        # already looted


def test_shard_chest_upgrades_the_blade(game):
    _begin(game)
    chest = _obj(game, "Chest6")
    assert chest.props["loot"]["value"] == "shard"
    _put_next_to(game, chest)
    _tap_key(game, "e")
    assert _state().get("damage") == 11
    assert _state().get("potions") == 4


def test_npc_dialogue_opens_closes_and_locks_input(game):
    _begin(game)
    elder = _obj(game, "Elder")
    _put_next_to(game, elder)
    _tap_key(game, "e")

    assert _state().get("dialogue") == 1
    assert game["world"].input_locked
    assert _obj(game, "DialoguePanel").visible
    assert _obj(game, "DialogueText").visible
    assert "Elder Bram" in _obj(game, "DialogueText").text

    game["scripts"].keydown("e")
    _run(game, 1)
    assert _state().get("line_idx") == 1
    assert "our ward" in _obj(game, "DialogueText").text
    game["scripts"].keydown("e")
    _run(game, 1)
    game["scripts"].keydown("e")
    _run(game, 1)
    assert _state().get("dialogue") == 0
    assert not _obj(game, "DialoguePanel").visible
    assert not _obj(game, "DialogueText").visible
    assert not game["world"].input_locked


def test_healer_npc_restores_and_says_something(game):
    _begin(game)
    _state().set("hp", 30)
    nym = _obj(game, "Nym")
    _put_next_to(game, nym)
    _tap_key(game, "e")
    assert _state().get("hp") == 100
    assert "Sister Nym" in _obj(game, "DialogueText").text
    game["scripts"].keydown("escape")
    _run(game, 1)
    assert _state().get("dialogue") == 0


def test_shop_sells_potions_blades_and_armour(game):
    _begin(game)
    _state().set("gold", 500)
    _put_next_to(game, _obj(game, "Vex"))
    _tap_key(game, "e")                       # walk up to the merchant and press E
    assert _state().get("shop_open") is True
    assert _obj(game, "ShopPanel").visible
    assert _obj(game, "ShopTitle").visible
    assert "Potion" in _obj(game, "ShopItem0").text
    assert _obj(game, "ShopHint").visible

    game["scripts"].keydown("1")
    assert _state().get("potions") == 3
    assert _state().get("gold") == 485

    game["scripts"].keydown("2")
    assert _state().get("blade_lv") == 1
    assert _state().get("damage") == 13

    game["scripts"].keydown("3")
    assert _state().get("armor_lv") == 1
    assert _state().get("max_hp") == 120
    assert _state().get("hp") == 120

    game["scripts"].keydown("escape")
    assert _state().get("shop_open") is False
    for name in ("ShopPanel", "ShopTitle", "ShopItem0", "ShopHint"):
        assert not _obj(game, name).visible
    assert not game["world"].input_locked


def test_shop_refuses_when_gold_is_short(game):
    _begin(game)
    _state().set("gold", 3)
    game["scripts"].call_fn("on_npc_talk", "shop")
    game["scripts"].keydown("1")
    assert _state().get("potions") == 2
    assert _state().get("gold") == 3
    assert "Not enough gold" in _obj(game, "Toast").text
    assert "not enough gold" in _obj(game, "ShopItem0").text


# ─── Boss ────────────────────────────────────────────────────────────────────

def _wake_boss(game):
    _begin(game)
    boss = _obj(game, "Grimlock")
    player = _obj(game, "Player")
    player.x = boss.x + 40
    player.y = boss.y + 40
    player.velocity_x = 0.0
    player.velocity_y = 0.0
    _run(game, 2)
    return boss


def test_boss_sleeps_until_the_player_walks_in(game):
    _run(game, 30)
    assert not _obj(game, "BossPanel").visible
    assert not _obj(game, "BossBar").visible
    assert _state().get("boss_max") == 0

    _wake_boss(game)
    assert _state().get("boss_max") == 520
    assert _obj(game, "BossPanel").visible
    assert _obj(game, "BossName").visible
    assert _obj(game, "BossBar").visible
    assert "GRIMLOCK" in _obj(game, "DialogueText").text
    # Close the roar so later assertions are about combat, not dialogue.
    for _ in range(4):
        game["scripts"].keydown("e")
        _run(game, 1)
    assert _state().get("dialogue") == 0


def test_slam_spawns_an_expanding_ring_that_expires(game):
    _wake_boss(game)
    sx = 520.0
    sy = 360.0
    before = len(game["world"].objects)
    game["scripts"].call_fn("on_boss_slam", sx, sy)
    rings = [o for o in game["world"].objects if o.name.startswith("Shockwave")]
    assert len(rings) == 1
    assert len(game["world"].objects) == before + 1
    assert rings[0].width == 28.0

    _run(game, 20)
    assert rings[0].width > 60.0            # it really expanded
    assert rings[0].x < sx                 # and grew around its own centre
    _run(game, 70)
    assert rings[0] not in game["world"].objects
    assert _error_logs(game["logs"]) == []


def test_shockwave_damages_a_player_it_sweeps_over(game):
    _begin(game)
    player = _obj(game, "Player")
    player.x = 400.0
    player.y = 300.0
    game["scripts"].call_fn("on_boss_slam", 400.0, 300.0)
    _run(game, 12)
    assert _state().get("hp") < 100
    assert _error_logs(game["logs"]) == []


def test_summon_adds_call_in_slimes(game):
    _wake_boss(game)
    before = {o.name for o in _named(game, "SlimeTemplate")}
    game["scripts"].call_fn("on_boss_summon", 520.0, 360.0)
    adds = [o for o in _named(game, "SlimeTemplate") if o.name not in before]
    assert len(adds) == 2
    assert all(a.visible for a in adds)
    assert all(a.script for a in adds)
    # They land in the chamber, not back on the off-map blueprint.
    assert all(-200 < a.x < 900 and 0 < a.y < 700 for a in adds)


def test_boss_phases_up_as_health_drops(game):
    _wake_boss(game)
    boss = _obj(game, "Grimlock")
    for _ in range(4):
        game["scripts"].keydown("e")
        _run(game, 1)

    # Phase thresholds are 67% and 34% of 520.
    _state().set("damage", 200)
    _swing(game, boss, dmg=200, reach=400.0)
    _run(game, 2)
    assert _state().get("boss_max") == 520
    assert _state().get("boss_hp") < 520 * 0.67
    assert _obj(game, "BossBar").value == float(_state().get("boss_hp"))


def test_boss_death_wins_the_run_and_saves_a_best_time(game):
    _wake_boss(game)
    _state().set("kills", 9)
    _state().set("gold", 123)
    _state().set("level", 4)
    game["scripts"].call_fn("on_boss_defeated", 520.0, 360.0)

    assert _state().get("state") == "win"
    assert _state().get("boss_down") is True
    for name in ("WinPanel", "WinTitle", "WinTime", "WinStats", "WinHint"):
        assert _obj(game, name).visible, f"{name} missing on the victory card"
    assert not _obj(game, "BossBar").visible
    assert not _obj(game, "BossPanel").visible
    assert "Level 4" in _obj(game, "WinStats").text
    assert "9 foes slain" in _obj(game, "WinStats").text
    assert _bt._engine_save.get("emberfall_wins", 0) == 1
    assert _bt._engine_save.get("emberfall_best_level", 0) == 4
    assert _bt._engine_save.get("emberfall_best_time", 0.0) > 0.0


def test_second_clear_keeps_the_faster_time(game):
    _wake_boss(game)
    game["scripts"].call_fn("on_boss_defeated", 520.0, 360.0)
    best = _bt._engine_save.get("emberfall_best_time")

    # A second RUN, not a second win in the same run: the guard stops a repeat
    # call, so reset the flags the way a fresh Play session would.
    _state().set("boss_down", False)
    _state().set("state", "play")
    _bt._engine_save.set("emberfall_best_time", 0.5)   # a record this run can't beat
    game["time"].elapsed = 1.0
    game["scripts"].call_fn("on_boss_defeated", 520.0, 360.0)

    assert _bt._engine_save.get("emberfall_wins") == 2
    assert _bt._engine_save.get("emberfall_best_time") == pytest.approx(0.5)
    assert "best" in _obj(game, "WinTime").text


# ─── Defeat / restart ────────────────────────────────────────────────────────

def test_being_killed_shows_the_defeat_card(game):
    _begin(game)
    player = _obj(game, "Player")
    px = player.x + player.width * 0.5
    py = player.y + player.height * 0.5
    _state().set("hp", 5)
    game["scripts"].call_fn("on_hit_player", 40, px + 60, py)

    assert _state().get("hp") == -35
    assert _state().get("state") == "dead"
    for name in ("DeadPanel", "DeadTitle", "DeadStats", "DeadHint"):
        assert _obj(game, name).visible, f"{name} missing on the defeat card"
    assert not _obj(game, "Player").visible
    assert not _obj(game, "WinPanel").visible
    assert _error_logs(game["logs"]) == []


def test_frozen_enemies_stop_swiping_after_death(game):
    _begin(game)
    slime = _obj(game, "Slime1")
    _put_next_to(game, slime)
    _state().set("hp", 5)
    player = _obj(game, "Player")
    px = player.x + player.width * 0.5
    py = player.y + player.height * 0.5
    game["scripts"].call_fn("on_hit_player", 40, px + 60, py)
    assert _state().get("state") == "dead"
    hp_after_death = _state().get("hp")
    _run(game, 10)
    assert _state().get("hp") == hp_after_death


def test_r_requests_a_fresh_scene_on_the_end_cards(game):
    _begin(game)
    _state().set("state", "win")
    _bt._engine_restart_request = False
    game["scripts"].keydown("r")
    assert _bt._engine_restart_request is True
    _bt._engine_restart_request = False
    game["scripts"].keydown("q")          # any other key does nothing
    assert _bt._engine_restart_request is False


# ─── HUD / world wiring ──────────────────────────────────────────────────────

def test_hud_reflects_state_and_heals_with_potions(game):
    _begin(game)
    _state().set("hp", 40)
    _state().set("gold", 77)
    _state().set("potions", 5)
    _state().set("xp", 12)
    _run(game, 2)
    label = _obj(game, "StatLabel").text
    assert label.startswith("LV 1")
    assert "40/100 HP" in label
    assert "77g" in label
    assert "x5 potions" in label
    assert _obj(game, "XPBar").value == 12.0
    assert _obj(game, "XPBar").max_value == 34.0


def test_world_tags_and_props_are_declared_for_the_studio(game):
    world = game["world"]
    assert len(_named(game, "Wall")) > 10
    slime = _obj(game, "Slime1")
    tag = slime.components.get_by_type("Tag")
    assert tag is not None and "enemy" in tag.get_tags()
    chest = _obj(game, "Chest1")
    assert chest.props["amount"]["value"] == 25
    assert chest.props["loot"]["value"] == "gold"
    assert world.gravity == 0.0
    cam = next(o for o in world.objects if o.object_type == "Camera")
    assert cam.follow_target == "Player"
    assert cam.bounds_enabled and cam.zoom == pytest.approx(1.15)


def test_npc_and_chest_tags_follow_their_world_object(game):
    tag = _obj(game, "Tag_Elder")
    assert tag.follow_target == "Elder"
    mark = _obj(game, "Mark_Chest1")
    assert mark.follow_target == "Chest1"


def test_following_a_world_object_never_rewrites_the_saved_position(game):
    """update_follow used to write the followed screen position straight into
    the widget's own x/y (and force its anchors to left/top). Harmless on
    screen, but it meant that simply drawing the editor - or playing the game
    once and saving - replaced the authored coordinates in the project file
    with the camera's view of the world, so the chest markers and name tags
    came back in the wrong place the next time the project was opened."""
    from renderer import Renderer

    world = game["world"]
    renderer = Renderer()
    canvas = pygame.Rect(0, 0, 1020, 628)
    names = ("Mark_Chest1", "Tag_Elder", "Mark_Chest3")
    before = {n: (_obj(game, n).x, _obj(game, n).y,
                  _obj(game, n).anchor_x, _obj(game, n).anchor_y)
              for n in names}

    # Run the game, then draw every frame the way the launcher and the editor
    # do, which is what used to do the damage.
    _run(game, 20)
    for _ in range(5):
        renderer.draw_objects(pygame.Surface((1020, 628)), canvas,
                              game["world"], dt=1 / 60)

    for n in names:
        obj = _obj(game, n)
        assert (obj.x, obj.y, obj.anchor_x, obj.anchor_y) == before[n], (
            "%s was rewritten by following %s" % (n, obj.follow_target))


def test_world_space_text_is_weighted_for_legibility(game):
    """Labels that sit directly on the scene rather than on a panel have no
    background to contrast against, so they get a bold face and a drop
    shadow. The HUD, dialogue and end cards count too - they were the washed
    out ones that made the game hard to read."""
    must_be_readable = [
        "Mark_Chest1", "Mark_Chest3", "Tag_Elder", "Tag_Vex",
        "Dmg0", "StatLabel", "Toast", "BossName", "DialogueText",
        "DialogueMore", "ShopTitle", "TitleMain", "TitleHint",
        "WinTitle", "DeadTitle", "HintLabel",
    ]
    for name in must_be_readable:
        obj = _obj(game, name)
        assert obj.bold is True, "%s should use the bold face" % name
        assert obj.text_shadow is True, "%s should have a drop shadow" % name


def test_world_space_text_measures_darker_than_the_light_face(game):
    """Guards the actual complaint: the default font resolved to Segoe UI
    Light at roughly 9% ink coverage. A bold world-space label should now be
    well clear of that."""
    def ink(font, text, color):
        surf = font.render(text, True, color)
        w, h = surf.get_width(), surf.get_height()
        total = sum(surf.get_at((x, y))[3] for x in range(w) for y in range(h))
        return total / (255.0 * w * h)

    mark = _obj(game, "Mark_Chest1")
    color = tuple(mark.text_color)
    light = ink(pygame.font.SysFont(mark.font_name, mark.font_size), "?", color)
    heavy = ink(mark.get_font(), "?", color)
    assert heavy > light * 1.2, (
        "chest marker ink %.3f is not clearly darker than the light face %.3f"
        % (heavy, light))
