"""Editor-side snippet library + Explorer syntax-error badge tests.

Coverage: the Script Editor's 🧩 Snippets dropdown (toggle, item insert,
outside-click close, wheel scroll) and the Explorer's red error badge
shown on rows whose scripts fail to compile (world scripts and objects).
"""

import pygame


def _editor():
    from ui import ScriptEditorPanel
    panel = ScriptEditorPanel()
    panel.visible = True
    panel.lines = ["def on_start():", "    pass", ""]
    panel.cursor_line = 0
    panel.cursor_col = 0
    return panel


def _click(panel, surface, pos):
    ev = pygame.event.Event(pygame.MOUSEBUTTONDOWN, {"pos": pos, "button": 1})
    return panel.handle_event(ev)


# ── Syntax lint helper ────────────────────────────────────────────────────────

def _explorer():
    from ui import ExplorerPanel
    return ExplorerPanel(pygame.Rect(0, 60, 220, 600))


def test_syntax_ok_valid_and_empty():
    ex = _explorer()
    assert ex._syntax_ok("") is True
    assert ex._syntax_ok("  ") is True
    assert ex._syntax_ok("def on_update(dt):\n    pass") is True


def test_syntax_ok_catches_broken_indent_and_global():
    ex = _explorer()
    assert ex._syntax_ok("def on_update(dt):") is False
    assert ex._syntax_ok("def on_update(dt):\n  pass\n pass") is False
    assert ex._syntax_ok("SPEED = 1\n\ndef t():\n    SPEED += 1\n    global SPEED") is False


def test_syntax_ok_cached_returns_same_result():
    ex = _explorer()
    src = "def on_update(dt):\n    print('x')"
    assert ex._syntax_ok(src) is True
    before = dict(ex._script_lint_cache)
    assert ex._syntax_ok(src) is True
    assert ex._script_lint_cache == before


def _object_with_script(world, code, name="Bad"):
    from objects import Part
    part = Part(x=0, y=0, width=50, height=50)
    part.name = name
    part.script = code
    world.objects.append(part)
    return part


def test_obj_has_syntax_error_flags_broken_script(world):
    ex = _explorer()
    good = _object_with_script(world, "print('hi')")
    bad = _object_with_script(world, "def broken(:", name="Bad")
    assert ex._obj_has_syntax_error(good) is False
    assert ex._obj_has_syntax_error(bad) is True
    assert ex._obj_has_syntax_error(_object_with_script(world, "", name="Empty")) is False


def test_obj_has_syntax_error_checks_script_components(world):
    from components import ScriptComponent
    ex = _explorer()
    part = _object_with_script(world, "print('ok')")
    part.components.add(ScriptComponent(name="Script", script="def nope(:"))
    assert ex._obj_has_syntax_error(part) is True


def test_explorer_draw_runs_with_broken_object(world):
    _object_with_script(world, "def broken(:", name="Bad")
    ex = _explorer()
    surf = pygame.Surface((300, 760))
    ex.draw(surf, world)   # must not raise
    _object_with_script(world, "fine = 1", name="Good")
    ex.draw(surf, world)


def test_explorer_world_script_syntax_badge(world):
    ws = world.add_world_script("GlobalThings")
    ws.script = "def oops(:"
    ex = _explorer()
    surf = pygame.Surface((300, 760))
    ex.draw(surf, world)
    assert ex._syntax_ok(ws.script) is False


# ── Snippets dropdown ─────────────────────────────────────────────────────────

def test_snippet_button_toggles_dropdown():
    panel = _editor()
    surf = pygame.Surface((900, 640))
    panel.draw(surf)
    btn = panel._snippets_rect
    assert btn is not None

    _click(panel, surf, (btn.centerx, btn.centery))
    assert panel._snippets_open is True
    assert panel._snippets_items           # loaded lazily from the library

    _click(panel, surf, (btn.centerx, btn.centery))
    assert panel._snippets_open is False


def test_snippet_item_click_inserts_at_cursor():
    panel = _editor()
    # Put the cursor at the end of the file so insertion appends cleanly
    panel.cursor_line = len(panel.lines) - 1
    panel.cursor_col = len(panel.lines[-1])
    surf = pygame.Surface((900, 640))
    panel.draw(surf)
    btn = panel._snippets_rect

    _click(panel, surf, (btn.centerx, btn.centery))
    assert panel._snippets_open is True
    panel.draw(surf)
    items = dict(panel._snippet_item_rects)
    assert items

    name = "Button click handler"
    rect = items[name]
    _click(panel, surf, (rect.centerx, rect.centery))
    assert panel._snippets_open is False
    assert panel.lines[0] == "def on_start():"         # original preserved
    joined = "\n".join(panel.lines)
    assert joined.count("def on_start():") == 1
    assert "on_click():" in joined or "pass" in panel.lines[-1]


def test_snippet_insert_is_undoable():
    panel = _editor()
    panel._insert_snippet("Lifecycle (on_start/on_update)")
    assert len(panel._undo_stack) == 1
    panel._undo()
    assert "\n".join(panel.lines) == "def on_start():\n    pass\n"


def test_snippet_click_outside_closes_dropdown_and_reaches_code():
    panel = _editor()
    surf = pygame.Surface((900, 640))
    panel.draw(surf)
    btn = panel._snippets_rect
    _click(panel, surf, (btn.centerx, btn.centery))
    assert panel._snippets_open is True

    # Click the code area (away from the list) — closes dropdown, no crash
    _click(panel, surf, (40, 40))
    assert panel._snippets_open is False


def test_snippet_list_wheel_scrolls():
    from script_library import ScriptLibrary
    panel = _editor()
    panel._snippets_open = True
    panel._snippets_items = [f"snippet {i}" for i in range(40)]
    panel._snippet_scroll = 5

    ev = pygame.event.Event(pygame.MOUSEBUTTONDOWN, {"pos": (10, 10), "button": 4})
    panel.handle_event(ev)
    assert panel._snippet_scroll == 2

    ev = pygame.event.Event(pygame.MOUSEBUTTONDOWN, {"pos": (10, 10), "button": 5})
    panel.handle_event(ev)
    assert panel._snippet_scroll == 5
