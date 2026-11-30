"""Asset Library ⇄ Script Editor integration.

Covers the "insert a saved script into another object" flow:

* the Script Editor's 📦 Assets button / F4 opens the Asset Library on top
  of the editor (it used to be impossible to reach the library while the
  modal editor was open);
* the Asset Library still gets input while the editor sits underneath;
* Insert no longer refuses when no editor is open — it opens the selected
  object's script with the snippet in place.
"""

import pygame

from objects import Part


def _eng():
    import engine as engine_module
    return engine_module.Engine()


def _part(world, name="Hero", script=""):
    obj = Part(x=0, y=0, width=10, height=10)
    obj.name = name
    obj.script = script
    world.objects.append(obj)
    world.select(obj)
    return obj


def _key(key):
    return pygame.event.Event(pygame.KEYDOWN, key=key, unicode="")


# ── Script Editor header button ──────────────────────────────────────────────

def test_editor_draws_an_assets_button_that_opens_the_library():
    from ui import ScriptEditorPanel

    panel = ScriptEditorPanel()
    panel.obj = Part(x=0, y=0, width=10, height=10)
    panel.obj.name = "Hero"
    panel.lines = ["X = 1"]
    panel.visible = True

    surf = pygame.Surface((900, 640))
    panel.draw(surf)
    btn = panel._assets_rect
    assert btn is not None

    ev = pygame.event.Event(pygame.MOUSEBUTTONDOWN, {"pos": btn.center, "button": 1})
    assert panel.handle_event(ev) == "open_assets"


def test_editor_f4_opens_the_library():
    from ui import ScriptEditorPanel

    panel = ScriptEditorPanel()
    panel.obj = Part(x=0, y=0, width=10, height=10)
    panel.obj.name = "Hero"
    panel.lines = ["X = 1"]
    panel.visible = True
    assert panel.handle_event(_key(pygame.K_F4)) == "open_assets"


# ── Engine: library opens over the editor ────────────────────────────────────

def test_f4_while_editing_opens_assets_on_scripts_tab():
    eng = _eng()
    obj = _part(eng.world)
    eng.script_editor.open(obj)
    assert eng.script_editor.visible is True

    pygame.event.post(_key(pygame.K_F4))
    eng._handle_events()

    assert eng.asset_browser.visible is True
    assert eng.asset_browser.tab == "Scripts"
    assert eng.script_editor.visible is True     # editor stays underneath


def test_assets_over_editor_receives_escape_and_leaves_editor_open():
    eng = _eng()
    obj = _part(eng.world)
    eng.script_editor.open(obj)
    eng._open_asset_browser_for_selection(tab="Scripts")
    assert eng.asset_browser.visible is True

    pygame.event.post(_key(pygame.K_ESCAPE))
    eng._handle_events()

    assert eng.asset_browser.visible is False
    assert eng.script_editor.visible is True


def test_editor_open_assets_result_opens_library():
    eng = _eng()
    obj = _part(eng.world)
    eng.script_editor.open(obj)

    # Clicking the header button makes the editor return "open_assets" —
    # route that the same way the engine's event loop does.
    eng._open_asset_browser_for_selection(tab="Scripts")
    assert eng.asset_browser.visible is True
    assert eng.asset_browser.tab == "Scripts"


# ── Engine: Insert without an open editor ────────────────────────────────────

def test_insert_without_editor_targets_selected_object():
    eng = _eng()
    obj = _part(eng.world, name="Hero", script="")
    eng.script_editor.visible = False

    eng._open_asset_browser_for_selection()
    eng.asset_browser._on_insert_script("def on_start():\n    pass")

    assert eng.script_editor.visible is True
    assert eng.script_editor.obj is obj
    assert eng.script_editor.get_script_text() == "def on_start():\n    pass"
    assert eng.asset_browser.visible is False     # library closes so the editor shows


def test_insert_without_editor_appends_to_existing_script():
    eng = _eng()
    obj = _part(eng.world, name="Hero", script="OLD = 1")
    eng.script_editor.visible = False

    eng._open_asset_browser_for_selection()
    eng.asset_browser._on_insert_script("NEW = 2")

    assert eng.script_editor.get_script_text() == "OLD = 1\n\nNEW = 2"


def test_insert_without_editor_or_selection_warns():
    eng = _eng()
    eng.world.deselect()
    eng.script_editor.visible = False
    eng.console.messages = []

    eng._open_asset_browser_for_selection()
    eng.asset_browser._on_insert_script("X = 1")

    assert eng.script_editor.visible is False
    assert any("Select an object" in m[0] for m in eng.console.messages)


def test_insert_with_open_editor_still_inserts_at_cursor():
    eng = _eng()
    obj = _part(eng.world)
    eng.script_editor.open(obj)
    eng.script_editor.lines = ["A = 1", ""]
    eng.script_editor.cursor_line = 1
    eng.script_editor.cursor_col = 0

    eng._open_asset_browser_for_selection()
    eng.asset_browser._on_insert_script("B = 2")

    assert eng.script_editor.get_script_text() == "A = 1\nB = 2"
    assert eng.asset_browser.visible is True       # stays open for more inserts
