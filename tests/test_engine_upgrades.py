"""Unit tests for the script-facing engine upgrades:

  * input key normalization + pressed_any/released_any/held_any
  * world.query_circle / find_nearest, world_to_screen / screen_to_world
  * self.distance_to / self.state (per-object private state)
  * screen_fx.FxStack (flash / fade / tint / vignette) driven via world.*
  * world.data (read-only host data table)

These hit the real proxies in scripting.py — no scene needed — so they stay
fast and pin the exact contract an LLM-written script relies on.
"""

import pygame
import pytest

from objects import Part
from world import World
from scripting import (ObjectProxy, WorldProxy, InputProxy,
                       normalize_key, KEY_ALIASES)
from screen_fx import FxStack


@pytest.fixture(autouse=True)
def _pygame():
    pygame.init()
    pygame.display.set_mode((64, 64))
    yield


@pytest.fixture
def world():
    return World()


@pytest.fixture
def two_parts(world):
    a = Part(name="A", x=0, y=0, width=20, height=20)
    b = Part(name="B", x=100, y=0, width=20, height=20)
    world.objects.extend([a, b])
    return ObjectProxy(a), ObjectProxy(b)


# ── key normalization ─────────────────────────────────────────────────────────

def test_normalize_key_aliases():
    assert normalize_key("return") == normalize_key("enter")
    assert normalize_key("escape") == normalize_key("esc")
    assert KEY_ALIASES


def test_input_pressed_any_edge_trigger():
    inp = InputProxy()
    inp._prev_keys = {pygame.K_RETURN: False, pygame.K_SPACE: False}
    inp._keys = {pygame.K_RETURN: True, pygame.K_SPACE: False}
    assert inp.pressed_any("enter", "space") is True
    assert inp.released_any("enter", "space") is False
    assert inp.held_any("enter", "space") is True
    # release frame
    inp._prev_keys = {pygame.K_RETURN: True, pygame.K_SPACE: False}
    inp._keys = {pygame.K_RETURN: False, pygame.K_SPACE: False}
    assert inp.released_any("enter", "space") is True


# ── distance / state ──────────────────────────────────────────────────────────

def test_distance_to_other_and_point(two_parts):
    a, b = two_parts
    assert abs(a.distance_to(b) - 100.0) < 1e-6
    assert abs(a.distance_to(10, 10) - 0.0) < 1e-6


def test_state_is_per_object(two_parts):
    a, b = two_parts
    assert a.state == {}
    a.state["hp"] = 5
    assert a.state["hp"] == 5
    assert b.state == {}, "state must not leak between objects"


def test_state_assignment_requires_dict(two_parts):
    a, _ = two_parts
    a.state = {"k": 1}
    assert a.state == {"k": 1}
    with pytest.raises(AttributeError):
        a.state = 3


# ── world queries ─────────────────────────────────────────────────────────────

def test_query_circle_filters_and_sorts(world):
    a = Part(name="A", x=0, y=0, width=20, height=20)
    b = Part(name="B", x=100, y=0, width=20, height=20)
    c = Part(name="C", x=30, y=0, width=20, height=20)
    world.objects.extend([a, b, c])
    wp = WorldProxy(world)

    hits = wp.query_circle(10, 10, 60, name="A")
    assert [h.name for h in hits] == ["A"]

    near = wp.query_circle(10, 10, 200, sort=True)
    names = [h.name for h in near]
    assert names[0] == "A"
    assert "B" in names and "C" in names


def test_world_to_screen_uses_live_transform(world):
    wp = WorldProxy(world)
    world._play_cam_x = 10.0
    world._play_cam_y = 20.0
    world._play_zoom = 2.0
    assert wp.world_to_screen(30, 40) == (40.0, 40.0)
    assert wp.screen_to_world(40, 40) == (30.0, 40.0)


def test_world_to_screen_falls_back_to_camera(world):
    cam = next(o for o in world.objects if o.object_type == "Camera")
    cam.x = 5.0
    cam.y = 7.0
    cam.zoom = 1.0
    wp = WorldProxy(world)
    assert wp.world_to_screen(15, 27) == (10.0, 20.0)


# ── host data table ───────────────────────────────────────────────────────────

def test_world_data_read_only(world):
    world.host_data = {"enemy_types": [{"name": "Slime", "hp": 12}]}
    wp = WorldProxy(world)
    assert wp.data["enemy_types"][0]["name"] == "Slime"
    with pytest.raises(TypeError):
        wp.data["x"] = 1


def test_world_data_defaults_empty(world):
    assert WorldProxy(world).data == {}


# ── screen fx ─────────────────────────────────────────────────────────────────

def test_flash_lifecycle(world):
    wp = WorldProxy(world)
    wp.flash((255, 255, 255), duration=0.2, alpha=200)
    fx = world.screen_fx
    assert isinstance(fx, FxStack)
    fx.update(0.1)
    assert fx.flashes and fx.flashes[0].alpha() > 0
    fx.update(0.2)
    assert not fx.flashes


def test_fade_calls_on_done(world):
    wp = WorldProxy(world)
    hit = []
    wp.fade((0, 0, 0), duration=0.2, hold=0.1, on_done=lambda: hit.append(True))
    fx = world.screen_fx
    fx.update(0.35)
    assert hit == [True]
    assert fx.fades and fx.fades[0].current == 255   # curtain stays black
    wp.fade_in(0.2)
    fx.update(0.3)
    assert not fx.fades                            # faded back in, spent


def test_tint_and_vignette_draw(world):
    wp = WorldProxy(world)
    wp.tint((255, 0, 0), 60)
    wp.vignette(0.5)
    surf = pygame.Surface((120, 80))
    world.screen_fx.draw(surf, pygame.Rect(0, 0, 120, 80))   # must not raise
    wp.clear_screen_fx()
    assert world.screen_fx.tint is None
    assert world.screen_fx.vignette is None
