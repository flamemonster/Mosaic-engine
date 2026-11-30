"""Tests for the persistent player avatar (avatar.py + renderer/world wiring).

The avatar belongs to the user; a project opts in via world.use_player_avatar.
The renderer swaps the avatar in for the player object when opted in.
"""

import pygame
import pytest

from avatar import (AvatarProfile, DIRECTIONS, FACES, HATS, HAIR_STYLES, PANTS_COLORS,
                    SHIRT_COLORS, SKIN_TONES, load_avatar, save_avatar,
                    find_player_object, is_avatar_player, render_avatar,
                    render_name_tag)
from avatar_animation_ui import sample_avatar_clip
from avatar_ui import AvatarEditor
import avatar_ui
from components import TagComponent
from objects import Part
from renderer import Renderer
from world import World


def _avatar_surface(w=80, h=140):
    return pygame.Surface((w, h), pygame.SRCALPHA)


def _avatar_world(opt_in=False, gravity=800.0):
    world = World()
    world.gravity = gravity
    world.use_player_avatar = opt_in
    player = Part(x=100.0, y=50.0, width=50, height=50)
    player.name = "Player"
    world.objects.append(player)
    return world


# ─── Profile ───────────────────────────────────────────────────────────────────

def test_default_profile_shape():
    p = AvatarProfile()
    assert p.name == "Player"
    assert p.skin == SKIN_TONES[1]
    assert p.shirt == SHIRT_COLORS[1]
    assert p.pants == PANTS_COLORS[0]
    assert p.hair_style == "Short"
    assert p.face == "Smile"
    assert p.hat == "None"


def test_profile_round_trip():
    profile = AvatarProfile(name="Zephyr", skin=(200, 120, 60), shirt=(90, 160, 230),
                            pants=(40, 50, 90), hair_color=(230, 200, 120),
                            hair_style="Spiky", face="Cool", hat="Crown")
    data = profile.to_dict()
    restored = AvatarProfile.from_dict(data)
    assert restored.name == "Zephyr"
    assert list(restored.skin) == list(profile.skin)
    assert list(restored.shirt) == list(profile.shirt)
    assert list(restored.pants) == list(profile.pants)
    assert list(restored.hair_color) == list(profile.hair_color)
    assert restored.hair_style == "Spiky"
    assert restored.face == "Cool"
    assert restored.hat == "Crown"


def test_profile_clamps_and_falls_back_on_bad_data():
    bad = AvatarProfile.from_dict({
        "name": "   ",
        "skin": [300, -5, 99],
        "shirt": "not-a-color",
        "pants": None,
        "hair_color": [10, 10],
        "hair_style": "Ziggy",
        "face": "Unknown",
        "hat": "Wizard",
    })
    assert bad.name == "Player"
    # Out-of-range values get clamped into the 0-255 RGB space.
    assert list(bad.skin) == [255, 0, 99]
    assert bad.shirt == SHIRT_COLORS[1]
    assert bad.pants == PANTS_COLORS[0]
    assert bad.hair_style == "Short"
    assert bad.face == "Smile"
    assert bad.hat == "None"


def test_profile_randomize_and_reset():
    profile = AvatarProfile(name="KeepMe")
    profile.randomize()
    assert profile.hair_style in HAIR_STYLES
    assert profile.face in FACES
    assert profile.hat in HATS
    profile.reset()
    assert profile.name == "KeepMe"
    assert profile.hair_style == "Short"
    assert profile.face == "Smile"
    assert profile.hat == "None"


# ─── Persistence ───────────────────────────────────────────────────────────────

def test_save_and_load_avatar_round_trip(tmp_path):
    path = str(tmp_path / "avatar.json")
    profile = AvatarProfile(name="Pixel")
    assert save_avatar(profile, path) is True
    assert load_avatar(path).name == "Pixel"
    assert load_avatar(path).shirt == profile.shirt


def test_load_avatar_missing_file_returns_default(tmp_path):
    assert load_avatar(str(tmp_path / "does_not_exist.json")).name == "Player"


# ─── Player detection ──────────────────────────────────────────────────────────

def test_find_player_object_by_tag(world):
    player = Part(x=0, y=0, width=40, height=40)
    player.name = "Body"
    player.components.add(TagComponent())
    player.components.get_by_type("Tag").tag = "player"
    world.objects.append(player)
    assert find_player_object(world) is player


def test_find_player_object_by_name_case_insensitive(world):
    world.objects.append(Part(x=0, y=0, width=40, height=40))
    player = next(o for o in world.objects if o.object_type == "Part")
    player.name = "PLAYER"
    assert find_player_object(world) is player


def test_find_player_object_none_without_player(world):
    assert find_player_object(world) is None


def test_is_avatar_player_respects_opt_in(world):
    player = Part(x=0, y=0, width=40, height=40)
    player.name = "Player"
    world.objects.append(player)
    found = find_player_object(world)
    world.use_player_avatar = False
    assert is_avatar_player(world, found) is False
    world.use_player_avatar = True
    assert is_avatar_player(world, found) is True
    assert is_avatar_player(world, None) is False


def test_is_avatar_player_automatic_when_player_exists(world):
    # Flag None means "automatic": naming/tagging a player turns the avatar on.
    player = Part(x=0, y=0, width=40, height=40)
    player.name = "Player"
    world.objects.append(player)
    found = find_player_object(world)
    assert found is player
    assert world.use_player_avatar is None
    assert is_avatar_player(world, found) is True
    world.use_player_avatar = False   # explicit opt-out still wins
    assert is_avatar_player(world, found) is False


# ─── Rendering ──────────────────────────────────────────────────────────────────

def test_render_avatar_all_directions_and_poses():
    profile = AvatarProfile(name="Tester")
    for direction in DIRECTIONS:
        surface = _avatar_surface()
        render_avatar(surface, profile, pygame.Rect(0, 0, 80, 140),
                      direction=direction)
        rect = surface.get_bounding_rect()
        assert rect.width > 0, direction
        assert rect.height > 0, direction

    pose = {"head": 0.0, "torso": 20.0, "left_arm": -30.0, "right_arm": 10.0,
            "left_leg": 5.0, "right_leg": -5.0}
    surface = _avatar_surface()
    render_avatar(surface, profile, pygame.Rect(0, 0, 80, 140),
                  direction="right", pose=pose, walking=False)
    assert surface.get_bounding_rect().width > 0


def test_sample_avatar_clip_interpolates():
    clip = {"name": "Idle", "duration": 2.0, "loop": True,
            "keyframes": [{"time": 0.0, "pose": {"head": 0}},
                          {"time": 2.0, "pose": {"head": 90}}]}
    pose = sample_avatar_clip(clip, 1.0)
    assert pose["head"] == pytest.approx(45.0)
    assert sample_avatar_clip(clip, 99.0)["head"] == pytest.approx(45.0)


def test_render_name_tag_draws():
    surface = pygame.Surface((200, 200), pygame.SRCALPHA)
    render_name_tag(surface, "Zed", 100, 100, vp_rect=pygame.Rect(0, 0, 200, 200))
    assert surface.get_bounding_rect().width > 0


# ─── World persistence ─────────────────────────────────────────────────────────

def test_world_avatar_defaults_auto_on_player(world):
    # None = automatic: an avatar is used whenever a player object exists.
    assert world.use_player_avatar is None
    assert world.avatar_animations == []


def test_world_avatar_flag_round_trip(tmp_path, world):
    world.use_player_avatar = True
    world.avatar_animations = [{
        "name": "Idle", "duration": 1.0, "loop": True,
        "keyframes": [{"time": 0.0, "pose": {"head": 0, "torso": 0, "left_arm": 0,
                                              "right_arm": 0, "left_leg": 0, "right_leg": 0}},
                      {"time": 1.0, "pose": {"head": 0, "torso": 0, "left_arm": 0,
                                             "right_arm": 0, "left_leg": 0, "right_leg": 0}}],
    }]
    path = str(tmp_path / "world.json")
    assert world.save(path) is True
    fresh = World()
    assert fresh.load(path) is True
    assert fresh.use_player_avatar is True
    assert len(fresh.avatar_animations) == 1


# ─── Renderer integration ──────────────────────────────────────────────────────

def _draw(world, renderer, **kwargs):
    surface = pygame.Surface((1020, 628), pygame.SRCALPHA)
    renderer.draw_objects(surface, pygame.Rect(0, 0, 1020, 628),
                          world, dt=1 / 60, **kwargs)
    return surface


def test_renderer_draws_avatar_when_opted_in(monkeypatch):
    world = _avatar_world(opt_in=True)
    renderer = Renderer()
    renderer.avatar_profile = AvatarProfile(name="Zed")
    calls = []

    def fake_render_avatar(surface, profile, rect, **kwargs):
        calls.append((profile, rect, kwargs))

    monkeypatch.setattr("renderer.render_avatar", fake_render_avatar)
    _draw(world, renderer)

    assert len(calls) == 1
    profile, rect, kwargs = calls[0]
    assert profile.name == "Zed"
    assert rect.width > 0 and rect.height > 0
    assert kwargs.get("direction") == "front"


def test_renderer_draws_avatar_mirrored_by_direction(monkeypatch):
    world = _avatar_world(opt_in=True)
    renderer = Renderer()
    renderer.avatar_profile = AvatarProfile(name="Zed")
    calls = []

    def fake_render_avatar(surface, profile, rect, **kwargs):
        calls.append(kwargs)

    monkeypatch.setattr("renderer.render_avatar", fake_render_avatar)
    player = next(o for o in world.objects if o.object_type == "Part")
    player.velocity_x = -40.0
    _draw(world, renderer)
    assert calls[0].get("direction") == "left"


def test_renderer_keeps_part_when_avatar_not_opted_in(monkeypatch):
    world = _avatar_world(opt_in=False)
    renderer = Renderer()
    renderer.avatar_profile = AvatarProfile(name="Zed")
    calls = []

    def fake_render_avatar(surface, profile, rect, **kwargs):
        calls.append(1)

    monkeypatch.setattr("renderer.render_avatar", fake_render_avatar)
    _draw(world, renderer)
    assert calls == []


def test_renderer_gates_name_tag(monkeypatch):
    renderer = Renderer()
    renderer.avatar_profile = AvatarProfile(name="Zed")
    tags = []

    def fake_tag(surface, name, cx, top, vp_rect=None, zoom=1.0):
        tags.append(name)

    monkeypatch.setattr("renderer.render_name_tag", fake_tag)
    world = _avatar_world(opt_in=True)
    _draw(world, renderer)
    assert tags == []

    renderer.show_avatar_names = True
    _draw(world, renderer)
    assert tags == ["Zed"]


# ─── Editor integration ───────────────────────────────────────────────────────

def test_avatar_editor_opens_with_world_and_saves_opt_in(monkeypatch):
    world = World()
    editor = AvatarEditor()
    assert editor.world is None
    assert editor.project_enabled is False

    editor.open(profile=AvatarProfile(name="Zed"), world=world)
    assert editor.visible is True
    assert editor.project_enabled is True    # auto: avatar on when a player exists

    world.use_player_avatar = True
    editor.open(profile=AvatarProfile(name="Zed"), world=world)
    assert editor.project_enabled is True

    editor.profile.name = "Zed2"
    saved = []

    def fake_save(profile, path=None):
        saved.append(profile)
        return True

    monkeypatch.setattr(avatar_ui, "save_avatar", fake_save)
    on_save = lambda: saved.append("world-flags")
    editor.open(profile=AvatarProfile(name="Zed"), world=world, on_save=on_save)
    editor._run_action("save")
    assert editor.saved is True
    assert isinstance(saved[0], AvatarProfile)
    assert "world-flags" in saved
    assert world.use_player_avatar is True


def test_avatar_editor_draw_and_close_do_not_raise():
    editor = AvatarEditor()
    surface = pygame.Surface((600, 500), pygame.SRCALPHA)
    editor.visible = True
    editor.world = World()
    editor.world.use_player_avatar = True
    editor.draw(surface)                 # draws the modal
    editor.handle_event(pygame.event.Event(pygame.MOUSEBUTTONDOWN, button=1,
                                           pos=(300, 250)))
    editor.handle_event(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_ESCAPE))
    assert editor.visible is False
