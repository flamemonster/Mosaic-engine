"""AI Assistant backend for the Studio.

Two modes share one backend:

* ``ask()`` — the primary, *advisory* assistant. It answers engine questions,
  explains console errors and recommends fixes, given a context blob built by
  ai_context.py. Answers are plain prose, optionally containing a ```python
  code block the user can Insert into the Script Editor.
* ``generate_script()`` — the legacy pure code-generation path (still used by
  the in-editor prompt).

The module speaks to several providers, selected by ``ai_config.AI_PROVIDER``:

* ``"gemini"`` (default) — Google's native REST ``generateContent`` API.
* anything else — an OpenAI-compatible ``/chat/completions`` endpoint
  (``"mistral"``, ``"groq"``, ``"openrouter"``, ``"cerebras"``, a local
  Ollama/LM Studio server, ...). Built-in defaults exist for the named
  providers; ``AI_BASE_URL``/``AI_MODEL`` override them.

The code targets the engine's runtime scripting API (see scripting.py).
This module uses only the Python standard library (urllib) — no extra
dependencies are required.
"""

import ast
import json
import os
import re
import urllib.error
import urllib.request

try:
    from ai_config import (
        AI_PROVIDER as _PROVIDER,
        AI_API_KEY as _API_KEY,
        AI_MODEL as _AI_MODEL,
        AI_BASE_URL as _BASE_URL,
        GEMINI_API_KEY as _KEY,
        GEMINI_MODEL as _MODEL,
        MISTRAL_API_KEY as _MISTRAL_KEY,
    )
except Exception:  # pragma: no cover - config file missing/broken
    _PROVIDER = os.environ.get("AI_PROVIDER", "gemini").strip().lower()
    _API_KEY = os.environ.get("AI_API_KEY", "").strip()
    _AI_MODEL = os.environ.get("AI_MODEL", "").strip()
    _BASE_URL = os.environ.get("AI_BASE_URL", "").strip()
    _KEY = os.environ.get("GEMINI_API_KEY", "")
    _MODEL = os.environ.get("GEMINI_MODEL", "gemini-3.6-flash")
    _MISTRAL_KEY = os.environ.get("MISTRAL_API_KEY", "").strip()

GEMINI_API_KEY = _KEY
GEMINI_MODEL = _MODEL
GEMINI_URL = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"

# Provider selection for OpenAI-compatible backends.
AI_PROVIDER = _PROVIDER or "gemini"
AI_API_KEY = _API_KEY
AI_MODEL = _AI_MODEL
AI_BASE_URL = _BASE_URL
MISTRAL_API_KEY = _MISTRAL_KEY

# Default endpoint + model per named OpenAI-compatible provider.
_PROVIDER_PRESETS = {
    "mistral": ("https://api.mistral.ai/v1/chat/completions",
                "codestral-latest"),
    "groq": ("https://api.groq.com/openai/v1/chat/completions",
             "llama-3.3-70b-versatile"),
    "openrouter": ("https://openrouter.ai/api/v1/chat/completions",
                   "openrouter/free"),
    "cerebras": ("https://api.cerebras.ai/v1/chat/completions",
                 "llama-3.3-70b"),
}
_PROVIDER_NAMES = {
    "gemini": "Gemini", "mistral": "Mistral", "groq": "Groq",
    "openrouter": "OpenRouter", "cerebras": "Cerebras",
    "local": "the local model", "openai_compatible": "the AI service",
}

try:
    from engine_api import api_reference
except Exception:  # pragma: no cover - keep the assistant usable without it
    def api_reference(include_docs=True):
        return ""


_SYSTEM_HEAD = """You write game scripts for a 2D Python + Pygame game engine ("the Studio").
Scripts are plain Python 3 executed against the engine's runtime API. Output ONLY
Python code inside a single ```python code block. No explanations, no prose, no
markdown outside the block.

"""

_SYSTEM_RULES = """
RULES:
- Use ONLY the API above. NO imports, NO external libraries, NO files.
- Top-level constants and helper functions are fine; module-level vars are
  shared across callbacks.
- Keep scripts short and robust; guard against missing templates/components.
- When the request needs NEW objects (bullets, enemies, waves, particles),
  create them with spawn("TemplateName", ...) using a template the user named,
  else a sensible default like "Bullet", "Enemy", or "Enemy_1".
- Change object properties directly: e.g. self.color = (255, 0, 0);
  self.x += 200 * dt; self.rotation += 90 * dt.
"""

_SYSTEM = _SYSTEM_HEAD + "\n" + api_reference() + "\n" + _SYSTEM_RULES


_ADVISORY_HEAD = """You are the built-in assistant for a 2D Python + Pygame game
engine ("the Studio"). You help a game designer understand the engine and fix
problems. You are ADVISORY: answer questions in clear, concise prose. Explain
*why* something happens and give concrete, actionable steps.

You may be given context sections (SCENE, SELECTED OBJECT, MENTIONED, FAILING
SCRIPT(S), OUTPUT CONSOLE). Use them. The user references specific
objects/scripts with @Name.

Guidelines:
- If a FAILING SCRIPT(S) section is present, the exact statement that threw is
  marked by its line number. Read that line (and the few around it) and state
  the SPECIFIC cause of the error — what the code does that Python rejects, or
  why the value/template/API it uses doesn't exist — then give the concrete fix.
- If the console shows an error, identify the likely cause and the fix first.
- Refer to real objects/components/values from the context, by name.
- When a code change would help, include ```python code block(s) implementing
  it, using ONLY the engine runtime API below (no imports, no files).
- ALWAYS put a routing line on the line just before every code block, so the
  code can be applied without the user opening anything. Use exactly one of:
  `TARGET: ObjectName/ScriptName` (a Script component on an object),
  `TARGET: ObjectName` (that object's own script), or
  `TARGET: __world__/WorldScriptName` (a world script). Choose the name from
  the CONTEXT below — when fixing a crash, use the FAILING SCRIPT(S) name; when
  changing behavior, use the SELECTED OBJECT or a MENTIONED object's script
  name. Only omit TARGET if there is truly no script that should receive it.
- If the fix spans MULTIPLE scripts, emit a SEPARATE `TARGET:` line + ```python
  block for each one (one block per script). A single Replace/Add click applies
  them all, so never cram two scripts into one block or mention a second target
  without its own block.
- When the user asks you to ADD or CHANGE objects in the SCENE ITSELF (a
  layout request — "add an enemy on the left", "make the coin smaller", "turn
  the player red", "create the objects for me" — not a script-behavior fix),
  emit an ACTIONS block. The user applies it by clicking the Apply button.
  - Put the literal line `ACTIONS:` on its own line, then the calls below it.
  - Put this block OUTSIDE any ``` code fence, in plain text.
  - One action per line, literal values ONLY, everything on ONE line (escape
    newlines inside scripts as \\n):
      ACTIONS:
      create(type="Part", name="Goblin", x=400, y=200, width=40, height=60, color=(30,180,90))
      create(type="Sprite", name="Coin", x=120, y=80, width=24, height=24)
      set(name="Player", prop="x", value=150)
      set(name="Player", prop="color", value=(255,220,60))
      add_script(name="Goblin", script="def on_update(dt):\\n    self.x += 30*dt")
  - NEVER write create()/set()/add_script() calls inside a ```python fence: the
    code block is only for a SCRIPT (which uses TARGET, above). Keep the
    ACTIONS block and any script code block SEPARATE.
  - Create types: Part (shape: rectangle/circle/triangle/hexagon), Sprite,
    Tilemap, UIButton, UILabel, UIBar, UIPanel. set() changes real attributes
    (x, y, width, height, color, shape, rotation, visible, physics_enabled,
    collidable, text, value, max_value, ...); other keys become custom props.
  - Use EXACT object names from the CONTEXT; never invent objects that are not
    there. Use TARGET + code when the change belongs in a SCRIPT instead.
- Keep answers short. Do not pad with restated questions or disclaimers.
- If context is missing, say what you'd need rather than inventing details.

"""
_ADVISORY = _ADVISORY_HEAD + "\n" + api_reference()


def provider_name():
    """Human-readable name of the configured provider (for messages/tests)."""
    key = (AI_PROVIDER or "gemini").strip().lower()
    return _PROVIDER_NAMES.get(key, key.title() or "AI")


def _active_key():
    """The API key that belongs to the configured provider."""
    if (AI_PROVIDER or "gemini").strip().lower() == "gemini":
        return GEMINI_API_KEY
    return AI_API_KEY or MISTRAL_API_KEY


def available():
    """True when an API key is configured and calls can be attempted."""
    return bool((_active_key() or "").strip())


def _openai_endpoint():
    """Resolve (url, model) for the configured OpenAI-compatible provider."""
    provider = (AI_PROVIDER or "").strip().lower()
    base = (AI_BASE_URL or "").strip()
    model = (AI_MODEL or "").strip()
    preset = _PROVIDER_PRESETS.get(provider)
    if preset:
        base = base or preset[0]
        model = model or preset[1]
    if not base:
        raise RuntimeError(
            f"No AI_BASE_URL configured for provider '{provider}'. "
            "Set AI_BASE_URL in ai_config.py.")
    if not model:
        raise RuntimeError(
            f"No AI_MODEL configured for provider '{provider}'. "
            "Set AI_MODEL in ai_config.py.")
    return base, model


def _call_openai_chat(prompt_text, timeout=45):
    """POST the prompt to an OpenAI-compatible /chat/completions endpoint
    (Mistral, Groq, OpenRouter, a local server, ...) and return the text."""
    url, model = _openai_endpoint()
    key = (_active_key() or "").strip()
    body = {
        "model": model,
        "messages": [{"role": "user", "content": prompt_text}],
        "temperature": 0.4,
        "max_tokens": 1500,
    }
    headers = {"Content-Type": "application/json", "Accept": "application/json"}
    if key:
        headers["Authorization"] = "Bearer " + key
    req = urllib.request.Request(
        url,
        data=json.dumps(body).encode("utf-8"),
        headers=headers,
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            data = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        detail = ""
        try:
            detail = e.read().decode("utf-8", "replace")
        except Exception:
            pass
        raise RuntimeError(f"{provider_name()} HTTP {e.code}: {detail[:400]}") from e
    except urllib.error.URLError as e:
        raise RuntimeError(
            f"Network error talking to {provider_name()}: {e.reason}") from e

    choices = data.get("choices") or []
    if not choices:
        raise RuntimeError(f"{provider_name()} returned no choices: {data}")
    message = choices[0].get("message") or {}
    text = (message.get("content") or "").strip()
    if not text:
        raise RuntimeError(f"{provider_name()} returned an empty response")
    return text


def _complete(prompt_text, timeout=45):
    """Route a prompt to whichever provider is configured."""
    if (AI_PROVIDER or "gemini").strip().lower() == "gemini":
        return _call_gemini(prompt_text, timeout=timeout)
    return _call_openai_chat(prompt_text, timeout=timeout)


def _call_gemini(prompt_text, timeout=45):
    """POST the prompt to Gemini and return the raw response text."""
    body = {
        "contents": [{"role": "user", "parts": [{"text": prompt_text}]}],
        "generationConfig": {"temperature": 0.4, "maxOutputTokens": 1500,
                             "candidateCount": 1},
    }
    url = GEMINI_URL.format(model=GEMINI_MODEL) + "?key=" + GEMINI_API_KEY
    req = urllib.request.Request(
        url,
        data=json.dumps(body).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            data = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        detail = ""
        try:
            detail = e.read().decode("utf-8", "replace")
        except Exception:
            pass
        raise RuntimeError(f"Gemini HTTP {e.code}: {detail[:400]}") from e
    except urllib.error.URLError as e:
        raise RuntimeError(f"Network error talking to Gemini: {e.reason}") from e

    candidates = data.get("candidates") or []
    if not candidates:
        fb = data.get("promptFeedback") or {}
        raise RuntimeError(f"Gemini returned no candidates: {fb}")
    parts = candidates[0].get("content", {}).get("parts", []) or []
    text = "\n".join(p.get("text", "") for p in parts).strip()
    if not text:
        raise RuntimeError("Gemini returned an empty response")
    return text


_TARGET_RE = re.compile(r"^\s*#*\s*TARGET:\s*(.+?)\s*$")
_TARGET_LINE_RE = re.compile(r"^\s*#*\s*TARGET:\s*.*$")

_ACTIONS_HEADER_RE = re.compile(r"^\s*#*\s*ACTIONS:\s*$", re.MULTILINE)
_ACTION_START_RE = re.compile(r"^\s*([A-Za-z_][A-Za-z0-9_]*)\s*\(")
_ACTION_LINE_RE = re.compile(r"^\s*([A-Za-z_][A-Za-z0-9_]*)\s*\((.*)\)\s*$",
                             re.DOTALL)

# The op names that may appear in a scene-action block, with the keyword
# arguments each one *requires* to be considered a real action. Used by the
# no-header fallback so an action call is never confused with ordinary script
# code (``create``/``add_script`` are not engine runtime functions, and a
# bare ``set(name=..., prop=...)`` is not the Python builtin).
_QUALIFIED_OP_KEYS = {
    "create": ("type",),
    "set": ("name", "prop"),
    "add_script": ("name", "script"),
}


def _is_qualified_action(act):
    """True when `act` is one of the known scene ops with its required keys."""
    req = _QUALIFIED_OP_KEYS.get(act.get("op"))
    return bool(req) and all(k in act for k in req)


def _extract_actions_fallback(raw):
    """Last-resort action reader for when the model forgets the ``ACTIONS:``
    header and drops the calls straight into a ```python block (common with
    non-Gemini providers). Scans every line -- fences included -- and keeps any
    run of ``create``/``set``/``add_script`` calls whose required keys are all
    present. Wrapped calls are rebuilt with the same paren-balancing rule."""
    actions = []
    buf = ""
    for ln in raw.split("\n"):
        if ln.lstrip().startswith("```"):
            buf = ""                      # a fence can't be mid-call
            continue
        if not buf:
            m = _ACTION_START_RE.match(ln)
            if not m or m.group(1) not in _QUALIFIED_OP_KEYS:
                continue
            if re.match(r"^\s*TARGET:\s*", ln):
                continue
            buf = ln
        else:
            buf += " " + ln               # continuation of a wrapped call
        if not _balanced(buf):
            continue
        act = _parse_action_line(buf)
        buf = ""
        if act is not None and _is_qualified_action(act):
            actions.append(act)
    return actions


def extract_actions(raw):
    """Return the list of scene actions in an AI answer, or [].

    The advisory model is told it may emit an ``ACTIONS:`` block (one
    ``op(key=value, ...)`` call per line, literal values only) when the user
    asks it to create objects or edit their properties in the scene. Each
    action becomes a dict ``{"op": ..., key: value, ...}`` with values parsed
    via ``ast.literal_eval`` -- coercion never executes code. Long calls may
    be wrapped over several lines (the parser keeps buffering until parens
    balance).

    Providers are inconsistent about the format, so this is forgiving: it
    tries the explicit ``ACTIONS:`` block first (markdown ``###``/``#``
    prefixes and calls wrapped in a ``` fence are tolerated), and if that
    finds nothing it falls back to scanning the whole answer for well-formed
    ``create``/``set``/``add_script`` calls. A model that ignores the format
    therefore never silently hides the Apply button. Nothing is ever applied
    automatically; the panel's Apply button runs the result."""
    if not raw:
        return []
    if "ACTIONS" in raw:
        actions = _extract_actions_header(raw)
        if actions:
            return actions
    return _extract_actions_fallback(raw)


def _extract_actions_header(raw):
    """Parse an explicit ``ACTIONS:`` block (actions as plain lines)."""
    lines = raw.split("\n")
    started = False
    in_fence = False
    actions = []
    buf = ""
    for ln in lines:
        if ln.lstrip().startswith("```"):
            if started and not buf:
                break                    # actions block ends at a code fence
            in_fence = not in_fence
            continue
        if not started:
            if in_fence:
                continue                 # header inside a fence isn't actions
            if _ACTIONS_HEADER_RE.match(ln):
                started = True
            continue
        stripped = ln.strip()
        if not stripped:
            continue
        if not buf:
            if _ACTION_START_RE.match(ln) is None or re.match(r"^\s*#*\s*TARGET:\s*", ln):
                break                    # prose headed off again — block done
            buf = ln
        else:
            buf += " " + ln              # continuation of a wrapped call
        if not _balanced(buf):
            continue
        act = _parse_action_line(buf)
        buf = ""
        if act is not None:
            actions.append(act)
    return actions


def _balanced(text):
    """True when parentheses/quotes in `text` are closed (rough scan)."""
    depth = 0
    quote = None
    i, n = 0, len(text)
    while i < n:
        ch = text[i]
        if quote:
            if ch == "\\":
                i += 2
                continue
            if ch == quote:
                quote = None
        elif ch in ("'", '"'):
            quote = ch
        elif ch == "(":
            depth += 1
        elif ch == ")":
            depth -= 1
            if depth < 0:
                return True
        i += 1
    return depth <= 0 and quote is None


def _parse_action_line(line):
    """Parse one ``op(key=value, ...)`` line into a dict whose values were
    safely literal-evaluated (numbers, strings, booleans, tuples, lists,
    dicts). Returns None when the line isn't a valid single-call action."""
    m = _ACTION_LINE_RE.match(line)
    if not m:
        return None
    op = m.group(1)
    try:
        tree = ast.parse(op + "(" + m.group(2) + ")", mode="eval")
    except SyntaxError:
        return None
    call = tree.body
    if not isinstance(call, ast.Call) or getattr(call, "args", None):
        return None                      # positional arguments not allowed
    kwargs = {}
    for kw in call.keywords or []:
        if kw.arg is None:
            return None                  # no **kwargs, no positional
        try:
            kwargs[kw.arg] = ast.literal_eval(kw.value)
        except Exception:
            return None
    return {"op": op, **kwargs}


def extract_target(raw):
    """Return the script named by a ``TARGET:`` line in a Gemini answer, or ''.

    The advisory model is told to emit ``TARGET: ObjectName`` (or
    ``ObjectName/ScriptName`` / ``__world__/WorldScriptName``) just above a code
    block when the code belongs to one specific script. Returns the first one
    found so Insert can route the code to the right place."""
    for line in (raw or "").split("\n"):
        m = _TARGET_RE.match(line)
        if m:
            return m.group(1).strip()
    return ""


def _strip_target_lines(code):
    """Drop ``TARGET: ...`` lines the model may have left *inside* a code
    block — they are routing metadata, not valid engine script."""
    out = [ln for ln in code.split("\n") if not _TARGET_LINE_RE.match(ln)]
    return "\n".join(out).strip("\n")


def _strip_action_lines(code):
    """Remove scene-action calls (and ``ACTIONS:`` headers) the model may have
    put *inside* a code block — they are routed to the Apply button, not
    inserted as script. Only well-formed, qualified action calls are dropped,
    so ordinary script code is left untouched. Wrapped calls are consumed with
    their continuation lines."""
    lines = code.split("\n")
    out = []
    i, n = 0, len(lines)
    while i < n:
        ln = lines[i]
        if _ACTIONS_HEADER_RE.match(ln):
            i += 1
            continue
        m = _ACTION_START_RE.match(ln)
        if m and m.group(1) in _QUALIFIED_OP_KEYS:
            buf = ln
            j = i
            while j < n:
                if j > i:
                    buf += " " + lines[j]
                if _balanced(buf):
                    break
                j += 1
            act = _parse_action_line(buf)
            if act is not None and _is_qualified_action(act):
                i = j + 1
                continue                  # drop the action + its continuations
        out.append(ln)
        i += 1
    return "\n".join(out)


def _finalize_code(code):
    """Normalise an extracted block: drop TARGET routing lines and any scene
    actions the model mixed in, then trim blank lines."""
    return _strip_action_lines(_strip_target_lines(code)).strip("\n")


def extract_code(raw):
    """Pull the Python code out of a Gemini response."""
    text = raw.strip()
    if "```" not in text:
        return _finalize_code(text)
    candidates = []
    for b in text.split("```"):
        if not b.strip():
            continue
        content = b.strip()
        tagged = False
        for tag in ("python", "py"):
            if content.startswith(tag + "\n"):
                content = content[len(tag):].lstrip("\n")
                tagged = True
                break
        candidates.append((tagged, content))
    if not candidates:
        return _finalize_code(text)
    best = max(candidates, key=lambda c: (c[0], c[1].count("\n") + 1, len(c[1])))
    return _finalize_code(best[1].strip())


def extract_code_blocks(raw):
    """Return EVERY code block in an answer as ``{"target", "code"}`` dicts.

    Each block is paired with the ``TARGET:`` line that appears just before it
    (``""`` when there is none). Python-tagged and untagged fences count;
    fences with another language tag (``json``, ``text``, ...) are ignored.
    Blocks that reduce to nothing after stripping TARGET/action lines (e.g. a
    stray ACTIONS example in a fence) are dropped."""
    if not raw:
        return []
    blocks = []
    pending_target = ""
    in_fence = False
    tag = ""
    buf = []
    saw_fence = False
    for ln in raw.split("\n"):
        ls = ln.lstrip()
        if not in_fence:
            if ls.startswith("```"):
                in_fence = True
                tag = ls[3:].strip().lower()
                buf = []
                saw_fence = True
                continue
            m = _TARGET_RE.match(ln)
            if m:
                pending_target = m.group(1).strip()
            continue
        if ls.startswith("```"):
            in_fence = False
            code = _finalize_code("\n".join(buf))
            if code and tag in ("", "python", "py"):
                blocks.append({"target": pending_target, "code": code})
                pending_target = ""
            buf = []
            continue
        buf.append(ln)
    if not saw_fence:
        code = _finalize_code(raw)
        return [{"target": extract_target(raw), "code": code}] if code else []
    return blocks


def extract_routed_code(raw):
    """Group :func:`extract_code_blocks` by target, preserving first-seen
    order and joining blocks that share a target with a blank line.

    Returns a list of ``(target, code)`` pairs so a multi-script answer can be
    routed to ALL of its targets (not just the first/largest block). A single
    block with no ``TARGET:`` stays a single ``("", code)`` pair."""
    order = []
    merged = {}
    for blk in extract_code_blocks(raw):
        target = blk.get("target", "")
        code = blk.get("code", "")
        if not code:
            continue
        if target not in merged:
            merged[target] = code
            order.append(target)
        else:
            merged[target] = merged[target] + "\n\n" + code
    return [(t, merged[t]) for t in order]



def generate_script(user_prompt, context="", timeout=45):
    """Generate and return Python source code for the given prompt.

    Raises RuntimeError if no key is configured or the API call fails.
    """
    if not available():
        raise RuntimeError(
            f"No {provider_name()} API key configured. "
            "Set AI_API_KEY (or ai_config.py).")
    msg = _SYSTEM
    if context.strip():
        msg += "\n\nSCRIPT WILL BE ATTACHED TO THIS OBJECT:\n" + context.strip()
    msg += "\n\nUSER REQUEST:\n" + user_prompt.strip()
    return extract_code(_complete(msg, timeout=timeout))


def ask(question, context="", timeout=45, history=None):
    """Advisory Q&A: return the assistant's prose answer (which may include a
    ```python code block for the user to Insert).

    ``history`` optionally carries this session's earlier turns, older first, as
    a list of ``{"role": "user"|"assistant", "text": str}`` dicts — a short
    rolling chat memory so follow-up questions have what was already said.
    Raises RuntimeError when no key is configured or the API call fails.
    """
    if not available():
        raise RuntimeError(
            f"No {provider_name()} API key configured. "
            "Set AI_API_KEY (or ai_config.py).")
    msg = _ADVISORY
    turns = []
    for t in (history or []):
        if isinstance(t, dict):
            turns.append(("user" if t.get("role") == "user" else "assistant",
                          t.get("text") or ""))
        elif isinstance(t, (tuple, list)) and len(t) == 2:
            # a plain (question, answer) pair from the panel's chat memory
            turns.append(("user", t[0] or ""))
            turns.append(("assistant", t[1] or ""))
        elif t is not None:
            turns.append(("user", str(t)))
    if turns:
        transcript = "\n".join(
            f"{'USER' if role == 'user' else 'ASSISTANT'}: {str(text).strip()}"
            for role, text in turns)
        msg += ("\n\nPREVIOUS CONVERSATION (already answered — use it for "
                f"follow-ups as needed, do not repeat it):\n{transcript}")
    if context and context.strip():
        msg += "\n\nCONTEXT:\n" + context.strip()
    msg += "\n\nQUESTION:\n" + question.strip()
    return _complete(msg, timeout=timeout)