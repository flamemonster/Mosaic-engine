"""Headless tests for the Studio panels' script visibility.

Coverage: a legacy script written via F2 on an object (the obj.script
field) is now surfaced in the Explorer tree just like Script components
(a "📜 Script (F2)" row), click opens the Script Editor, the row's ✕
clears the script, and the Properties panel shows an Edit Script button
for world objects that carry a legacy script.
"""

import pygame


def _make_part(world, name="Part", script=""):
    from objects import Part
    part = Part(x=10, y=10, width=50, height=50)
    part.name = name
    part.script = script
    world.objects.append(part)
    return part


def _explorer():
    from ui import ExplorerPanel
    return ExplorerPanel(pygame.Rect(0, 60, 220, 600))


def _draw(explorer, world):
    surf = pygame.Surface((300, 760))
    explorer.draw(surf, world)
    return surf


def _row_y(explorer, world, row_type_target, obj):
    """Screen-space y of the first row for a given object."""
    list_rect = explorer._list_rect()
    y = list_rect.y - explorer.scroll_y
    for row_type, o, comp, obj_idx in explorer._visible_rows():
        if row_type == row_type_target and o is obj:
            return y
        y += explorer.ROW_H
    return None


def test_explorer_shows_legacy_script_row(world):
    part = _make_part(world, script="print('hi')")
    _draw(_explorer(), world)

    explorer = _explorer()
    _draw(explorer, world)
    script_rows = [r for r in explorer._rows if r[0] == "script"]
    assert len(script_rows) == 1
    assert script_rows[0][1] is part


def test_explorer_no_script_row_without_script(world):
    _make_part(world)
    explorer = _explorer()
    _draw(explorer, world)
    assert all(r[0] != "script" for r in explorer._rows)


def test_explorer_click_script_row_opens_editor(world):
    part = _make_part(world, script="print('hi')")
    explorer = _explorer()
    _show_scripts(explorer, world, part)

    y = _row_y(explorer, world, "script", part)
    assert y is not None
    ev = pygame.event.Event(pygame.MOUSEBUTTONDOWN, {
        "pos": (explorer.rect.x + 40, y + explorer.ROW_H // 2), "button": 1})
    result = explorer.handle_event(ev, world)
    assert result == ("open_script", part)
    assert world.selected is part
    assert world._selected_comp is None


def test_explorer_delete_button_clears_script(world):
    part = _make_part(world, script="print('hi')")
    explorer = _explorer()
    _show_scripts(explorer, world, part)
    assert part.script.strip()

    y = _row_y(explorer, world, "script", part)
    assert y is not None
    ev = pygame.event.Event(pygame.MOUSEBUTTONDOWN, {
        "pos": (explorer.rect.right - 11, y + explorer.ROW_H // 2), "button": 1})
    explorer.handle_event(ev, world)
    assert part.script == ""


def test_properties_shows_edit_script_button_for_world_obj(world):
    from ui import PropertiesPanel
    part = _make_part(world, script="print('hi')")
    panel = PropertiesPanel(pygame.Rect(744, 60, 260, 700))
    panel.draw(pygame.Surface((1020, 760)), part, is_playing=False)
    assert panel._script_btn_rect is not None

    part.script = ""
    panel.draw(pygame.Surface((1020, 760)), part, is_playing=False)
    assert panel._script_btn_rect is None


def _add_script_comp(part, code="print('hi')"):
    from components import ScriptComponent
    comp = ScriptComponent(name="Script", script=code)
    part.components.add(comp)
    return comp


def test_explorer_merges_script_rows_into_node(world):
    part = _make_part(world, script="legacy()")
    comp = _add_script_comp(part)
    explorer = _explorer()
    _draw(explorer, world)

    types = [r[0] for r in explorer._rows if r[1] is part]
    assert types == ["obj", "script_node", "script", "comp"]


def test_explorer_non_script_comps_stay_outside_node(world):
    part = _make_part(world, script="legacy()")
    comp = _add_script_comp(part)
    from components import ColliderComponent
    col = ColliderComponent()
    part.components.add(col)
    explorer = _explorer()
    _draw(explorer, world)

    comp_rows = [r for r in explorer._rows if r[0] == "comp" and r[1] is part]
    assert [r[2] for r in comp_rows] == [comp, col]


def test_explorer_script_node_collapse_hides_children(world):
    part = _make_part(world, script="legacy()")
    _add_script_comp(part)
    explorer = _explorer()
    _expand_object(explorer, world, part)
    _draw(explorer, world)

    # Script node starts tucked away even though the object is open.
    assert part.name not in explorer._expanded_script_nodes
    _expand_script_node(explorer, world, part)
    assert part.name in explorer._expanded_script_nodes

    # Toggling the script node closed hides its children but keeps the
    # object row and the node's own header.
    _click_script_node_arrow(explorer, world, part)
    assert part.name not in explorer._expanded_script_nodes
    kept = [r[0] for r in explorer._visible_rows() if r[1] is part]
    assert kept == ["obj", "script_node"]


def _add_plain_comp(obj):
    """Give obj a non-script component so the object row has children."""
    from components import ColliderComponent
    obj.components.add(ColliderComponent())


def _click_object_arrow(explorer, world, part):
    """Raw click on the object's expand arrow - always a toggle."""
    _draw(explorer, world)
    y = _row_y(explorer, world, "obj", part)
    assert y is not None
    ev = pygame.event.Event(pygame.MOUSEBUTTONDOWN, {
        "pos": (explorer.rect.x + 6, y + explorer.ROW_H // 2), "button": 1})
    explorer.handle_event(ev, world)


def _expand_object(explorer, world, part):
    """Ensure an object is expanded. Idempotent - a plain toggle would
    close it again on a second call."""
    if part.name in explorer._expanded_objs:
        _draw(explorer, world)
        return
    _click_object_arrow(explorer, world, part)
    assert part.name in explorer._expanded_objs


def _click_script_node_arrow(explorer, world, part):
    """Raw click on the merged Script node's arrow - always a toggle."""
    _draw(explorer, world)
    y = _row_y(explorer, world, "script_node", part)
    assert y is not None
    ev = pygame.event.Event(pygame.MOUSEBUTTONDOWN, {
        "pos": (explorer.rect.x + 20, y + explorer.ROW_H // 2), "button": 1})
    explorer.handle_event(ev, world)


def _expand_script_node(explorer, world, part):
    """Ensure the object and its merged Script node are both open."""
    _expand_object(explorer, world, part)
    _draw(explorer, world)
    if part.name in explorer._expanded_script_nodes:
        return
    _click_script_node_arrow(explorer, world, part)


def _show_scripts(explorer, world, part):
    """Make a part's legacy-script row reachable, as a user would."""
    _expand_script_node(explorer, world, part)
    _draw(explorer, world)


def test_rows_start_collapsed_by_default(world):
    """Nothing is expanded until you ask - the tree opens all-closed."""
    a = _make_part(world, name="A", script="x()")
    b = _make_part(world, name="B", script="y()")
    _add_plain_comp(a)
    _add_plain_comp(b)
    explorer = _explorer()
    _draw(explorer, world)

    assert explorer._expanded_objs == set()
    assert explorer._expanded_script_nodes == set()
    # Only the top-level object rows survive; every script node and
    # component row is tucked away.
    shown = [r[0] for r in explorer._visible_rows()]
    assert shown == ["obj", "obj", "obj"]


def test_selecting_another_object_collapses_the_open_row(world):
    """Expansion is a peek: moving to a different object closes it."""
    a = _make_part(world, name="A", script="x()")
    b = _make_part(world, name="B", script="y()")
    _add_plain_comp(a)
    _add_plain_comp(b)
    explorer = _explorer()

    _expand_object(explorer, world, a)
    assert a.name in explorer._expanded_objs
    assert [r[0] for r in explorer._visible_rows() if r[1] is a] != ["obj"]

    # Select the other object, then redraw like a real frame would.
    world.select(b)
    _draw(explorer, world)
    assert explorer._expanded_objs == set()
    assert [r[0] for r in explorer._visible_rows() if r[1] is a] == ["obj"]


def test_deselecting_collapses_the_open_row(world):
    """Clicking empty space / Esc must close it too."""
    a = _make_part(world, name="A", script="x()")
    _add_plain_comp(a)
    explorer = _explorer()
    _expand_object(explorer, world, a)
    assert a.name in explorer._expanded_objs

    world.deselect()
    _draw(explorer, world)
    assert explorer._expanded_objs == set()


def test_play_and_stop_leaves_the_tree_collapsed(world):
    """Stop deselects (World._restore), so the tree collapses by itself."""
    a = _make_part(world, name="Chest", script="x()")
    _add_plain_comp(a)
    explorer = _explorer()
    _expand_object(explorer, world, a)
    assert a.name in explorer._expanded_objs

    # Exactly what Engine._stop_play() does.
    world.restore_play_snapshot(world._snapshot())
    _draw(explorer, world)

    assert world.selected is None          # deselected by the restore
    assert explorer._expanded_objs == set()
    shown = [r[0] for r in explorer._visible_rows()]
    assert "comp" not in shown


def test_clicking_the_arrow_again_collapses(world):
    """The arrow is a plain toggle, not a one-way open."""
    a = _make_part(world, name="A", script="x()")
    _add_plain_comp(a)
    explorer = _explorer()

    _expand_object(explorer, world, a)
    assert a.name in explorer._expanded_objs
    _click_object_arrow(explorer, world, a)
    assert a.name not in explorer._expanded_objs
    assert [r[0] for r in explorer._visible_rows() if r[1] is a] == ["obj"]


def test_expanding_one_row_closes_a_differently_expanded_row(world):
    """Two rows can't be left open at once."""
    a = _make_part(world, name="A", script="x()")
    b = _make_part(world, name="B", script="y()")
    _add_plain_comp(a)
    _add_plain_comp(b)
    explorer = _explorer()

    _expand_object(explorer, world, a)
    _expand_object(explorer, world, b)
    assert explorer._expanded_objs == {b.name}


def test_script_node_expansion_also_collapses_on_selection_change(world):
    a = _make_part(world, name="A", script="x()")
    _add_script_comp(a)
    b = _make_part(world, name="B", script="y()")
    explorer = _explorer()
    _draw(explorer, world)

    _expand_script_node(explorer, world, a)
    assert a.name in explorer._expanded_script_nodes

    world.select(b)
    _draw(explorer, world)
    assert explorer._expanded_script_nodes == set()


def test_deleting_an_object_drops_its_expansion(world):
    """Stale names must not accumulate and pop onto a later object."""
    part = _make_part(world, name="Ghost", script="x()")
    explorer = _explorer()
    _draw(explorer, world)
    explorer._expanded_objs.add("Ghost")
    explorer._expanded_script_nodes.add("Ghost")

    world.objects.remove(part)
    _draw(explorer, world)          # redraw prunes
    assert "Ghost" not in explorer._expanded_objs
    assert "Ghost" not in explorer._expanded_script_nodes


def test_explorer_script_node_click_selects_object(world):
    part = _make_part(world, script="legacy()")
    explorer = _explorer()
    _expand_object(explorer, world, part)
    _draw(explorer, world)
    y = _row_y(explorer, world, "script_node", part)
    assert y is not None
    ev = pygame.event.Event(pygame.MOUSEBUTTONDOWN, {
        "pos": (explorer.rect.x + 60, y + explorer.ROW_H // 2), "button": 1})
    result = explorer.handle_event(ev, world)
    assert result is part
    assert world.selected is part


class _FakeRunner:
    def __init__(self, status):
        self._status = status
    def get_status(self, obj, component=None):
        return self._status


def test_script_dot_reports_runtime_status(world):
    part = _make_part(world, script="ok")
    explorer = _explorer()

    world.scripts = _FakeRunner("valid")
    assert explorer._script_dot_col(world, part, None) == (80, 220, 80)

    world.scripts = _FakeRunner("invalid")
    assert explorer._script_dot_col(world, part, None) == (240, 90, 90)

    world.scripts = None
    assert explorer._script_dot_col(world, part, None) == (110, 110, 120)


# ── AI Script Assistant ────────────────────────────────────────────────────────

def _ai_panel():
    from ui import ScriptEditorPanel
    panel = ScriptEditorPanel()
    panel.visible = True
    panel.lines = [""]
    panel.cursor_line = 0
    panel.cursor_col = 0
    return panel


def _key(key, unicode=""):
    return pygame.event.Event(pygame.KEYDOWN, key=key, unicode=unicode)


def test_ai_assist_ctrl_k_toggles_modal():
    panel = _ai_panel()
    pygame.key.set_mods(pygame.KMOD_CTRL)
    try:
        panel.handle_event(_key(pygame.K_k))
    finally:
        pygame.key.set_mods(0)
    assert panel._ai_prompt_open is True

    panel.handle_event(_key(pygame.K_ESCAPE))
    assert panel._ai_prompt_open is False


def test_ai_assist_typing_and_generation_no_recursion(monkeypatch):
    import gemini_ai
    monkeypatch.setattr(gemini_ai, "available", lambda: True)
    panel = _ai_panel()
    panel._ai_prompt_open = True
    panel._ai_input = ""

    # Fake the worker so the test never touches the network
    def fake_fetch(prompt, context):
        panel._ai_result = ("code",
                            "# AI Generated: Patrol back and forth\n"
                            "def on_update(dt):\n    pass")
        panel._ai_loading = False
    monkeypatch.setattr(panel, "_ai_fetch", fake_fetch)

    # Type a patrol prompt (no RecursionError should occur)
    for ch in "patrol back and forth":
        panel.handle_event(_key(pygame.K_a, unicode=ch))
    assert panel._ai_input == "patrol back and forth"

    # Enter starts async generation — modal stays open. The fake worker may
    # finish instantly, so only assert the modal is still open until poll.
    panel.handle_event(_key(pygame.K_RETURN))
    assert panel._ai_prompt_open is True

    # Let the (instant) fake worker finish, then poll the result
    import time
    deadline = time.monotonic() + 1.0
    while not panel._ai_result and time.monotonic() < deadline:
        time.sleep(0.005)
    panel._poll_ai_result()
    assert panel._ai_prompt_open is False
    joined = "\n".join(panel.lines)
    assert "on_update(dt):" in joined


def test_ai_assist_offline_templates_when_no_key(monkeypatch):
    import gemini_ai
    monkeypatch.setattr(gemini_ai, "available", lambda: False)
    panel = _ai_panel()
    panel._ai_prompt_open = True
    panel._ai_input = "platformer jump"

    panel.handle_event(_key(pygame.K_RETURN))
    assert panel._ai_prompt_open is False
    joined = "\n".join(panel.lines)
    assert "JUMP_FORCE = -450" in joined

    # Render the modal overlay headlessly (both idle and loading states)
    panel._ai_prompt_open = True
    panel._ai_input = "fly"
    surf = pygame.Surface((800, 600))
    panel.draw(surf)

    panel._ai_loading = True
    panel.draw(surf)
    assert panel._ai_prompt_open is True


def test_ai_assist_error_keeps_modal_open(monkeypatch):
    import gemini_ai
    monkeypatch.setattr(gemini_ai, "available", lambda: True)
    panel = _ai_panel()
    panel._ai_prompt_open = True
    panel._ai_input = "do something complex"

    def err_fetch(prompt, context):
        panel._ai_result = ("error", "Gemini HTTP 400: bad request")
        panel._ai_loading = False
    monkeypatch.setattr(panel, "_ai_fetch", err_fetch)

    panel.handle_event(_key(pygame.K_RETURN))
    assert panel._ai_prompt_open is True

    import time
    deadline = time.monotonic() + 1.0
    while not panel._ai_result and time.monotonic() < deadline:
        time.sleep(0.005)
    panel._poll_ai_result()
    assert panel._ai_prompt_open is True     # stays open so the user can retry
    assert panel._ai_status.startswith("⚠")


def test_gemini_extract_code_strips_fences():
    from gemini_ai import extract_code
    raw = ("Sure! Here is some code:\n```python\ndef on_update(dt):\n    pass\n```\n"
           "Let me know if you need changes.")
    assert extract_code(raw) == "def on_update(dt):\n    pass"


def test_gemini_generate_script_requires_key(monkeypatch):
    import gemini_ai
    monkeypatch.setattr(gemini_ai, "GEMINI_API_KEY", "   ")
    import pytest
    with pytest.raises(RuntimeError):
        gemini_ai.generate_script("patrol")


# ─── Property-edit undo/redo ──────────────────────────────────────────────────

def _properties():
    from ui import PropertiesPanel
    return PropertiesPanel(pygame.Rect(744, 60, 260, 700))


def _part_in(world, name="Box"):
    from objects import Part
    p = Part(x=10, y=20, width=50, height=50)
    p.name = name
    world.objects.append(p)
    return p


def test_property_edit_groups_one_undo_step(world):
    p = _part_in(world)
    panel = _properties()
    panel._apply_prop(p, "x", "100", world=world)
    panel._apply_prop(p, "x", "200", world=world)   # same burst → still grouped
    assert len(world._undo_stack) == 1
    assert world.undo() is True
    restored = next(o for o in world.objects if o.name == p.name)
    assert restored.x == 10
    assert world.undo() is False                     # nothing else to undo
    assert world.redo() is True
    restored = next(o for o in world.objects if o.name == p.name)
    assert restored.x == 200


def test_property_edit_new_input_event_new_step(world):
    p = _part_in(world)
    panel = _properties()
    panel._apply_prop(p, "x", "999", world=world)
    panel._note_undo_input(
        pygame.event.Event(pygame.MOUSEBUTTONDOWN, {"pos": (0, 0), "button": 1}))
    panel._apply_prop(p, "rotation", "45", world=world)
    assert len(world._undo_stack) == 2
    assert world.undo() is True
    restored = next(o for o in world.objects if o.name == p.name)
    assert restored.x == 999 and restored.rotation == 0
    assert world.undo() is True
    restored = next(o for o in world.objects if o.name == p.name)
    assert restored.x == 10 and restored.rotation == 0


def test_color_picker_drag_groups_into_one_step(world):
    p = _part_in(world, "Tint")
    p.color = (10, 20, 30)
    panel = _properties()
    panel._last_world = world
    panel._apply_color_undo(p, "color", (40, 50, 60))
    panel._apply_color_undo(p, "color", (70, 80, 90))
    panel._apply_color_undo(p, "color", (100, 110, 120))
    assert len(world._undo_stack) == 1
    assert p.color == (100, 110, 120)
    assert world.undo() is True
    restored = next(o for o in world.objects if o.name == p.name)
    assert restored.color == (10, 20, 30)


def test_following_ui_does_not_rewrite_its_own_position(world):
    """A widget attached to a world object used to have its x/y (and anchors)
    overwritten with camera-space coordinates on every draw. That was fine on
    screen but it corrupted the project file: saving after a Play session baked
    the camera's view of the world into every name tag and health bar, and the
    next load put them in the wrong place. Following must be a draw-time
    calculation, not a write to serializable state."""
    from objects import Part
    from ui_objects import UILabel
    from renderer import Renderer

    target = Part(x=1400, y=900, width=40, height=40)
    target.name = "Wanderer"
    world.objects.append(target)

    tag = UILabel(name="Tag", x=100, y=100, width=80, height=20)
    tag.text = "Wanderer"
    world.objects.append(tag)
    assert world.attach_ui("Tag", "Wanderer", anchor="above") is True

    authored = (tag.x, tag.y, tag.anchor_x, tag.anchor_y)
    renderer = Renderer()
    canvas = pygame.Rect(0, 0, 1020, 628)

    tag.update_follow(world, renderer, canvas)
    drawn = tag.get_screen_rect(canvas)
    # It moved onto the target on screen...
    assert drawn.x != authored[0] or drawn.y != authored[1]
    # ...but its own position and anchoring are untouched.
    assert (tag.x, tag.y, tag.anchor_x, tag.anchor_y) == authored

    # Draw it a few more times the way the editor and the player do, then
    # confirm a save still contains the authored numbers.
    surf = pygame.Surface((1020, 628))
    for _ in range(5):
        tag.update_follow(world, renderer, canvas)
        tag.draw(surf, tag.get_screen_rect(canvas))
    assert (tag.x, tag.y, tag.anchor_x, tag.anchor_y) == authored
    assert tag.to_dict()["x"] == authored[0]
    assert tag.to_dict()["y"] == authored[1]

    # Moving the target moves the drawn position again.
    target.x = 200.0
    tag.update_follow(world, renderer, canvas)
    assert tag.get_screen_rect(canvas).x != drawn.x
    assert tag.x == authored[0]


def test_ui_font_never_resolves_to_a_light_face():
    """Windows font matching hands back the LIGHT face for these family names -
    match_font("Segoe UI") is seguili.ttf - and a light face at 14-18px is
    roughly 9% ink coverage, which reads as washed-out grey. Widgets should get
    the family's regular file instead, and should be measurably darker than the
    light face as a result."""
    import os
    from ui_objects import load_ui_font, _regular_face_for

    for family in ("Segoe UI", "Calibri"):
        matched = pygame.font.match_font(family)
        if not matched:
            continue
        regular = _regular_face_for(matched, family)
        if not regular:
            continue  # nothing to switch to on this machine
        assert os.path.basename(regular) != os.path.basename(matched)

    def ink(font, text):
        surf = font.render(text, True, (235, 238, 245))
        w, h = surf.get_width(), surf.get_height()
        total = sum(surf.get_at((x, y))[3] for x in range(w) for y in range(h))
        return total / (255.0 * w * h)

    family = "Segoe UI" if pygame.font.match_font("Segoe UI") else "Calibri"
    if not pygame.font.match_font(family):
        return
    text = "Chest  [E]"
    size = 18
    regular = ink(load_ui_font(family, size), text)
    light = ink(pygame.font.SysFont(family, size), text)
    assert regular > light, (
        "load_ui_font(%r) should be darker than SysFont: %.3f vs %.3f"
        % (family, regular, light))

    # Bold has to be a genuinely different face, and the cache key has to
    # account for it or every bold widget would come back regular.
    assert load_ui_font(family, size, bold=True).bold is True
    assert load_ui_font(family, size, bold=True) is not load_ui_font(family, size)


def test_text_shadow_adds_an_offset_copy():
    from ui_objects import UILabel

    plain = UILabel(name="Plain", width=100, height=20)
    plain.text = "Open"
    shadowed = UILabel(name="Shadowed", width=100, height=20)
    shadowed.text = "Open"
    shadowed.text_shadow = True

    a = plain.render_text(plain.text)
    b = shadowed.render_text(shadowed.text)
    assert (b.get_width(), b.get_height()) == (a.get_width() + 2, a.get_height() + 2)
    # The top-left pixel of the shadowed render is the glyph's own top-left,
    # i.e. transparent, because the copy behind it is offset by one pixel.
    assert a.get_at((0, 0))[3] == 0
    assert b.get_at((0, 0))[3] == 0
    assert sum(b.get_at((x, y))[3] for x in range(b.get_width())
               for y in range(b.get_height())) > \
           sum(a.get_at((x, y))[3] for x in range(a.get_width())
               for y in range(a.get_height()))


def test_bold_and_shadow_survive_a_save_and_load():
    from ui_objects import UILabel

    lb = UILabel(name="Tag", width=100, height=20)
    lb.text = "Wanderer"
    lb.bold = True
    lb.text_shadow = True
    lb.shadow_color = (10, 12, 20)

    back = UILabel.from_dict(lb.to_dict())
    assert back.bold is True
    assert back.text_shadow is True
    assert back.shadow_color == (10, 12, 20)
    # Old files that predate these fields must still load, unbolded.
    plain = UILabel.from_dict({"name": "Old", "text": "hi"})
    assert plain.bold is False
    assert plain.text_shadow is False


def test_component_enabled_toggle_is_undoable(world):
    from components import ColliderComponent
    p = _part_in(world)
    comp = ColliderComponent(name="Col")
    p.components.add(comp)
    panel = _properties()
    surf = pygame.Surface((1020, 900))
    panel.draw_component(surf, p, comp)
    toggle = panel._comp_toggle_r
    panel.handle_component_event(
        pygame.event.Event(pygame.MOUSEBUTTONDOWN,
                           {"pos": (toggle.centerx, toggle.centery), "button": 1}),
        p, comp, world=world)
    assert comp.enabled is False
    assert len(world._undo_stack) == 1
    assert world.undo() is True
    restored = next(o for o in world.objects if o.name == p.name)
    assert restored.components.get("Col").enabled is True