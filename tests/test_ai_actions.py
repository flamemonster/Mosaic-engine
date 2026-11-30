"""Tests for AI scene actions: parsing (gemini_ai.extract_actions) and
application (ai_actions.apply_actions).

The whole point is that the AI can *do* things to the scene (create objects,
set properties) on demand — but only after an explicit Apply click, and only
through a narrow, literal-only action grammar — never by executing arbitrary
code from the model.
"""

import os

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pytest

import ai_actions
import gemini_ai


# ── Parsing ───────────────────────────────────────────────────────────────────

def test_extract_actions_parses_typed_values():
    raw = ("I'll add an enemy for you:\n"
           "ACTIONS:\n"
           'create(type="Part", name="Goblin", x=400, y=200, width=40, height=60,\n'
           "       color=(30,180,90), shape=\"circle\")\n"
           'set(name="Player", prop="x", value=150)\n'
           'set(name="Player", prop="speed", value=250.5)\n'
           'add_script(name="Goblin", script="def f():\\n    pass")\n'
           "There you go!")
    actions = gemini_ai.extract_actions(raw)
    assert actions[0]["op"] == "create"
    assert actions[0]["type"] == "Part"
    assert actions[0]["x"] == 400
    assert actions[0]["color"] == (30, 180, 90)
    assert actions[1]["value"] == 150
    assert actions[2]["value"] == 250.5
    assert actions[3]["op"] == "add_script"
    assert "\\n" in actions[3]["script"] or "\n" in actions[3]["script"]


def test_extract_actions_recovers_calls_from_a_fenced_example():
    """A header inside a fence isn't a valid block on its own, but the fallback
    still finds the well-formed call so the Apply button isn't hidden."""
    raw = ("No scene changes, here's a script:\n"
           "```python\n"
           "ACTIONS:\n"
           'create(type="Part", name="Hack")\n'
           "```\n"
           "Hope that helps.")
    actions = gemini_ai.extract_actions(raw)
    assert [a["name"] for a in actions] == ["Hack"]


def test_extract_actions_markdown_headers_and_nested_blocks():
    """Regression: a Mistral/codestral answer that used ``### ACTIONS:``
    markdown headers and put the calls inside ```python fences (with a script
    mixed in) must still surface actions for the Apply button."""
    raw = (
        "### ACTIONS:\n"
        "```python\n"
        "# Add collision detection to the Bird\n"
        "TARGET: Bird\n"
        "def on_collision_enter(other, side):\n"
        '    if "Pipe" in other.name:\n'
        '        print("Game Over!")\n'
        "        destroy(self)\n"
        "```\n\n"
        "### ACTIONS:\n"
        "```python\n"
        "# Add a Score counter\n"
        "ACTIONS:\n"
        'create(type="UILabel", name="Score", x=10, y=10, text="Score: 0", '
        "color=(255,255,255))\n"
        "```\n")
    actions = gemini_ai.extract_actions(raw)
    assert [a["name"] for a in actions] == ["Score"]
    assert actions[0]["type"] == "UILabel"
    assert actions[0]["color"] == (255, 255, 255)
    # the collision script must not leak action calls
    code = gemini_ai.extract_code(raw)
    assert "create(" not in code
    assert "TARGET:" not in code


def test_extract_actions_empty_without_block():
    assert gemini_ai.extract_actions("Just fix the error.") == []
    assert gemini_ai.extract_actions("") == []


def test_extract_actions_commented_header_is_recognised():
    """A model may comment the header (``# ACTIONS:``); still parse the block."""
    raw = ("Sure:\n"
           "# ACTIONS:\n"
           'create(type="Part", name="Wall", x=0, y=0)\n')
    actions = gemini_ai.extract_actions(raw)
    assert len(actions) == 1
    assert actions[0]["name"] == "Wall"


def test_extract_actions_fallback_when_header_missing():
    """Providers like Mistral/codestral sometimes drop the ACTIONS: header and
    put the calls straight in a ```python block. The fallback must still find
    them so the Apply button appears."""
    raw = ("Here's the complete implementation:\n"
           "```python\n"
           "# Scene Setup Actions\n"
           'create(type="Part", name="Ground", x=0, y=580, width=800,\n'
           "       height=20, color=(100,50,0), collidable=True)\n"
           'create(type="UILabel", name="ScoreDisplay", x=400, y=50, text="Score: 0")\n'
           "# Bird Script\n"
           "TARGET: Bird\n"
           "def on_start():\n"
           "    self.velocity_y = 0\n"
           "```")
    actions = gemini_ai.extract_actions(raw)
    assert [a["op"] for a in actions] == ["create", "create"]
    assert actions[0]["name"] == "Ground"
    assert actions[0]["color"] == (100, 50, 0)
    assert actions[1]["type"] == "UILabel"


def test_extract_actions_fallback_ignores_plain_script():
    raw = ("```python\n"
           "def on_update(dt):\n"
           "    self.x += 30 * dt\n"
           "    other = set([1, 2, 3])\n"
           "```")
    assert gemini_ai.extract_actions(raw) == []


def test_extract_code_drops_action_calls_from_mixed_block():
    """Actions mixed into a code block must not be inserted as script code."""
    raw = ("```python\n"
           "# Scene Setup Actions\n"
           'create(type="Part", name="Ground", x=0, y=580, width=800, height=20)\n'
           'set(name="Ground", prop="x", value=10)\n'
           "# Bird Script\n"
           "TARGET: Bird\n"
           "def on_start():\n"
           "    self.velocity_y = 0\n"
           "```")
    code = gemini_ai.extract_code(raw)
    assert "create(" not in code
    assert "set(" not in code
    assert "TARGET:" not in code
    assert "def on_start():" in code


def test_extract_actions_uses_first_block_and_stops_at_fence():
    raw = ("ACTIONS:\n"
           'create(type="Sprite", name="Coin", x=20, y=30)\n'
           "```python\n"
           'set(name="Coin", prop="hidden", value=True)\n'
           "```")
    actions = gemini_ai.extract_actions(raw)
    assert len(actions) == 1
    assert actions[0]["op"] == "create"


def test_extract_actions_rejects_positional_and_expressions():
    raw = ("ACTIONS:\n"
           'set("Player", prop="x", value=1)\n'
           'set(name="Player", prop=2+2, value=1)\n'
           'set(name="Player", prop="x", value=__import__("os"))\n')
    assert gemini_ai.extract_actions(raw) == []


# ── Application ───────────────────────────────────────────────────────────────

def test_apply_create_part_adds_and_selects(world):
    results = ai_actions.apply_actions(world, [
        {"op": "create", "type": "Part", "name": "Goblin", "x": 400, "y": 200,
         "width": 40, "height": 60, "color": (30, 180, 90), "shape": "circle"},
    ])
    assert results[0][0] is True
    goblin = next(o for o in world.objects if o.name == "Goblin")
    assert goblin.object_type == "Part"
    assert goblin.width == 40 and goblin.height == 60
    assert goblin.color == (30, 180, 90)
    assert goblin.shape == "circle"
    assert world.selected is goblin


def test_apply_create_avoids_name_collision(world):
    from objects import Part
    existing = Part(name="Enemy", x=0, y=0)
    world.objects.append(existing)
    ai_actions.apply_actions(world, [
        {"op": "create", "type": "Part", "name": "Enemy", "x": 1, "y": 1},
    ])
    names = [o.name for o in world.objects]
    assert "Enemy" in names
    assert "Enemy_1" in names


def test_apply_set_known_attribute_and_custom_prop(world):
    from objects import Part
    p = Part(name="Player", x=0, y=0, width=50, height=50)
    world.objects.append(p)
    results = ai_actions.apply_actions(world, [
        {"op": "set", "name": "Player", "prop": "x", "value": 150},
        {"op": "set", "name": "Player", "prop": "speed", "value": 250},
        {"op": "set", "name": "Player", "prop": "color", "value": (255, 220, 60)},
    ])
    assert all(ok for ok, _ in results)
    assert p.x == 150.0
    assert p.props["speed"] == 250
    assert p.color == (255, 220, 60)


def test_apply_set_missing_object_logs_error(world):
    results = ai_actions.apply_actions(world, [
        {"op": "set", "name": "Nope", "prop": "x", "value": 1},
    ])
    assert results[0][0] is False
    assert "no object named" in results[0][1]


def test_apply_add_script_component(world):
    from objects import Part
    p = Part(name="Goblin", x=0, y=0)
    world.objects.append(p)
    results = ai_actions.apply_actions(world, [
        {"op": "add_script", "name": "Goblin",
         "script": "def on_update(dt):\n    self.x += 30*dt"},
    ])
    assert results[0][0] is True
    comps = [c for c in p.components if c.comp_type == "Script"]
    assert len(comps) == 1
    assert "self.x += 30*dt" in comps[0].script


def test_apply_batch_tracks_created_name_for_later_actions(world):
    results = ai_actions.apply_actions(world, [
        {"op": "create", "type": "Part", "name": "Enemy", "x": 100, "y": 100},
        {"op": "set", "name": "Enemy", "prop": "color", "value": (255, 0, 0)},
        {"op": "set", "name": "Enemy", "prop": "x", "value": 555},
        {"op": "add_script", "name": "Enemy", "script": "def on_update(dt):\n    pass"},
    ])
    assert all(ok for ok, _ in results)
    enemy = next(o for o in world.objects if o.name == "Enemy")
    assert enemy.color == (255, 0, 0)
    assert enemy.x == 555.0
    assert len([c for c in enemy.components if c.comp_type == "Script"]) == 1


def test_apply_unknown_op_reports_error(world):
    results = ai_actions.apply_actions(world, [{"op": "teleport", "name": "X"}])
    assert results[0][0] is False
    assert "unknown action" in results[0][1]


def test_apply_unknown_type_reports_error(world):
    results = ai_actions.apply_actions(world,
                                       [{"op": "create", "type": "Zombie", "name": "Z"}])
    assert results[0][0] is False
    assert "unknown type" in results[0][1]


def test_apply_one_bad_op_does_not_kill_the_rest(world):
    results = ai_actions.apply_actions(world, [
        {"op": "create", "type": "Part", "name": "A", "x": 0, "y": 0},
        {"op": "set", "name": "Missing", "prop": "x", "value": 5},
        {"op": "create", "type": "Sprite", "name": "B", "x": 0, "y": 0},
    ])
    assert [r[0] for r in results] == [True, False, True]
    assert any(o.name == "A" for o in world.objects)
    assert any(o.name == "B" for o in world.objects)


def test_apply_uses_log_callback(world):
    calls = []
    ai_actions.apply_actions(
        world, [{"op": "create", "type": "Part", "name": "P", "x": 0, "y": 0}],
        log=lambda msg, level: calls.append((msg, level)))
    assert calls and calls[0][1] == "info"
    assert "created Part 'P'" in calls[0][0]