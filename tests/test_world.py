"""Tests for world.py — scene graph, undo/redo, serialization."""

import json

import pytest

from world import World


def test_add_part_names_increment():
    w = World()
    assert w.add_part().name == "Part1"
    assert w.add_part().name == "Part2"
    assert w.add_sprite().name == "Sprite1"


def test_undo_redo_round_trip(world):
    start_names = [o.name for o in world.objects]
    added = world.add_part(x=10, y=20)
    assert added in world.objects
    assert [o.name for o in world.objects] != start_names

    assert world.undo() is True
    assert added not in world.objects
    assert [o.name for o in world.objects] == start_names

    assert world.redo() is True
    assert any(o.name == added.name for o in world.objects)
    restored = next(o for o in world.objects if o.name == added.name)
    assert restored.x == 10 and restored.y == 20


def test_undo_removes_redundant_redo(world):
    world.add_part()
    world.add_part()
    world.undo()
    assert world.redo() is True
    # A new action after undo clears the redo stack.
    world.add_part()
    assert world.redo() is False


def test_undo_move_snapshot(world):
    p = world.add_part(x=0, y=0)
    p.x = 100
    p.y = 100
    world._push_undo()
    p.x = 500
    world.undo()
    # Undo rebuilds objects from the snapshot — look the object back up by name.
    restored = next(o for o in world.objects if o.name == p.name)
    assert restored.x == 100
    assert restored.y == 100


def test_delete_detaches_from_group(world, part_in):
    a = part_in()
    b = part_in()
    g = world.group_objects([a, b], name="Grp")
    assert a.parent is g and b.parent is g
    world.delete_object(a)
    assert a not in world.objects
    assert a.name not in g.children
    assert a.name not in g.child_local


def test_sync_all_hierarchies_ignores_ui_panels(world):
    """A UIPanel has a `children` list (so it's picked up as a parent by
    sync_all_hierarchies) but no child_local dict — the sync pass must
    skip UI parents instead of crashing (regression: AttributeError on
    parent.child_local)."""
    from ui_objects import UIPanel, UILabel
    panel = UIPanel("Hud", 0, 0, 200, 100)
    lbl = UILabel("HudTitle", 5, 5, 100, 20)
    panel.children = ["HudTitle"]
    world.objects.append(panel)
    world.objects.append(lbl)
    # Seed a stale "last transform" so the second pass enters the branch
    # that reads parent.child_local (the crash site); also confirm a
    # multi-call pass never raises and never touches the UI child's pos.
    panel._last_transform = (999.0, 999.0, 0.0, 1.0, 1.0)
    world.sync_all_hierarchies()
    world.sync_all_hierarchies()
    assert lbl.x == 5 and lbl.y == 5


def test_group_duplicate_clones_members(world, part_in):
    a = part_in()
    b = part_in()
    g = world.group_objects([a, b])
    dup = world.duplicate_object(g)
    member_names = set(g.children)
    dup_members = set(dup.children)
    assert member_names and len(member_names) == len(dup_members)
    def by_name(n):
        return next(o for o in world.objects if o.name == n)
    orig_set = {by_name(n) for n in member_names}
    dup_set = {by_name(n) for n in dup_members}
    assert not (orig_set & dup_set)   # no shared objects
    assert dup.parent is None


def test_save_load_round_trip(tmp_path, world):
    a = world.add_part(x=10, y=20)
    a.props["hp"] = {"value": 50, "type": "int", "label": "HP", "default": 50}
    ws = world.add_world_script(name="Manager")
    ws.script = "def on_start():\n    pass\n"

    path = tmp_path / "scene.json"
    assert world.save(str(path)) is True

    loaded = World()
    assert loaded.load(str(path)) is True
    names = [o.name for o in loaded.objects]
    assert a.name in names and "Camera" in names
    restored = next(o for o in loaded.objects if o.name == a.name)
    assert restored.x == 10 and restored.y == 20
    assert restored.props["hp"]["value"] == 50
    assert any(s.name == "Manager" for s in loaded.world_scripts)


def test_save_load_relinks_group_parents(tmp_path, world, part_in):
    a = part_in()
    b = part_in()
    g = world.group_objects([a, b], name="Grp")

    path = tmp_path / "scene.json"
    world.save(str(path))
    loaded = World()
    loaded.load(str(path))
    lg = next(o for o in loaded.objects if o.name == "Grp")
    loaded_by_name = {o.name: o for o in loaded.objects}
    for cname in lg.children:
        assert loaded_by_name[cname].parent is lg


def test_snapshot_restore_preserves_script_text(world):
    p = world.add_part(x=0, y=0)
    p.script = "def on_start():\n    pass\n"
    snap = world.create_play_snapshot()
    p.x = -999
    p.script = "def on_start():\n    print('edited')\n"
    world.restore_play_snapshot(snap)
    restored = next(o for o in world.objects if o.name == p.name)
    # Position reverts...
    assert restored.x == 0
    # ...but hot-loaded script text survives Stop.
    assert "print('edited')" in restored.script


def test_find_by_tag(world):
    p1 = world.add_part()
    p2 = world.add_part()
    comp = p1.components.add_new("Tag")
    comp.tag = "enemy"
    comp2 = p2.components.add_new("Tag")
    comp2.tag = "enemy"
    p2.components.add_new("Collider")   # unrelated component
    found = world.find_by_tag("enemy")
    assert len(found) == 2
    assert {o.name for o in found} == {p1.name, p2.name}
    assert world.find_by_tag("nope") == []


def test_select_at_uses_visibility_and_lock(world, part_in):
    top = part_in(x=0, y=0, w=50, h=50, name="Top")
    bottom = part_in(x=0, y=0, w=50, h=50, name="Bottom")
    top.z_index = 10
    assert world.select_at(25, 25) is top
    bottom.z_index = 20
    assert world.select_at(25, 25) is bottom
    bottom.locked = True
    assert world.select_at(25, 25) is top
    top.visible = False
    # All parts are now invisible/locked — nothing selectable at a point the
    # default Camera (0,0,32,32) doesn't cover.
    assert world.select_at(500, 500) is None
    assert world.selected is None


def test_undo_gesture_noop_skips_snapshot(world):
    world.add_part(x=10, y=20)
    before = len(world._undo_stack)   # add_part already pushed its own step
    snap = world.begin_undo_gesture()
    world.end_undo_gesture(snap)      # nothing changed during the gesture
    assert len(world._undo_stack) == before


def test_undo_gesture_commits_real_edit(world):
    p = world.add_part(x=0, y=0)
    snap = world.begin_undo_gesture()
    p.x = 300; p.y = 250
    world.end_undo_gesture(snap)
    assert world.undo() is True
    restored = next(o for o in world.objects if o.name == p.name)
    assert restored.x == 0 and restored.y == 0
    assert world.redo() is True
    restored = next(o for o in world.objects if o.name == p.name)
    assert restored.x == 300 and restored.y == 250


def test_undo_gesture_none_is_safe(world):
    world.add_part()
    before = len(world._undo_stack)
    world.end_undo_gesture(None)      # snapshotting failed → no crash, no step
    assert len(world._undo_stack) == before