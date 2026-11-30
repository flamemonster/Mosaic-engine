"""Tests for the spatial-hash broadphase in physics.py.

The broadphase must NEVER miss a pair the exact overlap test would find
(correctness), while pruning pairs that are provably too far apart to
matter (that's the whole point). These tests check both against a
brute-force reference over many randomized layouts.
"""

import random

from objects import Part
from physics import PhysicsEngine
from world import World


def _collidable(world):
    """Same base filter update() applies before broadphase runs."""
    return [o for o in world.objects
            if o.object_type != "Camera" and getattr(o, "collidable", True)]


def _brute_aabb_pairs(objs, eng):
    aabbs = [eng._aabb(o) for o in objs]
    out = set()
    for i in range(len(objs)):
        x0a, y0a, x1a, y1a = aabbs[i]
        for j in range(i + 1, len(objs)):
            x0b, y0b, x1b, y1b = aabbs[j]
            if x1a >= x0b and x1b >= x0a and y1a >= y0b and y1b >= y0a:
                out.add((i, j))
    return out


def _brute_active_pairs(objs, eng):
    out = set()
    for i in range(len(objs)):
        for j in range(i + 1, len(objs)):
            a, b = objs[i], objs[j]
            if not eng._layers_match(a, b):
                continue
            if eng._overlaps(a, b):
                out.add(frozenset((id(a), id(b))))
    return out


def _random_world(rnd, count=50, spread=2000.0):
    w = World()
    for _ in range(count):
        p = Part(x=rnd.uniform(-spread, spread), y=rnd.uniform(-spread, spread),
                 width=rnd.uniform(10, 120), height=rnd.uniform(10, 120))
        if rnd.random() < 0.4:
            p.rotation = rnd.choice([25.0, 45.0, 90.0, 135.0])
        if rnd.random() < 0.2:
            p.shape = "circle"
        p.physics_enabled = rnd.random() < 0.5
        w.objects.append(p)
    return w


def test_far_apart_objects_have_no_candidates():
    eng = PhysicsEngine()
    w = World()
    objs = []
    for i in range(20):
        p = Part(name=f"P{i}", x=i * 500, y=i * 500, width=40, height=40)
        w.objects.append(p)
        objs.append(p)
    cands = list(eng._spatial_candidates(objs))
    assert cands == []


def test_overlapping_objects_are_candidates():
    eng = PhysicsEngine()
    w = World()
    a = Part(name="A", x=0, y=0, width=40, height=40)
    b = Part(name="B", x=10, y=10, width=40, height=40)
    w.objects += [a, b]
    cands = list(eng._spatial_candidates([a, b]))
    assert cands == [(0, 1)]
    assert frozenset((id(a), id(b))) in eng._broadphase_pairs([a, b])


def test_exactly_flush_objects_still_candidates():
    """Perfectly-flush objects ARE overlapping (inclusive overlap test), so
    the broadphase must keep the pair even though the AABB boundaries land
    on the same — or 1-ULP-apart — floats (regression for a real bug)."""
    eng = PhysicsEngine()
    eng.start()
    w = World()
    bottom = Part(name="Ground", x=0, y=100, width=200, height=40)
    top = Part(name="Box", x=50, y=60, width=40, height=40)
    w.objects += [bottom, top]
    assert top.y + top.height == bottom.y          # exactly flush
    assert eng._overlaps(bottom, top)
    assert (0, 1) in list(eng._spatial_candidates([bottom, top]))
    eng.update(w, 1 / 60.0)
    assert frozenset((id(bottom), id(top))) in eng._active_pairs


def test_candidates_match_brute_force_aabb():
    """The hash must return EXACTLY the AABB-overlapping pairs — it prunes
    nothing that could overlap, including rotated/circle objects."""
    eng = PhysicsEngine()
    rnd = random.Random(20260913)
    for _ in range(25):
        w = _random_world(rnd)
        objs = _collidable(w)
        assert set(eng._spatial_candidates(objs)) == _brute_aabb_pairs(objs, eng)


def test_active_pairs_match_brute_force_after_updates():
    """The active set records overlaps detected before dynamic push-out.
    Disable that response here so the brute-force comparison uses those same
    positions instead of comparing pre-resolution contacts to post-resolution
    geometry."""
    eng = PhysicsEngine()
    eng.start()
    eng.broadphase_cell = 32.0
    eng._resolve_dynamic_pairs = lambda *args: None
    rnd = random.Random(42)
    for _ in range(10):
        w = _random_world(rnd, count=60, spread=800.0)
        for _step in range(4):
            eng.update(w, 1 / 60.0)
            objs = _collidable(w)
            assert eng._active_pairs == _brute_active_pairs(objs, eng)


def test_rotated_parallel_free_after_update(world):
    """Lots of deliberately NEAR but NON-overlapping objects: the exact test
    should never create pairs for them, and the hash shouldn't skip any."""
    eng = PhysicsEngine()
    eng.start()
    eng.broadphase_cell = 16.0
    w = world
    # A grid of small parts with tiny gaps — dense enough to be in the same
    # cells, distinct enough to never actually touch.
    sized = 30
    for gx in range(sized):
        for gy in range(sized):
            p = Part(name=f"{gx}_{gy}", x=gx * 42, y=gy * 42, width=40, height=40)
            p.physics_enabled = False
            w.objects.append(p)
    eng.update(w, 1 / 60.0)
    objs = _collidable(w)
    assert eng._active_pairs == _brute_active_pairs(objs, eng)
    assert not any(eng._overlaps(objs[i], objs[j])
                   for i in range(len(objs)) for j in range(i + 1, len(objs)))
    assert eng._active_pairs == set()


def test_rotation_uses_conservative_aabb():
    """A long rotated slab must still find a true collision at its far tip,
    which lies outside its unrotated rect — the hash AABB for rotated
    objects must follow the OBB, not the plain rect."""
    eng = PhysicsEngine()
    eng.start()
    w = World()
    # 200x40 slab rotated 90° sits at x[180,220] (pygame rotates by -90°).
    slab = Part(name="Slab", x=100, y=50, width=200, height=40)
    slab.rotation = 90.0
    follower = Part(name="Tip", x=176, y=0, width=40, height=40)
    follower.physics_enabled = True
    w.objects += [slab, follower]
    objs = _collidable(w)
    assert eng._overlaps(slab, follower)
    assert (0, 1) in set(eng._spatial_candidates(objs))
    eng.update(w, 1 / 60.0)
    assert frozenset((id(slab), id(follower))) in eng._active_pairs
