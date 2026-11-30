"""Tests for y_sorted rendering order (world.sorted_objects)."""

from objects import Part
from world import World


def _mk(name, x, y, w=10, h=10, z=0, y_sorted=False):
    p = Part(name=name, x=x, y=y, width=w, height=h)
    p.z_index = z
    p.y_sorted = y_sorted
    return p


def _order(world):
    return [o.name for o in world.sorted_objects() if o.object_type == "Part"]


def test_y_sorted_orders_by_foot_within_z_band(world):
    # tree ABOVE player (smaller foot Y) should draw first (behind)
    tree = _mk("tree", 0, 0, y_sorted=True)          # foot = 10
    player = _mk("player", 0, 100, y_sorted=True)    # foot = 110
    world.objects.extend([player, tree])             # player listed first
    assert _order(world) == ["tree", "player"]


def test_y_sorted_reverses_when_player_below(world):
    tree = _mk("tree", 0, 200, y_sorted=True)        # foot = 210
    player = _mk("player", 0, 100, y_sorted=True)    # foot = 110
    world.objects.extend([tree, player])
    assert _order(world) == ["player", "tree"]


def test_z_index_still_dominates(world):
    low_z = _mk("low", 0, 500, z=0, y_sorted=True)   # foot 510
    high_z = _mk("high", 0, 0, z=1, y_sorted=True)   # foot 10
    world.objects.extend([low_z, high_z])
    assert _order(world) == ["low", "high"]


def test_non_y_sorted_keeps_list_order(world):
    a = _mk("a", 0, 0)
    b = _mk("b", 0, 500)
    world.objects.extend([a, b])
    assert _order(world) == ["a", "b"]


def test_mixed_band_nonsorted_acts_as_foot_zero(world):
    # Non-y-sorted acts as foot 0 → draws before any y_sorted with foot > 0
    sorted_far = _mk("sorted", 0, 100, y_sorted=True)
    unsorted = _mk("unsorted", 0, 0)
    world.objects.extend([sorted_far, unsorted])
    assert _order(world) == ["unsorted", "sorted"]


def test_ui_still_drawn_after_world_objects(world):
    from ui_objects import UILabel
    world.objects.append(_mk("wp", 0, 0, y_sorted=True))
    lbl = UILabel(name="tag", x=0, y=0)
    world.objects.append(lbl)
    names = [o.name for o in world.sorted_objects()]
    assert names.index("wp") < names.index("tag")


def test_y_sorted_serialization_round_trip(world):
    p = _mk("hero", 5, 6, y_sorted=True)
    d = p.to_dict()
    assert d["y_sorted"] is True
    from objects import object_from_dict
    p2 = object_from_dict(d)
    assert p2.y_sorted is True


def test_sprite_round_trip(tmp_path):
    from objects import Sprite
    s = Sprite(name="s", x=1, y=2)
    s.y_sorted = True
    d = s.to_dict()
    from objects import object_from_dict
    s2 = object_from_dict(d)
    assert isinstance(s2, Sprite)
    assert s2.y_sorted is True
