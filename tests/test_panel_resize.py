"""Tests for the resizable Studio panels.

The editor's explorer/properties column, the console, and the split between
explorer and properties can all be resized by dragging the splitters between
panels. This covers the pure layout maths (compute_rects honours requested
sizes, and clamps them so a panel can never be dragged shut or inverted),
the splitter grab-strip geometry and hit-testing, the drag handlers, and the
F12 reset.
"""

import os

# Headless display for full Engine() construction.
os.environ["SDL_VIDEODRIVER"] = "dummy"
os.environ["SDL_AUDIODRIVER"] = "dummy"

import pygame
import pytest

import engine as engine_module
from engine import (
    COLLAPSED_STRIP,
    CONSOLE_H,
    MIN_BODY_H,
    MIN_CONSOLE_H,
    MIN_PANEL_H,
    MIN_RIGHT_W,
    MIN_VIEWPORT_W,
    RIGHT_W,
    SPLITTER_CURSORS,
    SPLITTER_GRAB,
    TOOLBAR_H,
    compute_rects,
)

W, H = 1280, 800


# ── compute_rects: defaults are unchanged ─────────────────────────────────────

def test_defaults_match_the_pre_existing_layout():
    r = compute_rects(W, H)
    assert r["toolbar"].height == TOOLBAR_H
    assert r["explorer"].width == RIGHT_W
    assert r["properties"].width == RIGHT_W
    assert r["console"].height == CONSOLE_H
    # exp_h=None (the default) splits the body evenly.
    assert r["explorer"].height == r["properties"].height


def test_panels_tile_the_window_without_gaps_or_overlap():
    r = compute_rects(W, H)
    vp, exp, prop, con = (r["viewport"], r["explorer"],
                          r["properties"], r["console"])
    # The right column starts exactly where the viewport ends, the two
    # panels in it stack with no gap, and the console starts exactly where
    # the body ends.
    assert vp.right == exp.left == prop.left
    assert vp.top == exp.top
    assert vp.bottom == prop.bottom
    assert exp.bottom == prop.top
    assert con.top == vp.bottom
    assert con.width == W
    # The column and the console both reach the window edge.
    assert exp.right == prop.right == W
    assert con.bottom == H


# ── compute_rects: requested sizes are honoured ───────────────────────────────

def test_right_column_width_is_honoured():
    r = compute_rects(W, H, sizes={"right_w": 400})
    assert r["explorer"].width == 400
    assert r["properties"].width == 400
    assert r["viewport"].width == W - 400


def test_console_height_is_honoured():
    r = compute_rects(W, H, sizes={"console_h": 300})
    assert r["console"].height == 300
    # The body gives up exactly the extra console height.
    assert r["viewport"].height == H - TOOLBAR_H - 300


def test_explorer_split_is_honoured():
    r = compute_rects(W, H, sizes={"exp_h": 120})
    assert r["explorer"].height == 120
    assert r["properties"].height == r["viewport"].height - 120


def test_exp_h_none_means_even_split():
    r = compute_rects(W, H, sizes={"exp_h": None})
    assert r["explorer"].height == r["properties"].height


# ── compute_rects: clamping ──────────────────────────────────────────────────

def test_right_column_cannot_be_dragged_shut():
    r = compute_rects(W, H, sizes={"right_w": 0})
    assert r["explorer"].width == MIN_RIGHT_W
    assert r["properties"].width == MIN_RIGHT_W


def test_right_column_leaves_the_viewport_a_usable_minimum():
    r = compute_rects(W, H, sizes={"right_w": 10_000})
    assert r["viewport"].width == MIN_VIEWPORT_W
    assert r["explorer"].width == W - MIN_VIEWPORT_W


def test_console_cannot_be_dragged_shut():
    r = compute_rects(W, H, sizes={"console_h": 0})
    assert r["console"].height == MIN_CONSOLE_H


def test_console_cannot_squeeze_out_the_body():
    r = compute_rects(W, H, sizes={"console_h": 10_000})
    assert r["viewport"].height >= MIN_BODY_H


def test_explorer_split_keeps_properties_usable():
    # Dragging the split all the way down must not bury the Properties panel.
    r = compute_rects(W, H, sizes={"exp_h": 10_000})
    assert r["properties"].height >= MIN_PANEL_H


def test_explorer_split_keeps_explorer_usable():
    r = compute_rects(W, H, sizes={"exp_h": 0})
    assert r["explorer"].height >= MIN_PANEL_H


def test_a_tiny_window_never_produces_negative_sizes():
    r = compute_rects(320, 240, sizes={"right_w": 5, "console_h": 5,
                                       "exp_h": 5})
    for rect in r.values():
        assert rect.width >= 0
        assert rect.height >= 0


# ── compute_rects: collapse still wins over a dragged size ───────────────────

def test_collapsed_console_ignores_its_dragged_size():
    r = compute_rects(W, H, {"console": True}, {"console_h": 300})
    assert r["console"].height == COLLAPSED_STRIP


def test_both_right_panels_collapsed_squeeze_the_whole_column():
    r = compute_rects(W, H, {"explorer": True, "properties": True},
                      {"right_w": 400})
    assert r["explorer"].width == COLLAPSED_STRIP
    assert r["properties"].width == COLLAPSED_STRIP
    assert r["viewport"].width == W - COLLAPSED_STRIP


def test_one_collapsed_right_panel_keeps_the_column_width():
    r = compute_rects(W, H, {"explorer": True}, {"right_w": 400})
    assert r["explorer"].height == COLLAPSED_STRIP
    assert r["explorer"].width == r["properties"].width == 400


def test_dragged_split_survives_a_collapse_and_re_expand():
    """The user's chosen split is remembered while a panel is tucked away."""
    collapsed = {"explorer": True}
    tucked = compute_rects(W, H, collapsed, {"exp_h": 120})
    assert tucked["explorer"].height == COLLAPSED_STRIP

    restored = compute_rects(W, H, {}, {"exp_h": 120})
    assert restored["explorer"].height == 120


# ── Splitter geometry and hit-testing (needs a real Engine) ──────────────────

@pytest.fixture
def eng():
    return engine_module.Engine()


def test_three_splitters_are_offered_by_default(eng):
    assert set(eng.splitter_rects()) == {"right", "exp", "console"}


def test_splitter_strips_sit_on_the_panel_boundaries(eng):
    rects = eng.splitter_rects()
    assert rects["right"].centerx == eng.rects["viewport"].right
    assert rects["exp"].centery == eng.rects["explorer"].bottom
    assert rects["exp"].centery == eng.rects["properties"].top
    assert rects["console"].centery == eng.rects["console"].top


def test_splitter_strips_are_actually_grabbable(eng):
    """A grab strip that is only a pixel wide would be unusable."""
    for rect in eng.splitter_rects().values():
        assert rect.width >= SPLITTER_GRAB
        assert rect.height >= 1


def test_right_splitter_spans_the_body_only(eng):
    rect = eng.splitter_rects()["right"]
    vp = eng.rects["viewport"]
    assert rect.top == vp.top
    assert rect.bottom == vp.bottom


def test_splitter_at_finds_a_splitter_by_point(eng):
    strip = eng.splitter_rects()["right"]
    assert eng.splitter_at(strip.center) == "right"


def test_splitter_at_returns_none_over_plain_panels(eng):
    vp = eng.rects["viewport"]
    assert eng.splitter_at(vp.center) is None


def test_collapsed_panels_offer_no_splitter(eng):
    """Nothing to drag into when the neighbouring panel is tucked away."""
    eng.explorer.collapsed = True
    eng.console.collapsed = True
    eng._recompute_layout()
    rects = eng.splitter_rects()
    assert "exp" not in rects
    assert "console" not in rects
    assert "right" in rects          # the column itself is still there


def test_both_right_panels_collapsed_withdraw_the_column_splitter(eng):
    eng.explorer.collapsed = True
    eng.properties.collapsed = True
    eng._recompute_layout()
    assert "right" not in eng.splitter_rects()


# ── Dragging ─────────────────────────────────────────────────────────────────

def test_dragging_the_right_splitter_widens_the_column(eng):
    eng._apply_splitter_drag("right", (900, 400))
    assert eng.panel_sizes["right_w"] == W - 900
    assert eng.rects["explorer"].width == W - 900
    assert eng.rects["explorer"].x == 900


def test_dragging_the_console_splitter_grows_the_console(eng):
    eng._apply_splitter_drag("console", (600, 500))
    assert eng.panel_sizes["console_h"] == H - 500
    assert eng.rects["console"].height == H - 500
    assert eng.rects["console"].y == 500


def test_dragging_the_exp_splitter_moves_the_split(eng):
    eng._apply_splitter_drag("exp", (1000, 300))
    assert eng.panel_sizes["exp_h"] == 300 - TOOLBAR_H
    assert eng.rects["explorer"].height == 300 - TOOLBAR_H
    assert eng.rects["properties"].y == 300


def test_drag_stays_within_the_minimums(eng):
    """A drag past the edge parks the panel against its floor instead of
    collapsing or inverting the layout."""
    # Dragging the column splitter hard right can't starve the viewport.
    eng._apply_splitter_drag("right", (10, 400))
    assert eng.rects["viewport"].width == MIN_VIEWPORT_W
    # ...and hard left can't shut the column.
    eng._apply_splitter_drag("right", (W - 1, 400))
    assert eng.rects["explorer"].width == MIN_RIGHT_W

    # Same for the console, in both directions.
    eng._apply_splitter_drag("console", (600, H - 1))
    assert eng.rects["console"].height == MIN_CONSOLE_H
    eng._apply_splitter_drag("console", (600, 1))
    assert eng.rects["viewport"].height >= MIN_BODY_H

    # And the explorer/properties split can't bury either panel.
    eng._apply_splitter_drag("exp", (1000, H - 1))
    assert eng.rects["properties"].height >= MIN_PANEL_H
    eng._apply_splitter_drag("exp", (1000, TOOLBAR_H))
    assert eng.rects["explorer"].height >= MIN_PANEL_H


def test_dragging_updates_the_splitter_under_the_cursor(eng):
    """The strip stays glued to the pointer instead of running away."""
    eng._drag_splitter = "right"
    eng._apply_splitter_drag("right", (700, 400))
    assert eng.splitter_rects()["right"].centerx == 700
    eng._drag_splitter = None


# ── Cursor feedback ──────────────────────────────────────────────────────────

def test_hovering_a_vertical_splitter_sets_a_horizontal_resize_cursor(eng):
    eng._update_splitter_hover(eng.splitter_rects()["right"].center)
    assert eng._cursor_mode == pygame.SYSTEM_CURSOR_SIZEWE


def test_hovering_a_horizontal_splitter_sets_a_vertical_resize_cursor(eng):
    eng._update_splitter_hover(eng.splitter_rects()["console"].center)
    assert eng._cursor_mode == pygame.SYSTEM_CURSOR_SIZENS


def test_hovering_the_exp_splitter_uses_a_vertical_resize_cursor(eng):
    eng._update_splitter_hover(eng.splitter_rects()["exp"].center)
    assert eng._cursor_mode == pygame.SYSTEM_CURSOR_SIZENS


def test_hovering_a_panel_leaves_the_cursor_alone(eng):
    eng._update_splitter_hover(eng.rects["viewport"].center)
    assert eng._cursor_mode is None


def test_hover_follows_an_active_drag(eng):
    eng._drag_splitter = "right"
    eng._update_splitter_hover((5, 5))   # far away from any strip
    assert eng._hover_splitter == "right"
    assert eng._cursor_mode == pygame.SYSTEM_CURSOR_SIZEWE


def test_cursor_actually_changes_and_resets(eng):
    """Regression: the reset path used to call set_cursor(None), which
    pygame parses as a cursor *specification* and rejects with TypeError,
    killing the editor on the first mouse move off a splitter."""
    real = pygame.mouse.set_cursor
    calls = []

    def spy(cursor, *a, **kw):
        calls.append(cursor)
        return real(cursor, *a, **kw)   # keep the real call, so this fails
                                           # loudly if a bad value is passed

    pygame.mouse.set_cursor = spy
    try:
        eng._cursor_mode = None
        eng._update_splitter_hover(eng.splitter_rects()["right"].center)
        assert eng._cursor_mode == pygame.SYSTEM_CURSOR_SIZEWE
        eng._update_splitter_hover(eng.rects["viewport"].center)
        assert eng._cursor_mode is None
    finally:
        pygame.mouse.set_cursor = real

    assert calls == [pygame.SYSTEM_CURSOR_SIZEWE, pygame.SYSTEM_CURSOR_ARROW]


def test_every_splitter_sets_a_real_cursor(eng):
    """Regression: the cursor constant was once built by string formatting
    into a nonexistent name, and the resulting AttributeError was swallowed
    by the error handler — so the resize cursor silently never appeared."""
    real = pygame.mouse.set_cursor
    seen = []
    pygame.mouse.set_cursor = lambda c, *a, **kw: (seen.append(c), real(c, *a, **kw))[1]
    try:
        for name, rect in eng.splitter_rects().items():
            eng._cursor_mode = None
            eng._update_splitter_hover(rect.center)
            assert eng._cursor_mode == SPLITTER_CURSORS[name]
            assert seen[-1] == SPLITTER_CURSORS[name]
            assert isinstance(seen[-1], int)     # a real cursor constant
    finally:
        pygame.mouse.set_cursor = real


def test_a_failing_set_cursor_never_breaks_hover(eng, monkeypatch):
    def boom(*a, **kw):
        raise pygame.error("no cursor support here")
    monkeypatch.setattr(pygame.mouse, "set_cursor", boom)
    eng._cursor_mode = None
    eng._update_splitter_hover(eng.splitter_rects()["right"].center)
    assert eng._cursor_mode == pygame.SYSTEM_CURSOR_SIZEWE


def test_grabbing_a_splitter_pins_the_resize_cursor(eng):
    """Pressing on a strip must show the resize cursor for the whole drag,
    even though motion events no longer run the hover check."""
    strip = eng.splitter_rects()["right"]
    eng._cursor_mode = None
    pygame.event.post(pygame.event.Event(
        pygame.MOUSEBUTTONDOWN, pos=strip.center, button=1))
    eng._handle_events()
    assert eng._drag_splitter == "right"
    assert eng._cursor_mode == pygame.SYSTEM_CURSOR_SIZEWE


def test_releasing_a_splitter_re_evaluates_the_cursor(eng):
    """After the drag ends the pointer is no longer pinning the strip, so a
    pointer sitting away from any splitter goes back to the normal arrow.

    The release point has to be clear of every strip: a horizontal drag keeps
    the vertical strip glued to the pointer's x, so the release goes below
    the body, inside the console."""
    strip = eng.splitter_rects()["right"]
    pygame.event.post(pygame.event.Event(
        pygame.MOUSEBUTTONDOWN, pos=strip.center, button=1))
    eng._handle_events()
    away = eng.rects["console"].center
    assert eng.splitter_at(away) is None
    pygame.event.post(pygame.event.Event(
        pygame.MOUSEBUTTONUP, pos=away, button=1))
    eng._handle_events()
    assert eng._drag_splitter is None
    assert eng._cursor_mode is None


# ── Reset (F12) ──────────────────────────────────────────────────────────────

def test_reset_restores_the_default_layout(eng):
    eng._apply_splitter_drag("right", (700, 400))
    eng._apply_splitter_drag("console", (600, 500))
    eng.reset_panel_layout()
    assert eng.rects["explorer"].width == RIGHT_W
    assert eng.rects["console"].height == CONSOLE_H
    assert eng.rects["explorer"].height == eng.rects["properties"].height


def test_reset_clears_an_in_flight_drag(eng):
    eng._drag_splitter = "right"
    eng.reset_panel_layout()
    assert eng._drag_splitter is None


# ── Window resize keeps a dragged layout sane ────────────────────────────────

def test_layout_survives_a_window_resize(eng):
    """A dragged panel keeps its pixel width when the window grows, the way
    an IDE sidebar does — the extra room goes to the viewport."""
    eng._apply_splitter_drag("right", (900, 400))
    width_before = eng.rects["explorer"].width
    eng._on_resize(1600, 1000)
    assert eng.rects["explorer"].width == width_before
    assert eng.rects["explorer"].right == 1600
    assert eng.rects["viewport"].width == 1600 - width_before


def test_shrinking_the_window_re_clamps_an_oversized_drag(eng):
    eng._apply_splitter_drag("right", (300, 400))   # a very wide column
    eng._on_resize(700, 500)
    assert eng.rects["explorer"].width >= MIN_RIGHT_W
    assert eng.rects["viewport"].width >= MIN_VIEWPORT_W


# ── Drawing must not blow up in any state ────────────────────────────────────

@pytest.mark.parametrize("collapsed", [
    {},
    {"explorer": True},
    {"properties": True},
    {"console": True},
    {"explorer": True, "properties": True, "console": True},
])
def test_splitters_draw_in_every_collapse_state(eng, collapsed):
    for panel, key in ((eng.explorer, "explorer"),
                       (eng.properties, "properties"),
                       (eng.console, "console")):
        panel.collapsed = collapsed.get(key, False)
    eng._recompute_layout()
    eng._hover_splitter = next(iter(eng.splitter_rects()), None)
    eng._draw_splitters()      # must not raise, hovered or not
    eng._hover_splitter = None
    eng._draw_splitters()
