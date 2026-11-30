"""Tests for Tilemap sliding-window streaming."""

import pytest

from objects import Tilemap, object_from_dict


def _tm(cols=32, rows=32, ts=16, chunk=16):
    tm = Tilemap(x=0, y=0, columns=cols, rows=rows, tile_size=ts)
    tm.streaming = True
    tm.chunk_size = chunk
    return tm


def test_stream_off_is_noop():
    tm = Tilemap(x=0, y=0, columns=32, rows=32, tile_size=16)
    assert tm.stream(500, 500) is False
    assert tm.origin_col == 0 and tm.origin_row == 0


def test_first_stream_recenters_on_chunk():
    tm = _tm()
    assert tm.stream(0, 0) is True
    # Window (32 cols) centered on world tile 0 → origin -16, snapped
    # to the chunk multiple of 16 → -16.
    assert tm.origin_col == -16
    assert tm.origin_row == -16
    assert tm.x == -16 * 16
    assert tm.y == -16 * 16


def test_same_chunk_no_recenter():
    tm = _tm()
    tm.stream(0, 0)
    before = (tm.origin_col, tm.origin_row, tm.x, tm.y)
    assert tm.stream(10, 10) is False          # still the same chunk
    assert (tm.origin_col, tm.origin_row, tm.x, tm.y) == before


def test_world_tile_coords_including_negative():
    tm = _tm()
    tm.stream(0, 0)
    tm.set_tile(-16, -16, 7)                   # window's top-left corner
    assert tm.get_tile(-16, -16) == 7
    tm.set_tile(0, 0, 3)
    assert tm.get_tile(0, 0) == 3
    # Outside the window → empty, no crash
    assert tm.get_tile(10000, 10000) == -1
    assert tm.get_tile(-10000, 0) == -1


def test_overlap_preserved_on_recenter():
    tm = _tm(cols=32, rows=32, ts=16, chunk=16)
    tm.stream(0, 0)
    tm.set_tile(0, 0, 42)                      # world tile inside window
    tm.stream(64, 64)                          # move +4 tiles → same chunk?
    # 64/16 = tile 4; window centered → still chunk -16..16? tc=4 →
    # origin = floor((4-16)/16)*16 = floor(-12/16)*16 = -16 → no move.
    assert tm.get_tile(0, 0) == 42
    # Move far enough to force a recenter that still overlaps tile (0,0)
    tm.stream(256, 256)                        # tile 16 → origin floor((16-16)/16)*16 = 0
    assert tm.origin_col == 0
    # (0,0) is within the new window (0..32) and within the old
    # (-16..16) → must have been copied.
    assert tm.get_tile(0, 0) == 42


def test_far_tiles_forgotten_after_recenter():
    tm = _tm(cols=32, rows=32, ts=16, chunk=16)
    tm.stream(0, 0)
    tm.set_tile(-16, -16, 9)                   # top-left of old window
    tm.stream(1024, 1024)                      # way beyond overlap
    # New window is [48, 80); (-16,-16) is long gone.
    assert not (48 <= -16 < 80)
    assert tm.get_tile(-16, -16) == -1


def test_stream_returns_false_without_streaming():
    tm = Tilemap(x=0, y=0, columns=16, rows=16, tile_size=32)
    assert tm.streaming is False
    assert tm.stream(100, 100) is False


def test_serialization_round_trip_with_origin():
    tm = _tm()
    tm.stream(128, 64)
    tm.set_tile(10, 5, 6)
    tm.tile_collision = True
    d = tm.to_dict()
    assert d["streaming"] is True
    assert d["origin_col"] == tm.origin_col
    tm2 = object_from_dict(d)
    assert tm2.streaming is True
    assert tm2.origin_col == tm.origin_col
    assert tm2.origin_row == tm.origin_row
    assert tm2.x == tm.x and tm2.y == tm.y
    assert tm2.get_tile(10, 5) == 6
    assert tm2.tile_collision is True


def test_legacy_scene_loads_without_streaming_fields():
    tm = Tilemap(x=3, y=4, columns=8, rows=8, tile_size=32)
    tm.set_tile(1, 1, 5)
    d = tm.to_dict()
    for k in ("streaming", "chunk_size", "stream_radius",
              "origin_col", "origin_row", "tile_collision"):
        d.pop(k, None)
    # Also simulate a pre-solid_data layer entry
    for lay in d["layers"]:
        lay.pop("solid_data", None)
    tm2 = object_from_dict(d)
    assert tm2.streaming is False
    assert tm2.origin_col == 0 and tm2.origin_row == 0
    assert tm2.get_tile(1, 1) == 5
    assert tm2.tile_collision is False


def test_resize_grid_preserves_tiles_and_solids():
    tm = Tilemap(x=0, y=0, columns=8, rows=8, tile_size=16)
    tm.set_tile(2, 2, 4)
    tm.set_solid(3, 3, True)
    tm.resize_grid(12, 10)
    assert tm.get_tile(2, 2) == 4
    assert tm.is_solid(3, 3) is True
    assert tm.is_solid(0, 0) is False


def test_copy_preserves_streaming_state():
    tm = _tm()
    tm.stream(64, 64)
    tm.set_tile(1, 1, 8)
    tm2 = tm.copy()
    assert tm2.streaming is True
    assert tm2.origin_col == tm.origin_col
    assert tm2.get_tile(1, 1) == 8


def test_non_streaming_get_set_unchanged():
    """Backward compatibility: a plain tilemap's get/set_tile behave
    exactly as before (local == world when origin is 0)."""
    tm = Tilemap(x=0, y=0, columns=10, rows=10, tile_size=32)
    tm.set_tile(3, 4, 9)
    assert tm.get_tile(3, 4) == 9
    assert tm.layers[0]["tile_data"][4 * 10 + 3] == 9
