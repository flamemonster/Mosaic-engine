"""Headless tests for ProjectManager autosave + backup rotation."""

import os
import shutil
import sys
import tempfile

import pytest


@pytest.fixture
def pm():
    from project_manager import ProjectManager
    tmp = tempfile.mkdtemp(prefix="pm_test_")
    try:
        yield ProjectManager(tmp)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def _world_with_part():
    from world import World
    from objects import Part
    w = World()
    p = Part(x=0, y=0, width=20, height=20)
    p.name = "Block"
    w.objects.append(p)
    return w


def test_autosave_rotates_backups(pm):
    w = _world_with_part()
    path = pm.autosave("My Game", w)
    assert os.path.exists(path)

    # Three more autosaves → up to max_backups .bak files, oldest dropped
    for _ in range(5):
        pm.autosave("My Game", w, max_backups=3)
    baks = sorted(f for f in os.listdir(pm.projects_dir)
                  if f.startswith("My Game.bak."))
    assert len(baks) == 3
    for i, f in enumerate(baks):
        assert f == f"My Game.bak.{i}.json"


def test_autosave_writes_valid_json(pm):
    w = _world_with_part()
    pm.autosave("Demo", w)
    pm.autosave("Demo", w)
    import json
    with open(os.path.join(pm.projects_dir, "Demo.json")) as f:
        data = json.load(f)
    assert "objects" in data
    assert any(o.get("name") == "Block" for o in data["objects"])


def test_backups_excluded_from_project_list(pm):
    w = _world_with_part()
    pm.autosave("Visible", w)
    pm.autosave("Visible", w)
    names = pm.list_projects()
    assert "Visible" in names
    assert all("bak" not in n for n in names)
    assert all(
        f == "Visible.json" or ".bak." in f or f.startswith("_")
        for f in os.listdir(pm.projects_dir) if f.endswith(".json"))