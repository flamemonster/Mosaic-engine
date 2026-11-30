"""Tests for the 'New Project' template flow (Blank / Coin Dash / Platformer /
Emberfall)."""

import os

# Headless display for panel draw() and full Engine() construction.
os.environ["SDL_VIDEODRIVER"] = "dummy"
os.environ["SDL_AUDIODRIVER"] = "dummy"

import pytest
import pygame

import engine as engine_module
from engine import NEW_PROJECT_TEMPLATES
from project_manager import ProjectManager, ProjectManagerPanel


@pytest.fixture
def pm(tmp_path):
    return ProjectManager(str(tmp_path / "projects"))


def test_templates_table_shape():
    keys = [t["key"] for t in NEW_PROJECT_TEMPLATES]
    assert keys == ["blank", "coin_dash", "platformer", "emberfall"]
    for entry in NEW_PROJECT_TEMPLATES:
        assert entry["label"] and entry["desc"] and entry["build"]


def test_template_builders_produce_worlds():
    from world import World
    blank = NEW_PROJECT_TEMPLATES[0]["build"]()
    assert isinstance(blank, World)
    assert len(blank.objects) == 1          # just the default Camera
    assert blank.objects[0].object_type == "Camera"
    for entry in NEW_PROJECT_TEMPLATES[1:]:
        w = entry["build"]()
        assert isinstance(w, World)
        assert len(w.objects) > 5
        assert callable(entry["thumb"])


def test_panel_open_defaults_to_first_template(pm):
    panel = ProjectManagerPanel(pm)
    panel.open(templates=NEW_PROJECT_TEMPLATES)
    assert panel.visible
    assert panel._templates == NEW_PROJECT_TEMPLATES
    assert panel._template_key == "blank"


def test_clicking_template_card_selects_it(pm):
    pygame.init()
    panel = ProjectManagerPanel(pm)
    panel.open(templates=NEW_PROJECT_TEMPLATES)
    surface = pygame.Surface((1280, 800))
    panel.draw(surface)                     # populates _tmpl_rects
    assert "coin_dash" in panel._tmpl_rects
    rect = panel._tmpl_rects["coin_dash"]
    evt = pygame.event.Event(pygame.MOUSEBUTTONDOWN,
                             {"button": 1, "pos": rect.center})
    panel.handle_event(evt)
    assert panel._template_key == "coin_dash"


def test_new_action_invokes_on_new_with_selected_template(pm):
    created = []
    panel = ProjectManagerPanel(pm)
    panel.open(on_new=lambda name, key: created.append((name, key)),
               templates=NEW_PROJECT_TEMPLATES)
    panel._name_input = "Demo Game"
    panel._template_key = "coin_dash"
    assert panel._handle_action("new") == "created"
    assert created == [("Demo Game", "coin_dash")]


def test_new_action_requires_a_name(pm):
    called = []
    panel = ProjectManagerPanel(pm)
    panel.open(on_new=lambda name, key: called.append((name, key)),
               templates=NEW_PROJECT_TEMPLATES)
    panel._name_input = "  "
    assert panel._handle_action("new") is None
    assert called == []


def _make_engine(tmp_path, monkeypatch):
    proj_dir = tmp_path / "created"
    proj_dir.mkdir()
    pm = ProjectManager(str(proj_dir))
    monkeypatch.setattr(engine_module, "ProjectManager", lambda: pm)
    return engine_module.Engine(), proj_dir


def test_engine_creates_coin_dash_project(tmp_path, monkeypatch):
    eng, proj_dir = _make_engine(tmp_path, monkeypatch)
    assert eng._create_new_project("My Coin Dash", "coin_dash")
    assert eng._current_project == "My Coin Dash"
    assert len(eng.world.objects) > 5
    assert (proj_dir / "My Coin Dash.json").exists()
    assert (proj_dir / "My Coin Dash.png").exists()     # template thumbnail
    assert "My Coin Dash" in eng._pm.list_projects()


def test_engine_creates_an_rpg_project_with_boss_and_manager(tmp_path, monkeypatch):
    eng, proj_dir = _make_engine(tmp_path, monkeypatch)
    assert eng._create_new_project("My RPG", "emberfall")
    assert eng._current_project == "My RPG"
    assert any(o.name == "Grimlock" for o in eng.world.objects)
    assert any(o.name == "Player" for o in eng.world.objects)
    assert [ws.name for ws in eng.world.world_scripts] == ["GameManager"]
    assert (proj_dir / "My RPG.json").exists()
    assert (proj_dir / "My RPG.png").exists()          # rendered gameplay card
    assert "My RPG" in eng._pm.list_projects()


def test_engine_blank_template_has_no_thumbnail(tmp_path, monkeypatch):
    eng, proj_dir = _make_engine(tmp_path, monkeypatch)
    assert eng._create_new_project("Empty Project", "blank")
    assert eng._current_project == "Empty Project"
    assert len(eng.world.objects) == 1
    assert (proj_dir / "Empty Project.json").exists()
    assert not (proj_dir / "Empty Project.png").exists()


def test_a_fresh_session_opens_on_the_blank_template(tmp_path, monkeypatch):
    """A new Studio session should start on an empty canvas, not on one of the
    demos - otherwise the first thing you see is a finished game you didn't
    write and have to delete before you start."""
    eng, _proj_dir = _make_engine(tmp_path, monkeypatch)
    assert len(eng.world.objects) == 1                 # just the default Camera
    assert eng.world.objects[0].object_type == "Camera"
    # Nothing from any demo leaked into the default scene.
    names = {o.name for o in eng.world.objects}
    assert not (names & {"Player", "Enemy", "Coin", "Grimlock", "Bob"})


def test_the_blank_template_is_the_default_for_new_projects(tmp_path, monkeypatch):
    """An unknown or missing template key must land on Blank rather than
    silently building a demo nobody asked for."""
    eng, _proj_dir = _make_engine(tmp_path, monkeypatch)
    assert eng._create_new_project("Fallback", "no_such_template")
    assert len(eng.world.objects) == 1


def test_engine_stops_play_before_swapping_world(tmp_path, monkeypatch):
    eng, proj_dir = _make_engine(tmp_path, monkeypatch)
    eng.is_playing = True
    eng._stop_play()
    assert not eng.is_playing
    ok = eng._create_new_project("From Play", "platformer")
    assert ok
    assert not eng.is_playing
    assert len(eng.world.objects) > 5