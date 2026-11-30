"""Round / pill UI widgets must not render a square block behind the face.

Regression: a UIButton's shadow and top gloss used to be plain rectangles
even when ``border_radius`` made the button a pill or a circle, so a round
button looked like a circle drawn on top of a square. A UIPanel had the
same problem for its shadow and for its semi-transparent background.
"""

import pygame

from ui_objects import UIButton, UIPanel

BG = (10, 20, 30)


def _render(widget, rect, size=(320, 200)):
    surf = pygame.Surface(size)
    surf.fill(BG)
    widget.draw(surf, rect)
    return surf


def _corners(rect):
    """Points just inside each corner of the bounding box — these are
    outside a pill/circle silhouette but inside a plain rectangle."""
    return [
        (rect.x + 2, rect.y + 2),
        (rect.right - 3, rect.y + 2),
        (rect.x + 2, rect.bottom - 3),
        (rect.right - 3, rect.bottom - 3),
    ]


def _assert_clear_corners(surf, rect):
    for pt in _corners(rect):
        assert surf.get_at(pt)[:3] == BG, f"square leaked at {pt}"


# ── Buttons ──────────────────────────────────────────────────────────────────

def test_circle_button_has_no_square_shadow_or_gloss():
    btn = UIButton("Round", width=60, height=60)
    btn.border_radius = 999            # clamped to a true circle
    btn.text = ""
    rect = pygame.Rect(40, 30, 60, 60)

    surf = _render(btn, rect)

    _assert_clear_corners(surf, rect)
    assert surf.get_at(rect.center)[:3] == btn.color


def test_pill_button_has_no_square_shadow_or_gloss():
    btn = UIButton("Pill", width=140, height=40)
    btn.border_radius = 20
    btn.text = ""
    rect = pygame.Rect(40, 30, 140, 40)

    surf = _render(btn, rect)

    _assert_clear_corners(surf, rect)
    assert surf.get_at(rect.center)[:3] == btn.color


def test_round_button_custom_texture_is_clipped_to_shape():
    btn = UIButton("Skin", width=60, height=60)
    btn.border_radius = 30
    btn.text = ""
    # Prime the texture cache directly — no file needed for this test.
    btn.bg_image_path = "skin.png"
    btn._bg_path_loaded = "skin.png"
    btn._bg_surface = pygame.Surface((4, 4))
    btn._bg_surface.fill((255, 0, 0))
    rect = pygame.Rect(40, 30, 60, 60)

    surf = _render(btn, rect)

    _assert_clear_corners(surf, rect)
    assert surf.get_at(rect.center)[:3] == (255, 0, 0)


def test_button_alpha_fades_shadow_and_face():
    btn = UIButton("Ghost", width=100, height=40)
    btn.text = ""
    btn.alpha = 0
    rect = pygame.Rect(40, 30, 100, 40)

    surf = _render(btn, rect)

    assert surf.get_at(rect.center)[:3] == BG
    # The offset shadow must fade with the button too, not linger.
    assert surf.get_at((rect.right + 1, rect.bottom + 2))[:3] == BG


def test_square_button_still_draws_its_shadow():
    btn = UIButton("Square", width=100, height=40)
    btn.border_radius = 0
    btn.text = ""
    rect = pygame.Rect(40, 30, 100, 40)

    surf = _render(btn, rect)

    assert surf.get_at(rect.center)[:3] == btn.color
    # Square buttons keep their offset drop shadow.
    assert surf.get_at((rect.right + 1, rect.bottom + 2))[:3] != BG


# ── Panels ───────────────────────────────────────────────────────────────────

def test_round_panel_has_no_square_shadow_or_background():
    panel = UIPanel("Panel", width=160, height=120)
    panel.border_radius = 40
    panel.title = ""
    panel.alpha = 255
    rect = pygame.Rect(40, 20, 160, 120)

    surf = _render(panel, rect)

    _assert_clear_corners(surf, rect)
    assert surf.get_at(rect.center)[:3] == panel.bg_color[:3]


def test_translucent_round_panel_keeps_its_rounded_corners():
    panel = UIPanel("Panel", width=160, height=120)
    panel.border_radius = 40
    panel.title = ""
    panel.alpha = 180
    rect = pygame.Rect(40, 20, 160, 120)

    surf = _render(panel, rect)

    _assert_clear_corners(surf, rect)
    # The middle is still tinted by the panel's background.
    assert surf.get_at(rect.center)[:3] != BG
