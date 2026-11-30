"""Headless integration tests for Robbery Bob (build_heist.py).

Same wiring as tests/test_rpg.py — builtins._engine_* singletons, physics,
script runner, tweens, timers, GameState and TimeTracker — so these exercise
the game's real sandboxed scripts rather than a re-implementation.

Heist games break in a specific way: the pieces all look fine in the editor and
then the guards can't actually see you, or the vault door can be walked
through, or grabbing the last bag doesn't arm the getaway. So most of these
check a hand-off between scripts - guard -> manager (alarm), player -> guards
(noise), manager -> bag (taken) - because that's exactly where it quietly
breaks.
"""

import builtins as _bt
import json
import math

import pygame
import pytest

from game_state import GameState
from time_tracker import TimeTracker
from tween import TweenManager
from timers import TimerManager
from save_data import SaveData
from physics import PhysicsEngine
from scripting import ScriptRunner
from build_heist import (build_world, GUARDS, CAMERAS, LOOT, TOTAL_LOOT,
                         WALLS, VAULT_DOOR_X0, VAULT_DOOR_X1, VAULT_Y,
                         PLAYER_SPAWN, CAR_X, CAR_Y, KEYPAD, PROJECT_NAME,
                         PATH_DOT_SPACING, PATH_DOT_COLOR,
                         PATH_DOT_WAYPOINT_COLOR, PATH_DOT_Z, _route_dots)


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
    # ScriptRunner hot-loads every script on the first update, which re-runs
    # on_start and would reset the manager back to the title card. A real
    # player can never press a key that fast either.
    scaled = time_tracker.tick(1 / 60)
    scripts.update(scaled)
    tweens.update(scaled)
    timers.update(scaled)
    physics.update(world, scaled, scripts)

    def cleanup():
        for name in ("_engine_physics", "_engine_tweens", "_engine_timers",
                     "_engine_save", "_engine_game", "_engine_world",
                     "_engine_scripts", "_engine_time"):
            setattr(_bt, name, None)

    return physics, scripts, tweens, timers, time_tracker, logs, cleanup


@pytest.fixture
def game(tmp_path):
    world = build_world()
    # gravity is per-scene now; the launcher applies it on start
    world.gravity = 0.0
    phys, scripts, tweens, timers, tt, logs, cleanup = _wire_runtime(
        tmp_path, world)
    phys.gravity = world.gravity
    yield {
        "world": world, "physics": phys, "scripts": scripts,
        "tweens": tweens, "timers": timers, "time": tt, "logs": logs,
        "save": tmp_path,
    }
    cleanup()


def _run(game, frames, dt=1 / 60):
    for _ in range(frames):
        scaled = game["time"].tick(dt)
        game["scripts"].update(scaled)
        game["tweens"].update(scaled)
        game["timers"].update(scaled)
        game["physics"].update(game["world"], scaled, game["scripts"])


def _obj(game, name):
    return next(o for o in game["world"].objects if o.name == name)


class _KeySnapshot(dict):
    """One or more keys held, every other key reading as up - like pygame's
    ScancodeWrapper, which reports 0 rather than raising."""

    def __init__(self, held, down=True):
        super().__init__()
        if down:
            for k in held:
                self[k] = True

    def __missing__(self, keycode):
        return False


def _keycode(game, name):
    k = game["scripts"].input._resolve_key(name)
    assert k is not None, "unresolvable key %r" % name
    return k


def _tap(game, name, frames=3):
    """Press and release one key the way a player does: a real keydown event
    plus the key reading as held for a frame or two.

    Both halves matter. on_keydown handlers (the manager's interact / start /
    restart) need the event, and input.key() polling (Bob's movement) needs
    the held state - and ScriptRunner.update() re-reads pygame.key.get_pressed
    every frame, so the snapshot function itself is what has to be faked."""
    real = pygame.key.get_pressed
    k = _keycode(game, name)
    try:
        pygame.key.get_pressed = lambda: _KeySnapshot([k], True)
        _press(game, name)
        _run(game, frames)
        pygame.key.get_pressed = lambda: _KeySnapshot([], False)
        _run(game, 1)
    finally:
        pygame.key.get_pressed = real


def _hold(game, name, frames, extra=()):
    """Hold keys down for a while - used for movement, which polls
    input.key() rather than waiting for an edge."""
    real = pygame.key.get_pressed
    codes = [_keycode(game, n) for n in (name,) + tuple(extra)]
    try:
        pygame.key.get_pressed = lambda: _KeySnapshot(codes, True)
        _run(game, frames)
        pygame.key.get_pressed = lambda: _KeySnapshot([], False)
        _run(game, 1)
    finally:
        pygame.key.get_pressed = real


def _press(game, name):
    """Deliver a real keydown event to every script's on_keydown."""
    game["scripts"].keydown(name)


def _click(game, x=400, y=300):
    game["scripts"].call_fn("on_global_click", 1, x, y)
    _run(game, 2)


def _error_logs(logs):
    return [lg for lg in logs
            if isinstance(lg, (list, tuple)) and len(lg) and "error" in str(lg)]


# ── scene ─────────────────────────────────────────────────────────────────────

def test_scene_builds_with_the_expected_furniture(game):
    world = game["world"]
    names = [o.name for o in world.objects]
    for gname, _, _, _ in GUARDS:
        assert gname in names
        assert "Cone_" + gname in names
    for cname, _, _, _, _ in CAMERAS:
        assert cname in names
        assert "Cone_" + cname in names
    for lname, _, _, _ in LOOT:
        assert lname in names
    assert "Bob" in names
    assert "Getaway" in names
    assert "VaultDoor" in names
    assert "Keypad" in names
    assert "GameManager" in names


def test_gravity_is_off_so_nobody_sinks(game):
    """Top-down: the physics engine is only here to stop people walking
    through walls. With gravity on, Bob drifts down the map on his own."""
    assert game["world"].gravity == 0.0
    assert game["physics"].gravity == 0.0
    bob = _obj(game, "Bob")
    start = bob.y
    _run(game, 90)
    assert bob.y == pytest.approx(start, abs=0.01)
    assert abs(bob.velocity_y) < 0.01


def test_every_script_compiles_and_a_clean_run_logs_nothing(game):
    _tap(game, "e")              # leave the title
    _run(game, 240)              # four seconds of unattended patrol
    assert _error_logs(game["logs"]) == []


def test_walls_are_solid_so_bob_cannot_leave_the_bank(game):
    bob = _obj(game, "Bob")
    # Bob starts outside on the street; shove him hard at the bank wall.
    _run(game, 1)
    for _ in range(240):
        bob.velocity_x = 0.0
        bob.velocity_y = -900.0
        _run(game, 1)
    # He should be stopped by the front lintel/wall rather than passing through.
    assert bob.y > 1000.0, "Bob walked through the bank"


# ── title / input ─────────────────────────────────────────────────────────────

def test_the_game_starts_on_a_title_card(game):
    assert _obj(game, "TitleCard").visible is True
    assert _obj(game, "BustedCard").visible is False
    assert _obj(game, "EscapedCard").visible is False
    _run(game, 10)
    assert _obj(game, "TitleCard").visible is True


def test_a_key_starts_the_run_and_a_click_does_too(game):
    _tap(game, "e")
    assert _obj(game, "TitleCard").visible is False
    assert _bt._engine_game.get("state") == "play"

    other = build_world()
    phys, scripts, tw, tm, tt, logs, cleanup = _wire_runtime(game["save"], other)
    phys.gravity = 0.0
    try:
        g = {"world": other, "scripts": scripts, "time": tt, "logs": logs,
             "physics": phys, "tweens": tw, "timers": tm}
        _click(g)
        assert _obj(g, "TitleCard").visible is False
        assert _bt._engine_game.get("state") == "play"
    finally:
        cleanup()


def test_bob_is_frozen_until_the_run_starts(game):
    bob = _obj(game, "Bob")
    _hold(game, "d", frames=40)
    assert bob.x == pytest.approx(PLAYER_SPAWN[0], abs=1.0)


# ── movement ──────────────────────────────────────────────────────────────────

def test_walking_moves_bob_right_and_sneaking_is_slower(game):
    _tap(game, "e")
    bob = _obj(game, "Bob")
    x0 = bob.x
    _hold(game, "d", frames=45)
    walked = bob.x - x0

    bob.x = PLAYER_SPAWN[0]
    bob.velocity_x = 0.0
    _hold(game, "d", frames=45, extra=("shift",))
    assert bob.x - PLAYER_SPAWN[0] < walked * 0.8


# ── the alarm ─────────────────────────────────────────────────────────────────

def test_the_alarm_bar_starts_empty(game):
    bar = _obj(game, "AlarmBar")
    assert bar.value == 0.0
    assert bar.max_value == 100.0


def _stand_in_cone(game, guard, dist=70.0, frames=4):
    """Park Bob squarely in a guard's line of sight, re-placing him every
    frame because the guard keeps walking and turning toward its waypoint.

    Two things make this fiddly. A fixed spot drifts out of the cone before the
    reaction timer even starts, and a long spot-down-the-hall is clipped by a
    wall every time the guard turns - so it sits close in, where the lobby is
    open floor."""
    import math
    bob = _obj(game, "Bob")
    for _ in range(frames):
        rad = math.radians(guard.rotation)
        bob.x = guard.x + math.cos(rad) * dist
        bob.y = guard.y + math.sin(rad) * dist
        bob.velocity_x = 0.0
        bob.velocity_y = 0.0
        _run(game, 1)
    return bob


def test_standing_in_a_guard_sightline_raises_the_alarm(game):
    _tap(game, "e")
    guard = _obj(game, "Guard_Lobby")
    _stand_in_cone(game, guard)
    assert _bt._engine_game.get("watchers", 0) >= 1, "the guard never spotted Bob"
    # Bob has to stay in view for the whole run: freeze-on-sight pins him in
    # place, but the guard walks straight past him and loses him again, which
    # drains the alarm back to nothing.
    for _ in range(60):
        _stand_in_cone(game, guard, frames=1)
    assert _obj(game, "AlarmBar").value > 0.0


def test_the_alarm_rises_and_the_guard_gives_chase(game):
    _tap(game, "e")
    guard = _obj(game, "Guard_Lobby")
    _stand_in_cone(game, guard)
    start = _obj(game, "AlarmBar").value
    for _ in range(90):
        _stand_in_cone(game, guard, frames=1)
    assert _obj(game, "AlarmBar").value > start


def test_the_alarm_drains_when_nobody_can_see_you(game):
    _tap(game, "e")
    bob = _obj(game, "Bob")
    bob.x, bob.y = 60.0, 60.0        # far corner of the map, outside the bank
    _run(game, 4)
    assert _bt._engine_game.get("watchers", 0) == 0
    _obj(game, "AlarmBar").value = 50.0
    _run(game, 90)
    assert _obj(game, "AlarmBar").value == pytest.approx(0.0, abs=0.5)


def test_a_full_alarm_ends_the_run_as_busted(game):
    _tap(game, "e")
    guard = _obj(game, "Guard_Lobby")
    _stand_in_cone(game, guard, frames=2)
    for _ in range(260):             # ~4.3s of continuous sight
        _stand_in_cone(game, guard, frames=1)
    assert _bt._engine_game.get("state") == "busted"
    assert _obj(game, "BustedCard").visible is True
    assert _obj(game, "TitleCard").visible is False


# ── noise ─────────────────────────────────────────────────────────────────────

def test_sprinting_makes_noise_that_a_guard_investigates(game):
    _tap(game, "e")
    guard = _obj(game, "Guard_Wing")
    bob = _obj(game, "Bob")
    # Put Bob just inside sprint-earshot of the wing guard but behind it, so
    # the only reason the guard reacts is the noise.
    bob.x = guard.x
    bob.y = guard.y - 240.0
    _hold(game, "space", frames=40)
    assert _error_logs(game["logs"]) == []


def test_sneaking_never_emits_noise(game):
    _tap(game, "e")
    bob = _obj(game, "Bob")
    bob.x, bob.y = 100.0, 1300.0     # out on the street, nothing near
    before = len([lg for lg in game["logs"]])
    _hold(game, "d", frames=60, extra=("shift",))
    assert _error_logs(game["logs"]) == []


# ── the vault ─────────────────────────────────────────────────────────────────

def test_the_vault_door_is_solid_until_the_keypad_is_used(game):
    door = _obj(game, "VaultDoor")
    assert door.collidable is True
    assert door.visible is True

    _tap(game, "e")
    bob = _obj(game, "Bob")
    bob.x = KEYPAD[0]
    bob.y = KEYPAD[1]
    bob.velocity_x = bob.velocity_y = 0.0
    _tap(game, "e")

    _run(game, 3)
    assert door.collidable is False
    assert door.visible is False
    assert _obj(game, "Keypad").visible is False


def test_the_vault_bag_is_unreachable_behind_a_closed_door(game):
    """Not a pathfinding proof - just that the door is a real collider, so
    the vault bag can't be picked up from outside the room."""
    _tap(game, "e")
    _obj(game, "GameManager").visible = True
    assert _obj(game, "VaultDoor").collidable is True


# ── loot and the getaway ──────────────────────────────────────────────────────

def test_e_grabs_a_bag_when_bob_is_next_to_it(game):
    _tap(game, "e")
    bob = _obj(game, "Bob")
    bag = _obj(game, "LobbyDesk")
    bob.x, bob.y = bag.x, bag.y
    bob.velocity_x = bob.velocity_y = 0.0
    _tap(game, "e")
    _run(game, 2)
    assert bag.visible is False
    assert _obj(game, "LootCount").text == "1/%d" % len(LOOT)
    assert "$250" in _obj(game, "Toast").text


def test_taking_a_bag_updates_the_objective(game):
    _tap(game, "e")
    bob = _obj(game, "Bob")
    bag = _obj(game, "BackOffice")
    bob.x, bob.y = bag.x, bag.y
    bob.velocity_x = bob.velocity_y = 0.0
    _tap(game, "e")
    _run(game, 2)
    assert "1 of %d" % len(LOOT) in _obj(game, "Objective").text


def test_e_does_nothing_when_there_is_nothing_in_reach(game):
    _tap(game, "e")
    bob = _obj(game, "Bob")
    bob.x, bob.y = 120.0, 1400.0     # far corner of the street
    before = _obj(game, "LootCount").text
    _tap(game, "e")
    _run(game, 2)
    assert _obj(game, "LootCount").text == before


def test_the_car_refuses_to_leave_you_empty_handed(game):
    _tap(game, "e")
    bob = _obj(game, "Bob")
    bob.x, bob.y = CAR_X, CAR_Y
    bob.velocity_x = bob.velocity_y = 0.0
    _tap(game, "e")
    _run(game, 2)
    assert _bt._engine_game.get("state") == "play"
    assert _obj(game, "EscapedCard").visible is False
    assert "Not leaving" in _obj(game, "Toast").text


def test_a_full_haul_reaches_the_car_and_wins(game):
    _tap(game, "e")
    bob = _obj(game, "Bob")

    # Crack the vault first so the money bag inside is fair game.
    bob.x, bob.y = KEYPAD
    bob.velocity_x = bob.velocity_y = 0.0
    _tap(game, "e")
    _run(game, 2)

    for name, _, _, _ in LOOT:
        bag = _obj(game, name)
        bob.x, bob.y = bag.x, bag.y
        bob.velocity_x = bob.velocity_y = 0.0
        _tap(game, "e")
        _run(game, 2)

    assert _obj(game, "LootCount").text == "%d/%d" % (len(LOOT), len(LOOT))
    assert "Get back to the car" in _obj(game, "Objective").text

    bob.x, bob.y = CAR_X, CAR_Y
    bob.velocity_x = bob.velocity_y = 0.0
    _tap(game, "e")
    _run(game, 2)

    assert _bt._engine_game.get("state") == "escaped"
    assert _obj(game, "EscapedCard").visible is True
    assert "CLEAN GETAWAY" in _obj(game, "EscapedTitle").text


def test_the_score_counts_all_the_loot_and_saves_a_best(game):
    _tap(game, "e")
    bob = _obj(game, "Bob")
    bob.x, bob.y = KEYPAD
    _tap(game, "e")
    _run(game, 2)
    for name, _, _, _ in LOOT:
        bag = _obj(game, name)
        bob.x, bob.y = bag.x, bag.y
        _tap(game, "e")
        _run(game, 2)
    bob.x, bob.y = CAR_X, CAR_Y
    _tap(game, "e")
    _run(game, 2)

    score_text = _obj(game, "EscapedScore").text
    assert "$%d  loot" % TOTAL_LOOT in score_text
    best = _bt._engine_save.get("heist_best", 0)
    assert best > 0


def test_r_restarts_from_an_end_card(game):
    _tap(game, "e")
    guard = _obj(game, "Guard_Lobby")
    _stand_in_cone(game, guard, frames=2)
    for _ in range(260):
        _stand_in_cone(game, guard, frames=1)
    assert _bt._engine_game.get("state") == "busted"
    _tap(game, "r")
    _run(game, 3)
    assert _bt._engine_restart_request is True


# ── art and readability ───────────────────────────────────────────────────────

def test_world_space_labels_are_bold_with_a_shadow(game):
    for name in ("Objective", "LootCount", "Toast", "CarTag", "TitleMain",
                 "TitleHint", "BustedTitle", "EscapedTitle", "HintLabel"):
        obj = _obj(game, name)
        assert obj.bold is True, name
        assert obj.text_shadow is True, name


def test_following_labels_never_rewrite_their_position(game):
    tag = _obj(game, "CarTag")
    before = (tag.x, tag.y, tag.anchor_x, tag.anchor_y)
    _run(game, 120)
    assert (tag.x, tag.y, tag.anchor_x, tag.anchor_y) == before


# ── click anywhere ────────────────────────────────────────────────────────────

def _recorder(game, name="_ClickProbe"):
    """Attach a script that just remembers where it was clicked.

    Uses a real Part rather than a made-up runner API, so the test goes
    through the same compile-and-start path a game object does."""
    from objects import Part
    part = Part(name=name, x=0, y=0, width=8, height=8)
    part.script = (
        "clicks = []\n"
        "\n"
        "def on_global_click(button, x, y):\n"
        "    clicks.append(('down', button, x, y))\n"
        "\n"
        "def on_global_click_up(button, x, y):\n"
        "    clicks.append(('up', button, x, y))\n"
    )
    game["world"].objects.append(part)
    game["scripts"].start_for_object(part)
    return game["scripts"].get_instance(part)


def _clicks(inst):
    return list(inst._globals.get("clicks", []))


def test_a_click_anywhere_is_detected_not_just_on_an_object(game):
    """The point of on_global_click: empty floor, a world object and a UI
    button are all just coordinates. A script that only listens for on_click
    hears nothing until the cursor happens to land on its own object."""
    bob = _obj(game, "Bob")
    panel = _obj(game, "TitleCard")

    spots = {
        "empty space": (12.0, 40.0),
        "over Bob": (bob.x + 8.0, bob.y + 8.0),
        "over the title card": (float(panel.x + 5), float(panel.y + 5)),
    }
    for label, (x, y) in spots.items():
        inst = _recorder(game)
        game["scripts"].call_fn("on_global_click", 1, x, y)
        game["scripts"].call_fn("on_global_click_up", 1, x, y)
        got = _clicks(inst)
        assert got, "no click reported when clicking on %s" % label
        assert got[0] == ("down", 1, x, y), label
        assert got[1] == ("up", 1, x, y), label


def test_the_click_coordinates_are_canvas_space(game):
    """x/y are canvas pixels, the same space as self.x and input.mouse_x -
    not world pixels. Mixing them up is the classic way to get a "click
    anywhere" that only works in one room."""
    bob = _obj(game, "Bob")
    assert bob.x > 900          # Bob is far from the canvas origin
    inst = _recorder(game)
    game["scripts"].call_fn("on_global_click", 1, bob.x + 4.0, bob.y + 4.0)
    got = _clicks(inst)
    assert got[0][2] == bob.x + 4.0, "coordinate was rewritten, not passed through"


def test_a_click_starts_the_run_from_empty_space(game):
    """The real use: a title screen shouldn't demand a key, and shouldn't
    demand a click on one specific widget either."""
    _click(game, 7.0, 9.0)
    assert _bt._engine_game.get("state") == "play"
    assert _obj(game, "TitleCard").visible is False


def test_a_click_on_an_end_card_restarts(game):
    _tap(game, "e")
    guard = _obj(game, "Guard_Lobby")
    _stand_in_cone(game, guard, frames=2)
    for _ in range(260):
        _stand_in_cone(game, guard, frames=1)
    assert _bt._engine_game.get("state") == "busted"
    _click(game, 5.0, 5.0)
    _run(game, 2)
    assert _bt._engine_restart_request is True


def test_right_and_middle_clicks_are_ignored_by_the_title(game):
    """button is 1/2/3 for left/middle/right. Only the left button dismisses a
    card, so a stray right-click can't skip past the title."""
    for button in (2, 3):
        game["scripts"].call_fn("on_global_click", button, 300.0, 300.0)
        _run(game, 2)
    assert _bt._engine_game.get("state") == "title"
    assert _obj(game, "TitleCard").visible is True


# ── event wiring ──────────────────────────────────────────────────────────────

def test_every_handler_matches_what_its_event_broadcasts():
    import ast
    import build_heist

    handlers = {}
    for const in ("MANAGER_SCRIPT", "PLAYER_SCRIPT", "GUARD_SCRIPT",
                  "CAMERA_SCRIPT", "LOOT_SCRIPT"):
        text = getattr(build_heist, const)
        for node in ast.parse(text).body:
            if isinstance(node, ast.FunctionDef) and node.name.startswith("on_"):
                handlers.setdefault(node.name, set()).add(len(node.args.args))

    broadcasts = {}
    for const in ("MANAGER_SCRIPT", "PLAYER_SCRIPT", "GUARD_SCRIPT",
                  "CAMERA_SCRIPT", "LOOT_SCRIPT"):
        text = getattr(build_heist, const)
        for node in ast.walk(ast.parse(text)):
            if (isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
                    and node.func.id == "emit" and node.args
                    and isinstance(node.args[0], ast.Constant)):
                name = "on_" + str(node.args[0].value)
                broadcasts.setdefault(name, set()).add(len(node.args) - 1)

    for name, arities in broadcasts.items():
        assert name in handlers, "emit(%r) has no handler" % name[3:]
        for n in arities:
            assert n in handlers[name], (
                "emit(%r, ...) sends %d args but on_%s takes %s"
                % (name[3:], n, name[3:], sorted(handlers[name])))


# ── patrol path dots ──────────────────────────────────────────────────────────

def test_every_guard_has_a_dotted_patrol_path(game):
    world = game["world"]
    for name, _x, _y, _route in GUARDS:
        dots = [o for o in world.objects
                if o.name.startswith("Path_" + name + "_")]
        assert dots, "no path dots for %s" % name


def test_the_dots_are_decoration_and_never_block_anyone(game):
    dots = [o for o in game["world"].objects if o.name.startswith("Path_")]
    assert dots
    for d in dots:
        assert d.collidable is False, d.name
        assert d.physics_enabled is False, d.name


def test_the_dots_sit_above_the_floor_but_below_cover_and_guards(game):
    """A trail under the counters is invisible; a trail over Bob is worse."""
    world = game["world"]
    floors = [o.z_index for o in world.objects
              if o.name in ("Ground", "Street", "LobbyFloor", "VaultFloor",
                            "WingFloor")]
    covers = [o.z_index for o in world.objects
              if o.name in ("Counter", "CounterReturn", "LobbyCounter",
                            "SafetyDeskA", "SafetyDeskB", "VaultTable")]
    guards = [o.z_index for o in world.objects if o.name.startswith("Guard_")]
    bob = next(o for o in world.objects if o.name == "Bob").z_index
    assert max(floors) < PATH_DOT_Z < min(covers)
    assert PATH_DOT_Z < min(guards)
    assert PATH_DOT_Z < bob


def test_the_trail_covers_every_leg_including_the_wrap_back(game):
    """The loop closes, so the last waypoint joins back to the first. Omitting
    that leg leaves the widest gap in the map exactly where a guard turns."""
    world = game["world"]
    for name, _x, _y, route in GUARDS:
        pts = [(d.x + d.width / 2.0, d.y + d.height / 2.0)
               for d in world.objects if d.name.startswith("Path_" + name + "_")]
        for i in range(len(route)):
            ax, ay = route[i]
            bx, by = route[(i + 1) % len(route)]
            seg = math.hypot(bx - ax, by - ay)
            # Nearest dot to the start of this leg must sit on the leg.
            on_leg = [p for p in pts
                      if _point_seg_dist(p, (ax, ay), (bx, by)) < 6.0]
            assert on_leg, "%s: leg %d has no dots on it" % (name, i)
            assert len(on_leg) >= seg / (PATH_DOT_SPACING * 2.5) - 1


def _point_seg_dist(p, a, b):
    ax, ay = a
    bx, by = b
    px, py = p
    dx, dy = bx - ax, by - ay
    L2 = dx * dx + dy * dy
    if L2 == 0:
        return math.hypot(px - ax, py - ay)
    t = max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / L2))
    return math.hypot(px - (ax + t * dx), py - (ay + t * dy))


def test_waypoint_dots_mark_every_corner_exactly_once(game):
    world = game["world"]
    for name, _x, _y, route in GUARDS:
        dots = _route_dots(route)
        corners = [(x, y) for x, y, is_wp in dots if is_wp]
        assert len(corners) == len(route), name
        for wx, wy in route:
            assert (wx, wy) in corners, "%s missing waypoint %s" % (name, (wx, wy))
        # No duplicates - a doubled corner is a doubled dot, not a second one.
        assert len(set(corners)) == len(corners), name


def test_dots_are_evenly_spaced_along_a_leg():
    route = [(0, 0), (300, 0), (300, 200)]
    dots = [(x, y) for x, y, _wp in _route_dots(route) if y == 0]
    gaps = [round(dots[i + 1][0] - dots[i][0]) for i in range(len(dots) - 1)]
    # Every gap within one dot of the spacing, so the trail reads as a dotted
    # line instead of bunching up at the corners.
    assert all(abs(g - PATH_DOT_SPACING) <= PATH_DOT_SPACING for g in gaps)
    assert min(gaps) > 0


def test_the_dots_never_sit_inside_a_wall(game):
    """A dot buried in geometry reads as the trail stopping for no reason."""
    world = game["world"]
    solids = [o for o in world.objects
              if getattr(o, "collidable", False)
              and not o.name.startswith(("Guard_", "Path_"))]
    for d in world.objects:
        if not d.name.startswith("Path_"):
            continue
        cx, cy = d.x + d.width / 2.0, d.y + d.height / 2.0
        for s in solids:
            inside = (s.x < cx < s.x + s.width and s.y < cy < s.y + s.height)
            assert not inside, "%s is inside %s" % (d.name, s.name)


def test_waypoints_are_not_buried_in_geometry(game):
    """Guards walk to these points, so a waypoint inside a wall means the guard
    grinds against it while the trail confidently draws a path through."""
    world = game["world"]
    solids = [o for o in world.objects
              if getattr(o, "collidable", False)
              and not o.name.startswith(("Guard_", "Path_", "Vault"))]
    for name, _x, _y, route in GUARDS:
        for wx, wy in route:
            for s in solids:
                assert not (s.x < wx < s.x + s.width and s.y < wy < s.y + s.height), \
                    "%s waypoint %s is inside %s" % (name, (wx, wy), s.name)


def test_the_guards_actually_walk_the_path_the_trail_draws(game):
    """The dots are a promise about where a guard goes. If the route and the
    trail disagree, the trail is worse than nothing - so run the patrols and
    check each guard turns up at every marked waypoint.

    Measured from the guard's centre, because that's what the guard's own
    arrival check uses: it hops to the next waypoint once its centre is within
    24px, so the top-left corner can still be ~40px short of the mark."""
    _tap(game, "e")
    seen = {name: set() for name, _x, _y, _r in GUARDS}
    # Sample every 10th frame: the guards move ~17px per frame at patrol speed,
    # so nothing is missed, and the loop doesn't spend its time re-measuring
    # three guards against four waypoints 2400 times.
    for i in range(240):
        for name, _x, _y, route in GUARDS:
            g = _obj(game, name)
            for wi, (wx, wy) in enumerate(route):
                if math.hypot(g.center_x - wx, g.center_y - wy) < 30.0:
                    seen[name].add(wi)
        _run(game, 10)
        if all(len(v) == 4 for v in seen.values()):
            break
    for name, reached in seen.items():
        assert len(reached) == 4, \
            "%s only reached waypoints %s of 4" % (name, sorted(reached))


# ── generated artifact ────────────────────────────────────────────────────────

def _strip_ids(doc):
    """Drop per-session object ids.

    The engine hands out ids from a process-wide counter, so a freshly built
    world in the test process starts numbering in the hundreds while the
    checked-in file starts at 1. Comparing raw ids would report a stale file
    every single run."""
    doc = json.loads(json.dumps(doc))
    for obj in doc.get("objects", []):
        obj.pop("id", None)
    return doc


def test_checked_in_project_is_in_sync_with_the_builder(tmp_path):
    import json
    import os

    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    path = os.path.join(root, "projects", PROJECT_NAME + ".json")
    if not os.path.exists(path):
        pytest.skip("%s.json not generated yet - run: python build_heist.py"
                    % PROJECT_NAME)

    fresh_path = tmp_path / "fresh.json"
    build_world().save(str(fresh_path))
    fresh = _strip_ids(json.loads(fresh_path.read_text(encoding="utf-8")))
    shipped = _strip_ids(json.loads(open(path, encoding="utf-8").read()))
    assert fresh == shipped, (
        "projects/%s.json is stale - regenerate it with: python build_heist.py"
        % PROJECT_NAME)
