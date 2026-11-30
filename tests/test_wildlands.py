"""Headless integration tests for the Wildlands open-world project.

Wildlands is the proving ground for the open-world engine features: a
streaming Tilemap window (no fixed map), per-tile collision with `move_actor`,
`y_sorted` props, and `math.noise/fbm` biome generation. Same wiring as
tests/test_rpg.py — builtins._engine_* singletons, physics, script runner,
tweens, timers, GameState and TimeTracker — so these exercise the real
sandboxed scripts rather than a re-implementation.

The interesting hand-offs here are procedural: the world doesn't exist until
the terrain director carves it, so Hero standing on solid ground, a crystal
being close enough to touch, and a slime wandering into bump range are all
things the manager has to produce at runtime.
"""

import json

import builtins as _bt

import pygame
import pytest

from game_state import GameState
from time_tracker import TimeTracker
from tween import TweenManager
from timers import TimerManager
from physics import PhysicsEngine
from scripting import ScriptRunner

from build_wildlands import (build_world, MANAGER_SCRIPT, TILE, CHUNK, PUMP,
                             WIN_COLS, WIN_ROWS, PREFAB_EXPORTS, save_prefabs)


def _wire_runtime(world):
    """Mirror launcher.Player._start(): set the engine singletons, start
    physics and return everything a caller needs to tick frames."""
    physics = PhysicsEngine()
    physics.start()
    tweens = TweenManager()
    tweens.start()
    timers = TimerManager()
    timers.start()
    time_tracker = TimeTracker()

    logs = []
    scripts = ScriptRunner(lambda *a, **k: logs.append(a))

    _bt._engine_physics = physics
    _bt._engine_tweens = tweens
    _bt._engine_timers = timers
    _bt._engine_save = None
    _bt._engine_game = GameState()
    _bt._engine_world = world
    _bt._engine_scripts = scripts
    _bt._engine_time = time_tracker

    scripts.start(world)

    def cleanup():
        for name in ("_engine_physics", "_engine_tweens", "_engine_timers",
                     "_engine_save", "_engine_game", "_engine_world",
                     "_engine_scripts", "_engine_time"):
            setattr(_bt, name, None)

    return physics, scripts, tweens, timers, time_tracker, logs, cleanup


@pytest.fixture
def game():
    world = build_world()
    phys, scripts, tweens, timers, tt, logs, cleanup = _wire_runtime(world)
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


def _obj(game, name):
    return next(o for o in game["world"].objects if o.name == name)


def _find(game, name):
    return next((o for o in game["world"].objects if o.name == name), None)


def _named(game, prefix):
    return [o for o in game["world"].objects if o.name.startswith(prefix)]


def _state():
    return _bt._engine_game


class _KeySnapshot(dict):
    """Every key the snapshot isn't holding reads as up — like pygame's
    ScancodeWrapper, which reports 0 rather than raising."""

    def __init__(self, held):
        super().__init__((code, True) for code in held)

    def __missing__(self, keycode):
        return False


def _hold(game, names, frames):
    """Hold one or more named keys for `frames` frames. ScriptRunner.update()
    re-reads pygame.key.get_pressed() every frame, so the snapshot function is
    what has to be faked, not the manager's fields."""
    inp = game["scripts"].input
    codes = [inp._resolve_key(n) for n in names]
    assert all(c is not None for c in codes), "unresolvable key in %r" % (names,)
    real = pygame.key.get_pressed
    try:
        pygame.key.get_pressed = lambda: _KeySnapshot(codes)
        _run(game, frames)
    finally:
        pygame.key.get_pressed = real


# ─── Setup / build ───────────────────────────────────────────────────────────

def test_project_builds_and_loads_round_trip(tmp_path):
    from world import World
    path = tmp_path / "Wildlands.json"
    built = build_world()
    built.save(str(path))
    data = json.loads(path.read_text())
    assert data["world_scripts"][0]["name"] == "GameManager"

    loaded = World()
    assert loaded.load(str(path))
    assert len(loaded.objects) == len(built.objects)

    terrain = next(o for o in loaded.objects if o.name == "Terrain")
    assert terrain.streaming is True
    assert terrain.chunk_size == CHUNK
    assert terrain.tile_collision is True
    assert terrain.columns == WIN_COLS and terrain.rows == WIN_ROWS
    assert terrain.tile_size == TILE

    hero = next(o for o in loaded.objects if o.name == "Hero")
    assert hero.y_sorted is True and hero.script
    assert set(hero.animator.clips) == {"walk_down", "walk_up", "walk_side"}

    cam = next(o for o in loaded.objects if o.object_type == "Camera")
    assert cam.follow_target == "Hero"

    slime = next(o for o in loaded.objects if o.name == "SlimeTpl")
    assert slime.script
    assert set(slime.animator.clips) == {"hop", "hurt"}
    assert loaded.world_scripts[0].script == MANAGER_SCRIPT

    # The bestiary, the treasure and the King all round-trip too.
    for name in ("BruteTpl", "SprinterTpl", "BossTpl"):
        assert next(o for o in loaded.objects if o.name == name).script
    for name in ("ChestTpl", "ShrineTpl"):
        assert next(o for o in loaded.objects if o.name == name) is not None
    boss_bar = next(o for o in loaded.objects if o.name == "BossBar")
    assert boss_bar.visible is False


def test_artwork_objects_export_as_reusable_prefabs(tmp_path):
    """The good-looking art (Hero, Slime, Crystal, Slash and the props) is
    exported to the prefab library so it can be dropped into any scene. Each
    exported prefab must re-instantiate as a visible sprite that still carries
    its image and animation clips."""
    from world import World
    from prefab_manager import PrefabManager

    world = build_world()
    prefabs_dir = str(tmp_path / "prefabs")
    saved = save_prefabs(world, prefabs_dir=prefabs_dir)

    assert len(saved) == len(PREFAB_EXPORTS)
    pm = PrefabManager(prefabs_dir=prefabs_dir)
    assert sorted(pm.list_prefabs()) == sorted(saved)

    clips_by_prefab = {
        "Wildlands Hero": {"walk_down", "walk_up", "walk_side"},
        "Wildlands Slime": {"hop", "hurt"},
        "Wildlands Slime Brute": {"hop", "hurt"},
        "Wildlands Slime Sprinter": {"hop", "hurt"},
        "Wildlands Slime King": {"hop", "hurt"},
        "Wildlands Crystal": {"shimmer"},
    }
    for prefab_name in saved:
        inst = pm.instantiate(prefab_name, World(), 100, 100)
        assert inst is not None, prefab_name
        assert inst.visible is True
        assert inst.image_path
        assert inst.get_surface() is not None
        assert set(inst.animator.clips) == clips_by_prefab.get(prefab_name, set())


def test_world_starts_empty_and_the_director_carves_it(game):
    """The map is not authored — it comes into being around Hero. Wiring the
    runtime runs on_start, which streams and chisels one pump's worth of
    ground; the rest of the window is still empty (-1) until later frames."""
    terr = _obj(game, "Terrain")
    total = terr.columns * terr.rows
    empty = sum(1 for r in range(terr.origin_row, terr.origin_row + terr.rows)
                for c in range(terr.origin_col, terr.origin_col + terr.columns)
                if terr.get_tile(c, r) == -1)
    assert empty >= total - PUMP
    assert empty > 1000

    _run(game, 240)
    filled = sum(1 for r in range(terr.origin_row, terr.origin_row + terr.rows)
                 for c in range(terr.origin_col, terr.origin_col + terr.columns)
                 if terr.get_tile(c, r) != -1)
    assert filled == total
    assert _state().get("pending_tiles") == 0


def test_terrain_recenters_on_chunk_boundaries_and_hero_stays_on_ground(game):
    """Walking far enough crosses a chunk boundary; stream() recenters the
    window (advancing origin by a whole chunk) and refills it, and Hero is
    never left standing on an ungenerated (-1) tile."""
    terr = _obj(game, "Terrain")
    hero = _obj(game, "Hero")
    _run(game, 120)
    oc0, or0 = terr.origin_col, terr.origin_row

    for _ in range(6):
        _hold(game, ["d"], 60)
        _hold(game, ["s"], 60)
        _run(game, 30)

    assert terr.origin_col >= oc0 and terr.origin_row >= or0
    assert terr.origin_col % CHUNK == 0 and terr.origin_row % CHUNK == 0
    hc = int(hero.center_x // TILE)
    hr = int(hero.center_y // TILE)
    assert terr.get_tile(hc, hr) != -1, "Hero standing on the void"

    # And the world is bigger than the window it's streaming through.
    assert terr.origin_col + terr.columns > terr.columns


def test_streaming_window_stays_centered_so_the_view_never_shows_void(game):
    """The window recenters every tile (CHUNK == 1), so Hero is always
    dead-centre and the window can only drop tiles already off-screen. Walking
    *and reversing* (the case that used to reveal the trailing edge) must never
    leave an ungenerated tile anywhere in the window — including the band the
    camera shows when it lags behind a direction change."""
    terr = _obj(game, "Terrain")
    hero = _obj(game, "Hero")
    _run(game, 120)

    def window_is_centered_and_full():
        hc = int(hero.center_x // TILE)
        hr = int(hero.center_y // TILE)
        assert terr.origin_col == hc - WIN_COLS // 2
        assert terr.origin_row == hr - WIN_ROWS // 2
        for r in range(terr.origin_row, terr.origin_row + terr.rows):
            for c in range(terr.origin_col, terr.origin_col + terr.columns):
                assert terr.get_tile(c, r) != -1, (c, r)

    for key in ("d", "d", "a", "a", "w", "s", "a", "d"):
        _hold(game, [key], 90)
        _run(game, 30)   # momentum eases off, pump finishes the new edge
        window_is_centered_and_full()


def test_hero_walks_and_slides(game):
    hero = _obj(game, "Hero")
    hero.set_center(24 * TILE + TILE / 2.0, 16 * TILE + TILE / 2.0)
    _run(game, 10)
    x0 = hero.x
    _hold(game, ["d"], 90)
    assert hero.x > x0 + 150.0, "Hero didn't walk east"


def test_roll_covers_more_ground_than_a_step(game):
    """Shift is the dodge-roll: a short, fast burst of movement. Over the same
    brief window it carries Hero further than simply walking."""
    hero = _obj(game, "Hero")
    start_c = 24 * TILE + TILE / 2.0
    start_r = 16 * TILE + TILE / 2.0

    hero.set_center(start_c, start_r)
    _run(game, 10)
    wx = hero.x
    _hold(game, ["d"], 12)
    walked = hero.x - wx

    hero.set_center(start_c, start_r)
    _run(game, 10)
    rx = hero.x
    _hold(game, ["d", "shift"], 12)
    rolled = hero.x - rx

    assert rolled > walked + 25.0, (walked, rolled)


def test_hero_swings_and_hits_a_slime(game):
    """Space is the sword arc. Park Hero just north of a slime, facing down,
    and swing: a connected hit spawns the floating damage number (the miss
    case only spawns the slash flash)."""
    _run(game, 300)
    slimes = _named(game, "SlimeTpl_")
    if not slimes:
        pytest.skip("no slime den within range for this seed")
    hero = _obj(game, "Hero")
    target = slimes[0]
    hero.set_center(target.center_x, target.center_y - 30.0)
    _run(game, 2)
    _hold(game, ["space"], 2)
    assert _named(game, "FloatTpl_"), "the swing never connected"


def test_slaying_a_slime_needs_repeated_hits(game):
    """A slime has more health than one sword hit, so it takes a few swings;
    the kill is what bumps the counter. Each swing re-parks Hero next to the
    target so the knockback can't push it out of the arc."""
    _run(game, 300)
    slimes = _named(game, "SlimeTpl_")
    if not slimes:
        pytest.skip("no slime den within range for this seed")
    hero = _obj(game, "Hero")
    before = _state().get("kills", 0)
    target = slimes[0]

    for _ in range(6):
        if target not in game["world"].objects:
            break
        hero.set_center(target.center_x, target.center_y - 24.0)
        _run(game, 2)
        _hold(game, ["space"], 2)
        _run(game, 24)

    assert target not in game["world"].objects, "slime survived six swings"
    assert _state().get("kills", 0) == before + 1
    errs = [lg for lg in game["logs"]
            if isinstance(lg, (list, tuple)) and len(lg) and "error" in str(lg)]
    assert errs == [], errs[:5]


def test_props_are_decorative_and_y_sorted(game):
    """Props are spawned from templates, foot-sorted for depth, and NOT
    collidable — the ground tiles are the only thing that blocks movement,
    which keeps Hero from wedging itself in a dense forest."""
    _run(game, 240)
    props = [o for o in game["world"].objects
             if o.name.startswith(("TreeTpl_", "PineTpl_", "CactusTpl_",
                                   "RockTpl_", "ReedTpl_", "FlowerTpl_",
                                   "BushTpl_"))]
    assert props, "no props were populated"
    sampled = props[0]
    assert sampled.y_sorted is True
    assert sampled.collidable is False
    assert sampled.physics_enabled is False


def test_crystals_can_be_collected(game):
    _run(game, 240)
    crystals = _named(game, "CrystalTpl_")
    if not crystals:
        pytest.skip("no crystal den within range for this seed")
    hero = _obj(game, "Hero")
    target = crystals[0]
    before = _state().get("crystals", 0)
    hero.set_center(target.center_x, target.center_y)
    _run(game, 4)
    assert _state().get("crystals") == before + 1
    assert _find(game, target.name) is None


def test_a_slime_bumping_hero_costs_health(game):
    _run(game, 300)
    slimes = _named(game, "SlimeTpl_")
    if not slimes:
        pytest.skip("no slime den within range for this seed")
    hero = _obj(game, "Hero")
    hp = _state().get("hp", 100)
    target = slimes[0]
    hero.set_center(target.center_x, target.center_y)
    _run(game, 60)
    assert _state().get("hp", 100) < hp or _state().get("kills", 0) > 0


def test_death_shows_card_and_r_respawns(game):
    hero = _obj(game, "Hero")
    _state().set("hp", 0)
    _run(game, 3)
    assert _state().get("dead") is True
    assert hero.visible is False
    panel = _obj(game, "DeadPanel")
    assert panel.visible is True

    game["scripts"].keydown("r")
    _run(game, 3)
    assert _state().get("dead") is False
    assert _state().get("hp") == _state().get("max_hp")
    assert hero.visible is True
    assert panel.visible is False
    _run(game, 60)
    hc = int(hero.center_x // TILE)
    hr = int(hero.center_y // TILE)
    assert _obj(game, "Terrain").get_tile(hc, hr) != -1


def test_no_error_logs_while_exploring(game):
    for _ in range(4):
        _hold(game, ["d"], 40)
        _hold(game, ["w"], 40)
        _hold(game, ["a"], 40)
        _hold(game, ["s"], 40)
    _run(game, 120)
    errs = [lg for lg in game["logs"]
            if isinstance(lg, (list, tuple)) and len(lg) and "error" in str(lg)]
    assert errs == [], errs[:5]


# ─── Progression, deeds, treasure and the boss ───────────────────────────────

def test_slaying_slimes_feeds_the_level_curve(game):
    """Kills drop XP, and XP is spent on levels — each level raises the damage,
    the speed and the HP ceiling the Hero actually reads when it swings."""
    _run(game, 300)
    st = _state()
    assert st.get("level", 0) >= 1
    assert st.get("atk_dmg", 0) >= 14
    assert st.get("move_speed", 0) > 0

    # Deterministically push exactly one level's worth of XP and watch it get
    # spent on the curve rather than merely banked.
    st.set("level", 1)
    st.set("xp", 0)
    st.set("atk_dmg", 14)
    st.set("max_hp", 100)
    st.set("hp", 100)
    st.set("move_speed", 190.0)
    _run(game, 2)
    st.set("xp", 20)
    _run(game, 2)
    assert st.get("level", 0) >= 2
    assert st.get("atk_dmg", 0) >= 17
    assert st.get("max_hp", 0) >= 112
    xpbar = _obj(game, "XpBar")
    assert xpbar.max_value == 20 + (st.get("level", 1) - 1) * 18


def test_hud_reports_progression_quests_and_biomes(game):
    _run(game, 240)
    for name in ("LevelLbl", "XpBar", "QuestLbl", "SeenLbl"):
        assert _find(game, name) is not None, name
    # The deed line names the current goal.
    assert "deed" in _obj(game, "QuestLbl").text
    assert "biomes" in _obj(game, "SeenLbl").text


def test_deed_chain_advances_when_a_goal_is_met(game):
    _run(game, 60)
    qi0 = _state().get("quest_i", 0)
    assert qi0 == 0
    _state().set("kills", 6)          # first deed: slay 6 slimes
    _run(game, 4)
    assert _state().get("quest_i", 0) == qi0 + 1


def test_new_biomes_are_discovered_for_xp(game):
    _run(game, 120)
    hero = _obj(game, "Hero")
    seen = set(_state().get("seen_biomes", {}))
    for _ in range(6):
        hero.set_center(hero.center_x + 30 * TILE, hero.center_y + 30 * TILE)
        _run(game, 30)
    assert set(_state().get("seen_biomes", {})) > seen


def test_enemy_templates_bake_distinct_stats_and_never_act(game):
    """Each slime variant is the same script with its own numbers baked in.
    The hidden templates themselves must stay put and never claim the boss
    slot — only their spawn()ed copies are live."""
    _run(game, 120)
    slime = _obj(game, "SlimeTpl")
    brute = _obj(game, "BruteTpl")
    sprinter = _obj(game, "SprinterTpl")
    for t, name in ((slime, "SlimeTpl"), (brute, "BruteTpl"),
                    (sprinter, "SprinterTpl")):
        assert t.visible is False
        assert abs(t.x) < 1.0 and abs(t.y) < 1.0, "a template wandered off"
        assert repr(name) in t.script, "variant didn't bake its template name"
    assert brute.width > slime.width > sprinter.width

    boss_tpl = _obj(game, "BossTpl")
    assert boss_tpl.visible is False
    assert abs(boss_tpl.x) < 1.0 and abs(boss_tpl.y) < 1.0
    assert not _state().get("boss"), "the boss template claimed the fight"


def test_chests_and_shrines_heal_and_pay_out(game):
    _run(game, 900)
    hero = _obj(game, "Hero")
    chests = _named(game, "ChestTpl_")
    shrines = _named(game, "ShrineTpl_")
    assert chests or shrines, "no treasure ever populated the opening area"

    if chests:
        c = chests[0]
        cr = _state().get("crystals", 0)
        hero.set_center(c.center_x, c.center_y)
        _run(game, 4)
        assert _state().get("crystals", 0) >= cr + 3
        assert _find(game, c.name) is None

    if shrines:
        s = shrines[0]
        _state().set("hp", 1)
        hero.set_center(s.center_x, s.center_y)
        _run(game, 4)
        assert _state().get("hp") == _state().get("max_hp")
        assert _find(game, s.name) is None


def test_boss_rises_after_enough_kills_and_rewards_the_fall(game):
    _run(game, 60)
    _state().set("kills", 12)
    _run(game, 30)

    bosses = _named(game, "BossTpl_")
    assert bosses, "the Slime King never rose"
    king = bosses[0]
    assert _state().get("boss") == king.name
    assert _state().get("boss_max") == 260
    assert _obj(game, "BossBar").visible is True
    assert _obj(game, "BossName").visible is True

    # Make the duel survivable, then swing until the King falls.
    hero = _obj(game, "Hero")
    _state().set("max_hp", 100000)
    _state().set("hp", 100000)
    for _ in range(80):
        if king not in game["world"].objects:
            break
        hero.set_center(king.center_x, king.center_y - 24.0)
        _run(game, 3)
        _hold(game, ["space"], 2)
        _run(game, 18)

    assert king not in game["world"].objects, "the Slime King survived"
    assert _state().get("bosses", 0) >= 1
    assert _obj(game, "BossBar").visible is False
    errs = [lg for lg in game["logs"]
            if isinstance(lg, (list, tuple)) and len(lg) and "error" in str(lg)]
    assert errs == [], errs[:5]

