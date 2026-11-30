"""Debug / profiler overlay (F11) tests.

Coverage: _debug_stats never crashes — even on a bare object with zero
attributes — and draw_debug_overlay renders on the dummy display for both
a minimal engine stand-in and a fully constructed Engine.
"""

import pygame
from ui import _debug_stats


def test_debug_stats_survives_bare_object():
    class Bare:
        pass
    stats = _debug_stats(Bare())
    assert stats["fps_v"] == 0.0
    assert stats["upd_avg"] == "--"
    assert stats["drw_avg"] == "--"


def test_debug_stats_on_real_engine():
    import engine as engine_module
    eng = engine_module.Engine()
    stats = _debug_stats(eng)
    assert stats["n_objects"] >= 1          # default Camera
    assert stats["project"] is None
    assert stats["is_playing"] is False
    assert isinstance(stats["frame"], int)


def test_debug_overlay_draws_on_minimal_engine():
    from ui import draw_debug_overlay
    class Minimal:
        def __init__(self):
            self._perf = {"update_ms": [0.001] * 60, "draw_ms": [0.001] * 60}
    surf = pygame.Surface((400, 300))
    draw_debug_overlay(surf, pygame.Rect(0, 0, 400, 300), Minimal())   # no crash


def test_debug_overlay_draws_on_real_engine():
    import engine as engine_module
    from ui import draw_debug_overlay
    eng = engine_module.Engine()
    eng._perf["update_ms"] = [0.001, 0.002]
    eng._perf["draw_ms"] = [0.003, 0.004]
    surf = pygame.Surface((400, 300))
    draw_debug_overlay(surf, pygame.Rect(0, 0, 400, 300), eng)   # no crash