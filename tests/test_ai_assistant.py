"""Tests for the docked AI Assistant and its context assembly.

Covers three layers:
  * ai_context — pure context building (scene, selection, @mentions, console)
  * AIPanel    — the docked panel widget (typing, offline mode, poll, insert)
  * Engine     — the [Properties | AI] right-dock tab geometry + switching
"""

import os

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import io
import json

import pygame
import pytest

import ai_context


# ── Fixtures / helpers ────────────────────────────────────────────────────────

def _add_object(world, name="Box", script=None):
    from objects import Part
    obj = Part(x=10, y=20, width=50, height=50)
    obj.name = name
    if script is not None:
        comp = obj.components.add_new("Script")
        comp.script = script
    world.objects.append(obj)
    return obj


def _add_world_script(world, name="Director", script="def on_start():\n    pass"):
    ws = world.add_world_script(name)
    ws.script = script
    return ws


# ── ai_context: @mentions ─────────────────────────────────────────────────────

def test_find_mentions_matches_object_by_underscores(world):
    _add_object(world, "Lava Pit")
    found = ai_context.find_mentions("why does @Lava_Pit hurt?", world)
    assert [e.name for _, e in found] == ["Lava Pit"]


def test_find_mentions_matches_spaced_name(world):
    _add_object(world, "Lava Pit")
    found = ai_context.find_mentions("check @Lava Pit please", world)
    assert [e.name for _, e in found] == ["Lava Pit"]


def test_find_mentions_is_case_insensitive(world):
    _add_object(world, "Player")
    found = ai_context.find_mentions("what about @player", world)
    assert [e.name for _, e in found] == ["Player"]


def test_find_mentions_finds_world_scripts(world):
    _add_world_script(world, "Director")
    found = ai_context.find_mentions("explain @Director", world)
    assert len(found) == 1
    kind, ent = found[0]
    assert kind == "world_script"
    assert ent.name == "Director"


def test_find_mentions_no_mentions_is_empty(world):
    _add_object(world, "Player")
    assert ai_context.find_mentions("no references here", world) == []


# ── ai_context: build_context ─────────────────────────────────────────────────

def test_build_context_includes_scene_and_selection(world):
    obj = _add_object(world, "Hero")
    ctx = ai_context.build_context("hello", world=world, selected=obj)
    assert "=== SCENE ===" in ctx
    assert "=== SELECTED OBJECT ===" in ctx
    assert "'Hero'" in ctx


def test_build_context_includes_mentioned_script_source(world):
    _add_object(world, "Turret", script="def on_update(dt):\n    self.rotation += 90 * dt")
    ctx = ai_context.build_context("why is @Turret spinning?", world=world)
    assert "=== MENTIONED (via @) ===" in ctx
    assert "on_update(dt)" in ctx
    assert "self.rotation += 90 * dt" in ctx


def test_build_context_includes_console_tail(world):
    from ui import ConsolePanel
    console = ConsolePanel(pygame.Rect(0, 0, 500, 150))
    console.log("everything is fine", "info")
    console.log("boom: NameError on line 7", "error")
    ctx = ai_context.build_context("what went wrong?", world=world, console=console)
    assert "=== OUTPUT CONSOLE" in ctx
    assert "[error]" in ctx
    assert "boom: NameError on line 7" in ctx


def test_console_collapses_consecutive_duplicate_errors():
    from ui import ConsolePanel
    console = ConsolePanel(pygame.Rect(0, 0, 500, 150))
    for _ in range(5):
        console.log("[spawn] No object named 'X'", "error",
                    jump_target=("Spawner", None, 2))
    assert len(console.messages) == 1        # collapsed into one row
    assert "(x5)" in console.messages[0][0]
    assert console.messages[0][2] == ("Spawner", None, 2)


def test_build_context_truncates_long_script(world):
    long_script = "\n".join(f"x{i} = {i}" for i in range(50))
    _add_object(world, "Big", script=long_script)
    ctx = ai_context.build_context("about @Big", world=world, max_script_lines=10)
    assert "more lines)" in ctx
    assert "x49 = 49" not in ctx


def test_describe_world_script_includes_source(world):
    ws = _add_world_script(world, "Boss", script="PHASE = 1")
    desc = ai_context.describe_world_script(ws)
    assert "World script 'Boss'" in desc
    assert "PHASE = 1" in desc


# ── ai_context: failing-script resolution ─────────────────────────────────────

def _console_with_error(txt, jump_target):
    from ui import ConsolePanel
    console = ConsolePanel(pygame.Rect(0, 0, 500, 150))
    console.log(txt, "error", jump_target=jump_target)
    return console


def test_failing_scripts_resolves_object_main_script(world):
    obj = _add_object(world, "Hero")
    obj.script = "def on_update(dt):\n    return 1 / 0"
    console = _console_with_error(
        "[Hero] ZeroDivisionError: division by zero", ("Hero", None, 2))
    fs = ai_context.resolve_failing_scripts(console, world)
    assert len(fs) == 1
    assert fs[0]["name"] == "Hero"
    assert fs[0]["line"] == 2
    assert "return 1 / 0" in fs[0]["source"]


def test_failing_scripts_resolves_component_script(world):
    _add_object(world, "Turret", script="def on_update(dt):\n    self.x += dt")
    console = _console_with_error(
        "[Turret/Script] NameError: name 'self' is not defined", ("Turret", "Script", 1))
    fs = ai_context.resolve_failing_scripts(console, world)
    assert len(fs) == 1
    assert fs[0]["name"] == "Turret/Script"
    assert "self.x += dt" in fs[0]["source"]


def test_failing_scripts_resolves_world_script(world):
    _add_world_script(world, "Director", script="def on_start():\n    raise ValueError('doh')")
    console = _console_with_error(
        "[World:Director] ValueError: doh", ("__world__", "Director", 2))
    fs = ai_context.resolve_failing_scripts(console, world)
    assert len(fs) == 1
    assert fs[0]["name"] == "__world__/Director"
    assert "raise ValueError('doh')" in fs[0]["source"]


def test_failing_scripts_skips_rows_without_jump_target(world):
    from ui import ConsolePanel
    console = ConsolePanel(pygame.Rect(0, 0, 500, 150))
    console.log("no target here", "error")
    console.log("no target here either", "warn")
    assert ai_context.resolve_failing_scripts(console, world) == []


def test_failing_scripts_skips_missing_objects(world):
    console = _console_with_error("[Ghost] Oops", ("Ghost", None, 1))
    assert ai_context.resolve_failing_scripts(console, world) == []


def test_failing_scripts_parses_compile_error_marker(world):
    obj = _add_object(world, "Borked")
    obj.script = "def broken(:\n    pass"
    console = _console_with_error(
        "[Borked] Script compile error: invalid syntax (<Borked>, line 1)", None)
    fs = ai_context.resolve_failing_scripts(console, world)
    assert len(fs) == 1
    assert fs[0]["name"] == "Borked"
    assert fs[0]["line"] == 1
    assert "def broken(:" in fs[0]["source"]


def test_failing_scripts_parses_component_compile_marker(world):
    _add_object(world, "Gun", script="x =")
    console = _console_with_error(
        "[Gun/Script] Script compile error: invalid syntax (<Gun/Script>, line 1)", None)
    fs = ai_context.resolve_failing_scripts(console, world)
    assert len(fs) == 1
    assert fs[0]["name"] == "Gun/Script"
    assert fs[0]["source"].startswith("x =")


def test_build_context_includes_failing_script_with_numbered_source(world):
    obj = _add_object(world, "Broken")
    obj.script = "def on_update(dt):\n    speed\n"
    console = _console_with_error(
        "[Broken] NameError: name 'speed' is not defined", ("Broken", None, 2))
    ctx = ai_context.build_context("why does Broken break?", world=world, console=console)
    assert "=== FAILING SCRIPT(S)" in ctx
    assert "raised an error at line 2" in ctx
    assert "name 'speed' is not defined" in ctx
    assert "   1  def on_update(dt):" in ctx or "1  def on_update(dt):" in ctx


# ── AIPanel ───────────────────────────────────────────────────────────────────

def _ai(rect=(744, 60, 260, 700)):
    from ui import AIPanel
    return AIPanel(pygame.Rect(*rect))


def _key(key, unicode=""):
    return pygame.event.Event(pygame.KEYDOWN, key=key, unicode=unicode)


def _click(pos):
    return pygame.event.Event(pygame.MOUSEBUTTONDOWN, pos=pos, button=1)


def test_ai_panel_offline_without_key(monkeypatch):
    import gemini_ai
    monkeypatch.setattr(gemini_ai, "available", lambda: False)
    panel = _ai()
    panel.input_text = "how do I make a player jump?"
    panel.submit()
    assert "No Gemini API key" in panel.answer
    assert panel.loading is False
    assert panel.status.startswith("Offline")


def test_ai_panel_typing_when_focused():
    panel = _ai()
    panel.focused = True
    for ch in "patrol":
        panel.handle_event(_key(pygame.K_a, unicode=ch))
    assert panel.input_text == "patrol"


def test_ai_panel_ignores_typing_when_unfocused():
    panel = _ai()
    panel.focused = False
    for ch in "patrol":
        panel.handle_event(_key(pygame.K_a, unicode=ch))
    assert panel.input_text == ""


def test_ai_panel_click_input_focuses_then_clicking_away_blurs():
    panel = _ai()
    panel.handle_event(_click(panel._input_rect().center))
    assert panel.focused is True
    # A click inside the panel but outside the input box (the answer area)
    # drops focus so workspace keys aren't swallowed.
    panel.handle_event(_click(panel._answer_rect().center))
    assert panel.focused is False


def test_ai_panel_poll_applies_answer_and_extracts_code():
    panel = _ai()
    panel.loading = True
    panel._result = ("ok", "Here you go:\n```python\ndef on_update(dt):\n    pass\n```")
    panel.poll()
    assert panel.loading is False
    assert "on_update(dt)" in panel.answer
    assert panel.code_from_answer() == "def on_update(dt):\n    pass"


def test_ai_panel_poll_error_sets_status():
    panel = _ai()
    panel.loading = True
    panel._result = ("error", "Gemini HTTP 500")
    panel.poll()
    assert panel.loading is False
    assert panel.status.startswith("⚠")
    assert "Gemini HTTP 500" in panel.status


def test_ai_panel_poll_records_answer_in_chat_memory():
    panel = _ai()
    panel.loading = True
    panel._pending_question = "how do I jump?"
    panel._result = ("ok", "Use on_update(dt).")
    panel.poll()
    assert panel._history == [("how do I jump?", "Use on_update(dt).")]


def test_ai_panel_poll_error_not_added_to_chat_memory():
    panel = _ai()
    panel.loading = True
    panel._pending_question = "boom?"
    panel._result = ("error", "Gemini HTTP 500")
    panel.poll()
    assert panel._history == []


def test_ai_panel_chat_memory_is_capped():
    panel = _ai()
    panel.loading = True
    for i in range(12):
        panel._pending_question = f"q{i}"
        panel._result = ("ok", f"a{i}")
        panel.poll()
    assert len(panel._history) == 10
    assert panel._history[0][0] == "q2"          # oldest evicted
    assert panel._history[-1][0] == "q11"


def test_ai_panel_clear_memory_button_resets_history():
    panel = _ai()
    panel._history = [("a", "b"), ("c", "d")]
    surface = pygame.Surface((260, 700))
    panel.draw(surface)
    panel.handle_event(_click(panel._clear_rect().center))
    assert panel._history == []
    assert panel.status == "Chat memory cleared"


def test_ai_panel_second_ask_sends_history_as_turns(monkeypatch):
    """A follow-up submit must hand gemini_ai.ask role/text dicts built from
    the panel's (question, answer) tuple memory — not raw tuples (which used
    to raise 'tuple' object has no attribute 'get')."""
    import gemini_ai
    monkeypatch.setattr(gemini_ai, "available", lambda: True)
    captured = {}

    def fake_ask(question, context="", history=None, timeout=45):
        captured["history"] = history
        return "answer"

    monkeypatch.setattr(gemini_ai, "ask", fake_ask)
    panel = _ai()
    panel._history = [("how do I jump?", "Use on_update(dt).")]
    panel.input_text = "and now make it higher?"
    panel.submit()
    panel._thread.join(timeout=2)
    assert captured["history"] == [
        {"role": "user", "text": "how do I jump?"},
        {"role": "assistant", "text": "Use on_update(dt)."},
    ]


def test_ai_panel_prose_answer_has_no_code():
    panel = _ai()
    panel._result = ("ok", "Select the object and open the Properties panel.")
    panel.poll()
    assert panel.code_from_answer() == ""


def test_ai_panel_renders_code_blocks_distinctly():
    """Code blocks must come out of _answer_rows as is_code rows with their
    own (monospace) styling, never mixed with prose rows."""
    panel = _ai()
    panel.answer = ("Try this:\n"
                    "```python\n"
                    "def f():\n"
                    "    return 1\n"
                    "```\n"
                    "Done.")
    panel.draw(pygame.Surface((260, 700)))     # also builds the fonts
    rows = panel._answer_rows()
    kinds = [r[5] for r in rows]
    assert True in kinds and False in kinds     # both code and prose present
    code_rows = [r for r in rows if r[5]]
    assert any("return 1" in r[0] for r in code_rows)
    assert all(r[3] is not None for r in code_rows)          # code has a bg
    assert all(r[3] is None for r in rows if not r[5])       # prose has no bg


def test_ai_panel_replace_button_calls_callback():
    panel = _ai()
    captured = {}
    panel.on_insert = lambda code, mode, target: captured.update(
        code=code, mode=mode, target=target)
    panel.answer = "Try this:\n```python\nSPEED = 5\n```"
    surf = pygame.Surface((260, 700))
    panel.draw(surf)                      # builds the Replace/Add button rects
    panel.handle_event(_click(panel._replace_rect().center))
    assert captured["code"] == "SPEED = 5"
    assert captured["mode"] == "replace"
    assert captured["target"] == ""


def test_ai_panel_add_button_calls_callback():
    panel = _ai()
    captured = {}
    panel.on_insert = lambda code, mode, target: captured.update(
        code=code, mode=mode, target=target)
    panel.answer = "TARGET: Player/Script\n```python\nJUMP = 5\n```"
    surf = pygame.Surface((260, 700))
    panel.draw(surf)
    panel.handle_event(_click(panel._add_rect().center))
    assert captured["code"] == "JUMP = 5"
    assert captured["mode"] == "add"
    assert captured["target"] == "Player/Script"


def test_ai_panel_insert_without_code_does_nothing():
    panel = _ai()
    called = []
    panel.on_insert = lambda code, mode, target: called.append(code)
    panel.answer = "Just prose, no code block."
    surf = pygame.Surface((260, 700))
    panel.draw(surf)
    panel.handle_event(_click(panel._replace_rect().center))
    panel.handle_event(_click(panel._add_rect().center))
    assert called == []


def test_ai_panel_detects_actions_in_answer():
    panel = _ai()
    panel.answer = ("I'll add him:\nACTIONS:\n"
                    'create(type="Part", name="Goblin", x=400, y=200)\n')
    actions = panel.actions_from_answer()
    assert len(actions) == 1
    assert actions[0]["op"] == "create"
    assert actions[0]["name"] == "Goblin"


def test_ai_panel_apply_button_without_actions_header():
    """A provider that forgets the ACTIONS: header (calls inside a ```python
    block) must still surface the Apply button."""
    panel = _ai()
    captured = []
    panel.on_actions = lambda actions: captured.extend(actions)
    panel.answer = ("Here you go:\n```python\n"
                    'create(type="Part", name="Ground", x=0, y=580,\n'
                    "       width=800, height=20)\n"
                    "```")
    surf = pygame.Surface((260, 700))
    panel.draw(surf)
    assert panel._apply_r is not None
    panel.handle_event(_click(panel._apply_r.center))
    assert len(captured) == 1
    assert captured[0]["name"] == "Ground"


def test_ai_panel_prose_answer_has_no_actions():
    panel = _ai()
    panel.answer = "Just answer the question."
    assert panel.actions_from_answer() == []


def test_ai_panel_apply_button_calls_callback():
    panel = _ai()
    captured = []
    panel.on_actions = lambda actions: captured.extend(actions)
    panel.answer = ("ACTIONS:\n"
                    'create(type="Sprite", name="Coin", x=10, y=10)\n'
                    'set(name="Coin", prop="width", value=30)\n')
    surf = pygame.Surface((260, 700))
    panel.draw(surf)                      # builds the Apply button rect
    assert panel._apply_r is not None
    panel.handle_event(_click(panel._apply_r.center))
    assert len(captured) == 2
    assert captured[0]["op"] == "create"
    assert panel.status == "Applied 2 scene action(s)"


def test_ai_panel_apply_without_actions_does_nothing():
    panel = _ai()
    called = []
    panel.on_actions = lambda actions: called.append(actions)
    panel.answer = "No actions here."
    surf = pygame.Surface((260, 700))
    panel.draw(surf)
    assert panel._apply_r is None
    panel.handle_event(_click(panel._replace_rect().center))
    assert called == []


# ── gemini_ai: TARGET routing line ────────────────────────────────────────────

def test_gemini_extract_target():
    from gemini_ai import extract_target
    assert extract_target("TARGET: Player/Script\n```python\nx = 1\n```") == "Player/Script"
    assert extract_target("just prose, no target") == ""


def test_gemini_extract_target_tolerates_comment_marker():
    """Some models comment the routing line out (``# TARGET: Bird``)."""
    from gemini_ai import extract_target
    assert extract_target("```python\n# TARGET: Bird\ndef on_start():\n    pass\n```") == "Bird"


def test_gemini_extract_code_strips_target_line():
    from gemini_ai import extract_code
    raw = "Here:\nTARGET: Hero\n```python\nTARGET: Hero\nx = 1\n```"
    assert extract_code(raw) == "x = 1"


# ── gemini_ai backend ─────────────────────────────────────────────────────────

def test_gemini_ask_requires_key(monkeypatch):
    import gemini_ai
    monkeypatch.setattr(gemini_ai, "GEMINI_API_KEY", "   ")
    with pytest.raises(RuntimeError):
        gemini_ai.ask("how do I jump?")


def test_gemini_ask_returns_prose(monkeypatch):
    import gemini_ai
    monkeypatch.setattr(gemini_ai, "GEMINI_API_KEY", "fake-key")
    sent = {}

    def fake_call(prompt, timeout=45):
        sent["prompt"] = prompt
        return "Open the Output console to see the error."

    monkeypatch.setattr(gemini_ai, "_call_gemini", fake_call)
    out = gemini_ai.ask("why crash?", context="=== CONSOLE ===\n[error] boom")
    assert "Output console" in out
    assert "CONTEXT:" in sent["prompt"]
    assert "QUESTION:" in sent["prompt"]
    assert "boom" in sent["prompt"]


def test_gemini_ask_includes_chat_history(monkeypatch):
    import gemini_ai
    monkeypatch.setattr(gemini_ai, "GEMINI_API_KEY", "fake-key")
    sent = {}

    def fake_call(prompt, timeout=45):
        sent["prompt"] = prompt
        return "sure, continuing."

    monkeypatch.setattr(gemini_ai, "_call_gemini", fake_call)
    history = [{"role": "user", "text": "hi"},
               {"role": "assistant", "text": "hello"},
               {"role": "user", "text": "make it faster"}]
    gemini_ai.ask("thanks!", history=history)
    assert "PREVIOUS CONVERSATION" in sent["prompt"]
    assert "USER: hi" in sent["prompt"]
    assert "ASSISTANT: hello" in sent["prompt"]
    assert "QUESTION:" in sent["prompt"]


def test_gemini_ask_without_history_skips_transcript(monkeypatch):
    import gemini_ai
    monkeypatch.setattr(gemini_ai, "GEMINI_API_KEY", "fake-key")
    sent = {}

    def fake_call(prompt, timeout=45):
        sent["prompt"] = prompt
        return "ok"

    monkeypatch.setattr(gemini_ai, "_call_gemini", fake_call)
    gemini_ai.ask("first question")
    assert "PREVIOUS CONVERSATION" not in sent["prompt"]


def test_gemini_ask_accepts_tuple_history(monkeypatch):
    """The panel keeps (question, answer) tuples as chat memory; ask() must
    accept them without 'tuple' object has no attribute 'get'."""
    import gemini_ai
    monkeypatch.setattr(gemini_ai, "GEMINI_API_KEY", "fake-key")
    sent = {}

    def fake_call(prompt, timeout=45):
        sent["prompt"] = prompt
        return "ok"

    monkeypatch.setattr(gemini_ai, "_call_gemini", fake_call)
    gemini_ai.ask("and now?", history=[("how do I jump?", "Use on_update.")])
    assert "USER: how do I jump?" in sent["prompt"]
    assert "ASSISTANT: Use on_update." in sent["prompt"]


# ── gemini_ai: OpenAI-compatible providers (Mistral, ...) ─────────────────────

def test_openai_provider_available_with_key(monkeypatch):
    import gemini_ai
    monkeypatch.setattr(gemini_ai, "AI_PROVIDER", "mistral")
    monkeypatch.setattr(gemini_ai, "AI_API_KEY", "")
    monkeypatch.setattr(gemini_ai, "MISTRAL_API_KEY", "m-key")
    assert gemini_ai.provider_name() == "Mistral"
    assert gemini_ai.available() is True


def test_openai_provider_unavailable_without_key(monkeypatch):
    import gemini_ai
    monkeypatch.setattr(gemini_ai, "AI_PROVIDER", "mistral")
    monkeypatch.setattr(gemini_ai, "AI_API_KEY", "   ")
    monkeypatch.setattr(gemini_ai, "MISTRAL_API_KEY", "")
    assert gemini_ai.available() is False
    with pytest.raises(RuntimeError):
        gemini_ai.ask("hi")


def test_ask_routes_to_openai_provider(monkeypatch):
    """With a non-Gemini provider, ask() must go through the OpenAI-compatible
    call, not the Gemini-native one."""
    import gemini_ai
    monkeypatch.setattr(gemini_ai, "AI_PROVIDER", "mistral")
    monkeypatch.setattr(gemini_ai, "MISTRAL_API_KEY", "m-key")
    sent = {}

    def fake_openai(prompt, timeout=45):
        sent["prompt"] = prompt
        return "Use on_start to initialise."

    def boom(prompt, timeout=45):
        raise AssertionError("Gemini native path used for a Mistral provider")

    monkeypatch.setattr(gemini_ai, "_call_openai_chat", fake_openai)
    monkeypatch.setattr(gemini_ai, "_call_gemini", boom)
    out = gemini_ai.ask("how do I start?", context="=== SCENE ===\nnone")
    assert "on_start" in out
    assert "CONTEXT:" in sent["prompt"]
    assert "QUESTION:" in sent["prompt"]


def test_generate_script_routes_to_openai_provider(monkeypatch):
    import gemini_ai
    monkeypatch.setattr(gemini_ai, "AI_PROVIDER", "mistral")
    monkeypatch.setattr(gemini_ai, "MISTRAL_API_KEY", "m-key")
    monkeypatch.setattr(gemini_ai, "_call_openai_chat",
                        lambda prompt, timeout=45: "```python\nx = 1\n```")
    assert gemini_ai.generate_script("patrol") == "x = 1"


def test_openai_endpoint_presets_and_overrides(monkeypatch):
    import gemini_ai
    monkeypatch.setattr(gemini_ai, "AI_BASE_URL", "")
    monkeypatch.setattr(gemini_ai, "AI_MODEL", "")
    monkeypatch.setattr(gemini_ai, "AI_PROVIDER", "mistral")
    url, model = gemini_ai._openai_endpoint()
    assert url == "https://api.mistral.ai/v1/chat/completions"
    assert model == "codestral-latest"

    monkeypatch.setattr(gemini_ai, "AI_BASE_URL", "http://localhost:11434/v1/chat/completions")
    monkeypatch.setattr(gemini_ai, "AI_MODEL", "llama3.2")
    monkeypatch.setattr(gemini_ai, "AI_PROVIDER", "local")
    url, model = gemini_ai._openai_endpoint()
    assert url == "http://localhost:11434/v1/chat/completions"
    assert model == "llama3.2"


def test_openai_endpoint_requires_base_url(monkeypatch):
    import gemini_ai
    monkeypatch.setattr(gemini_ai, "AI_PROVIDER", "openai_compatible")
    monkeypatch.setattr(gemini_ai, "AI_BASE_URL", "")
    with pytest.raises(RuntimeError):
        gemini_ai._openai_endpoint()


def test_openai_chat_builds_request_and_parses(monkeypatch):
    """The Mistral call must POST the model + message, send a Bearer token, and
    return the first choice's content."""
    import gemini_ai
    monkeypatch.setattr(gemini_ai, "AI_PROVIDER", "mistral")
    monkeypatch.setattr(gemini_ai, "AI_BASE_URL", "")
    monkeypatch.setattr(gemini_ai, "AI_MODEL", "")
    monkeypatch.setattr(gemini_ai, "MISTRAL_API_KEY", "secret-key")
    captured = {}

    class FakeResp:
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def read(self):
            return json.dumps(
                {"choices": [{"message": {"content": "  hello from mistral  "}}]}
            ).encode("utf-8")

    def fake_urlopen(req, timeout=None):
        captured["url"] = req.full_url
        captured["auth"] = req.get_header("Authorization")
        captured["body"] = json.loads(req.data.decode("utf-8"))
        return FakeResp()

    monkeypatch.setattr(gemini_ai.urllib.request, "urlopen", fake_urlopen)
    out = gemini_ai._call_openai_chat("my prompt")
    assert out == "hello from mistral"
    assert captured["url"] == "https://api.mistral.ai/v1/chat/completions"
    assert captured["auth"] == "Bearer secret-key"
    assert captured["body"]["model"] == "codestral-latest"
    assert captured["body"]["messages"] == [{"role": "user", "content": "my prompt"}]


def test_openai_chat_wraps_http_error(monkeypatch):
    import gemini_ai
    import urllib.error
    monkeypatch.setattr(gemini_ai, "AI_PROVIDER", "mistral")
    monkeypatch.setattr(gemini_ai, "MISTRAL_API_KEY", "k")

    def fake_urlopen(req, timeout=None):
        raise urllib.error.HTTPError(
            req.full_url, 401, "Unauthorized", {}, io.BytesIO(b'{"error":"bad key"}'))

    monkeypatch.setattr(gemini_ai.urllib.request, "urlopen", fake_urlopen)
    with pytest.raises(RuntimeError) as exc:
        gemini_ai._call_openai_chat("hi")
    assert "Mistral" in str(exc.value) and "401" in str(exc.value)


# ── Engine: right-dock tab geometry + switching ──────────────────────────────

@pytest.fixture
def eng():
    import engine as engine_module
    return engine_module.Engine()


def test_dock_tabs_sit_above_the_embedded_panels(eng):
    from engine import DOCK_TAB_H
    dock = eng.rects["properties"]
    assert eng.properties.embedded is True
    assert eng.properties.rect.top == dock.top + DOCK_TAB_H
    assert eng.ai_panel.rect == eng.properties.rect
    assert eng.properties.rect.height == dock.height - DOCK_TAB_H


def test_clicking_the_ai_tab_switches_and_focuses(eng):
    tab = eng._dock_tabs_r["ai"]
    pygame.event.post(pygame.event.Event(
        pygame.MOUSEBUTTONDOWN, pos=tab.center, button=1))
    eng._handle_events()
    assert eng.right_tab == "ai"
    assert eng.ai_panel.focused is True


def test_clicking_properties_tab_returns_and_blurs_ai(eng):
    pygame.event.post(pygame.event.Event(
        pygame.MOUSEBUTTONDOWN, pos=eng._dock_tabs_r["ai"].center, button=1))
    eng._handle_events()
    pygame.event.post(pygame.event.Event(
        pygame.MOUSEBUTTONDOWN, pos=eng._dock_tabs_r["properties"].center, button=1))
    eng._handle_events()
    assert eng.right_tab == "properties"
    assert eng.ai_panel.focused is False


def test_dock_toggle_collapses_the_whole_dock(eng):
    pygame.event.post(pygame.event.Event(
        pygame.MOUSEBUTTONDOWN, pos=eng._dock_toggle_r.center, button=1))
    eng._handle_events()
    assert eng.properties.collapsed is True


def test_open_ai_tab_uncollapses_and_focuses(eng):
    eng.properties.collapsed = True
    eng._recompute_layout()
    eng._open_ai_tab()
    assert eng.properties.collapsed is False
    assert eng.right_tab == "ai"
    assert eng.ai_panel.focused is True


def test_f1_opens_the_ai_tab(eng):
    eng._handle_keydown(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_F1, unicode=""))
    assert eng.right_tab == "ai"


def test_engine_typing_in_ai_box_is_delivered_once(eng):
    """A keystroke must reach the AI text box exactly once (routing it in
    both the general panel pass and the KEYDOWN pass would double letters)."""
    pygame.event.post(pygame.event.Event(
        pygame.MOUSEBUTTONDOWN, pos=eng._dock_tabs_r["ai"].center, button=1))
    eng._handle_events()
    for ch in "jump":
        pygame.event.post(pygame.event.Event(
            pygame.KEYDOWN, key=pygame.K_a, unicode=ch))
    eng._handle_events()
    assert eng.ai_panel.input_text == "jump"


def test_ai_insert_without_open_editor_warns(eng):
    eng.console.messages = []
    eng._ai_insert_code("X = 1")
    assert any("Open a script" in m[0] for m in eng.console.messages)


def test_ai_insert_replace_into_open_editor(eng):
    eng.script_editor.visible = True
    eng.script_editor.lines = ["OLD = 1", "OLD2 = 2"]
    eng._ai_insert_code("Y = 2", mode="replace")
    assert eng.script_editor.lines == ["Y = 2"]


def test_ai_insert_add_appends_to_open_editor(eng):
    eng.script_editor.visible = True
    eng.script_editor.lines = ["OLD = 1"]
    eng._ai_insert_code("Y = 2", mode="add")
    assert eng.script_editor.lines == ["OLD = 1", "", "Y = 2"]


def test_ai_insert_uses_named_target_without_opening(eng):
    from objects import Part
    obj = Part(x=0, y=0, width=10, height=10)
    obj.name = "Hero"
    obj.script = "OLD = 1"
    eng.world.objects.append(obj)
    eng.script_editor.visible = False
    eng._ai_insert_code("HP = 3", mode="replace", target="Hero")
    assert obj.script == "HP = 3"
    assert eng.script_editor.visible is False   # never forced open


def test_ai_insert_add_to_named_target_appends(eng):
    from objects import Part
    obj = Part(x=0, y=0, width=10, height=10)
    obj.name = "Hero"
    obj.script = "OLD = 1"
    eng.world.objects.append(obj)
    eng._ai_insert_code("HP = 3", mode="add", target="Hero")
    assert obj.script == "OLD = 1\n\nHP = 3"


def test_ai_apply_actions_creates_object_and_logs(eng):
    eng.world.objects = [o for o in eng.world.objects if o.object_type != "Part"]
    eng.console.messages = []
    eng._ai_apply_actions([
        {"op": "create", "type": "Part", "name": "Goblin", "x": 250, "y": 300},
        {"op": "add_script", "name": "Goblin", "script": "def on_update(dt):\n    pass"},
    ])
    goblin = next(o for o in eng.world.objects if o.name == "Goblin")
    assert goblin is not None
    assert goblin.x == 250.0 and goblin.y == 300.0
    assert eng.world.selected is goblin
    info = [m[0] for m in eng.console.messages]
    assert any("created Part 'Goblin'" in m for m in info)
    assert any("applied 2/2 scene action(s)" in m for m in info)


def test_ai_apply_actions_empty_does_nothing(eng):
    eng.console.messages = []
    eng._ai_apply_actions([])
    assert not any("[AI]" in m[0] for m in eng.console.messages)


def test_ai_insert_falls_back_to_selection(eng):
    from objects import Part
    obj = Part(x=0, y=0, width=10, height=10)
    obj.name = "Hero"
    obj.script = "OLD = 1"
    eng.world.objects.append(obj)
    eng.world.select(obj)
    eng._ai_insert_code("HP = 3", mode="replace", target="NoSuchScript")
    assert obj.script == "HP = 3"


# ── API knowledge base (single source of truth for autocomplete + the AI) ──────

def test_engine_api_reference_matches_runtime():
    import engine_api
    ref = engine_api.api_reference()
    # Real input API (scripting.py InputProxy) — and NOT the old made-up one.
    assert "input.key" in ref
    assert "input.pressed" in ref
    assert "input.released" in ref
    assert "input.action_axis" in ref
    assert "is_down" not in ref
    assert "was_pressed" not in ref
    assert "was_released" not in ref
    # Methods the model invented / that don't exist must not be advertised.
    assert "apply_force" not in ref
    assert "world.props" not in ref
    # A few real helpers + hooks that must be present.
    assert "self.set_center" in ref
    assert "game.get" in ref
    assert "on_collision_stay" in ref
    assert "on_trigger_exit" in ref


def test_engine_api_reference_warns_about_attribute_whitelist():
    import engine_api
    # self.<name> assignment is whitelisted at runtime (ObjectProxy.__setattr__).
    assert "score" not in engine_api.SELF_WRITABLE
    assert "gravity" not in engine_api.SELF_WRITABLE
    assert "velocity_y" in engine_api.SELF_WRITABLE
    ref = engine_api.api_reference()
    assert "AttributeError" in ref
    assert "find_all_by_name" in ref
    assert "Pipe*" in ref          # explicitly tells the model NOT to use a wildcard
    assert "game.set" in ref


def test_ai_prompts_use_canonical_api():
    import gemini_ai
    for prompt in (gemini_ai._SYSTEM, gemini_ai._ADVISORY):
        assert "input.key" in prompt
        assert "input.is_down" not in prompt
        assert "was_pressed" not in prompt
        assert "input.axis(" not in prompt


# ── Multiple code blocks in one answer route to every target ──────────────────

def test_gemini_extract_routed_code_multiple_targets():
    from gemini_ai import extract_routed_code
    raw = ("Here you go:\n\n"
           "TARGET: Bird\n```python\ndef on_start():\n    pass\n```\n\n"
           "TARGET: Pipe\n```python\ndef on_update(dt):\n    pass\n```\n")
    assert extract_routed_code(raw) == [
        ("Bird", "def on_start():\n    pass"),
        ("Pipe", "def on_update(dt):\n    pass"),
    ]


def test_gemini_extract_routed_code_same_target_joined():
    from gemini_ai import extract_routed_code
    raw = ("TARGET: Bird\n```python\nA = 1\n```\n"
           "TARGET: Bird\n```python\nB = 2\n```")
    assert extract_routed_code(raw) == [("Bird", "A = 1\n\nB = 2")]


def test_gemini_extract_routed_code_no_targets_merges():
    from gemini_ai import extract_routed_code
    raw = "```python\nA = 1\n```\n```python\nB = 2\n```"
    assert extract_routed_code(raw) == [("", "A = 1\n\nB = 2")]


def test_gemini_extract_routed_code_ignores_non_python_fences():
    from gemini_ai import extract_routed_code
    raw = "TARGET: Bird\n```python\nA = 1\n```\n```json\n{}\n```"
    assert extract_routed_code(raw) == [("Bird", "A = 1")]


def test_ai_panel_replace_applies_every_block():
    panel = _ai()
    calls = []
    panel.on_insert = lambda code, mode, target: calls.append((target, code))
    panel.answer = ("TARGET: Bird\n```python\nA = 1\n```\n"
                    "TARGET: Pipe\n```python\nB = 2\n```")
    surf = pygame.Surface((260, 700))
    panel.draw(surf)
    panel.handle_event(_click(panel._replace_rect().center))
    assert calls == [("Bird", "A = 1"), ("Pipe", "B = 2")]
    assert "2 scripts" in panel.status

