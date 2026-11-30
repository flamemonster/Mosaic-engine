"""Context assembly for the Studio's AI Assistant.

The AI panel is advisory: it answers engine questions, explains errors and
recommends fixes. To do that well it needs a compact snapshot of *what the
user is looking at* right now — the selected object, any objects/scripts the
user referenced with an ``@Name`` mention, and the tail of the Output console
(so it can see errors as they happen).

This module is deliberately pure: it reads from a World / ConsolePanel but
never mutates them, and returns a single plain-text string. That keeps it
trivially unit-testable without any pygame surface.
"""

import re

_MENTION = re.compile(r"@([A-Za-z0-9_]+)")


def _norm(text):
    """Lowercase and strip every non-alphanumeric char, so ``@Lava_Pit``,
    ``@lava pit`` and ``@LavaPit`` all refer to the same object."""
    return re.sub(r"[^a-z0-9]", "", (text or "").lower())


def _iter_entities(world):
    """Yield (kind, entity) for every object and world script in the scene."""
    for obj in getattr(world, "objects", None) or []:
        yield "object", obj
    for ws in getattr(world, "world_scripts", None) or []:
        yield "world_script", ws


def find_mentions(question, world):
    """Return a list of (kind, entity) referenced by ``@Name`` in `question`.

    Two passes so both single-word (``@Player``) and spaced
    (``@Lava Pit``) object names work. Results are de-duplicated by name.
    """
    if not question or world is None:
        return []
    by_norm = {}
    for kind, ent in _iter_entities(world):
        by_norm.setdefault(_norm(getattr(ent, "name", "")), []).append((kind, ent))

    found = []
    seen = set()
    qlow = question.lower()
    for items in by_norm.values():
        for kind, ent in items:
            name = getattr(ent, "name", "")
            if name and ("@" + name.lower()) in qlow and name not in seen:
                seen.add(name)
                found.append((kind, ent))
    for token in _MENTION.findall(question):
        for kind, ent in by_norm.get(_norm(token), []):
            name = getattr(ent, "name", "")
            if name not in seen:
                seen.add(name)
                found.append((kind, ent))
    return found


def _indent(text, prefix="    "):
    return "\n".join(prefix + ln for ln in (text or "").splitlines())


def _truncate(text, max_lines):
    lines = (text or "").splitlines()
    if max_lines and len(lines) > max_lines:
        kept = lines[:max_lines]
        kept.append(f"... ({len(lines) - max_lines} more lines)")
        return "\n".join(kept)
    return "\n".join(lines)


def describe_object(obj, max_script_lines=200):
    """Short description of one object, including any attached scripts."""
    lines = [
        f"Object '{obj.name}' (type {getattr(obj, 'object_type', '?')})",
        f"  position ({getattr(obj, 'x', '?')}, {getattr(obj, 'y', '?')}), "
        f"size ({getattr(obj, 'width', '?')}x{getattr(obj, 'height', '?')})",
    ]
    comps = getattr(obj, "components", None) or []
    if comps:
        lines.append("  components: " + ", ".join(
            f"{c.comp_type}({c.name})" for c in comps))
    for comp in comps:
        if getattr(comp, "comp_type", None) == "Script" and getattr(comp, "script", "").strip():
            lines.append(f"  Script '{comp.name}' source:")
            lines.append(_indent(_truncate(comp.script, max_script_lines)))
    return "\n".join(lines)


def describe_world_script(ws, max_script_lines=200):
    """Short description of a standalone (world) script."""
    return (f"World script '{ws.name}' source:\n"
            + _indent(_truncate(getattr(ws, "script", ""), max_script_lines)))


def describe_selection(selected, max_script_lines=200):
    """Description of the currently selected object, or None when nothing
    is selected."""
    if selected is None:
        return None
    try:
        return describe_object(selected, max_script_lines=max_script_lines)
    except Exception:
        return f"Object '{getattr(selected, 'name', '?')}' (unavailable details)"


def _script_source(world, obj_name, comp_name):
    """Resolve the exact source text of a script named by a console
    jump_target tuple (obj_name, comp_name_or_None, line_no). Returns None
    when the object/script no longer exists."""
    try:
        if world is None:
            return None
        if obj_name == "__world__":
            ws = next((w for w in getattr(world, "world_scripts", None) or []
                       if getattr(w, "name", None) == comp_name), None)
            return getattr(ws, "script", None) if ws is not None else None
        obj = next((o for o in getattr(world, "objects", None) or []
                    if getattr(o, "name", None) == obj_name), None)
        if obj is None:
            return None
        if comp_name:
            comp = obj.components.get(comp_name) if hasattr(obj, "components") else None
            return getattr(comp, "script", None) if comp is not None else None
        return getattr(obj, "script", None)
    except Exception:
        return None


_ERR_MARKER = re.compile(r"\(<([^>]*)>, line (\d+)\)")


def _parse_error_marker(text):
    """Python's SyntaxError text embeds the compile filename + line, e.g.
    ``invalid syntax (<Player/Script>, line 3)``. The engine compiles with
    ``<Name>``, ``<Name/Component>`` or ``<World:Name>`` code names, so we can
    turn that back into a jump-target tuple — or None if no match."""
    m = _ERR_MARKER.search(text or "")
    if not m:
        return None
    src, line = m.group(1).strip(), int(m.group(2))
    if src.startswith("World:"):
        return "__world__", src[len("World:"):], line
    if "/" in src:
        obj_name, comp_name = src.rsplit("/", 1)
        return obj_name, comp_name, line
    return src, None, line


def resolve_failing_scripts(console, world, max_scripts=3):
    """Walk the console for error rows that carry a jump target (the engine
    tags every script RuntimeError with where it came from) and resolve each
    one to the exact failing script's source. Returns a list of
    {name, error, line, source} dicts, de-duplicated per script.

    Rows without a jump target (e.g. compile/SyntaxError rows, which don't
    reach the runtime tracer) fall back to parsing the ``(<Name>, line N)``
    marker from the message text."""
    messages = getattr(console, "messages", None) or []
    seen = set()
    out = []
    for entry in messages:
        try:
            text, level, jump_target = entry[0], entry[1], entry[2]
        except Exception:
            continue
        if level != "error":
            continue
        jump = jump_target
        if not jump or jump[2] is None:
            jump = _parse_error_marker(text)
        if not jump or jump[2] is None:
            continue
        obj_name, comp_name, line_no = jump
        source = _script_source(world, obj_name, comp_name)
        if source is None:
            continue
        key = (obj_name, comp_name)
        if key in seen:
            continue
        seen.add(key)
        out.append({
            "name": f"{obj_name}/{comp_name}" if comp_name else obj_name,
            "error": text,
            "line": line_no,
            "source": source,
        })
        if len(out) >= max_scripts:
            break
    return out


def format_failing_script(fs, max_script_lines=200):
    """Human-format one resolved failing script: its error text plus the
    source with line numbers right-aligned so the AI (and the user) can see
    the exact statement that threw."""
    src_lines = (fs.get("source") or "").splitlines()
    numbered = [f"    {i:>4}  {ln}" for i, ln in enumerate(src_lines, 1)]
    if len(numbered) > max_script_lines:
        numbered = numbered[:max_script_lines]
        numbered.append(f"    ... ({len(src_lines) - max_script_lines} more lines)")
    return (
        f"Script '{fs['name']}' raised an error at line {fs['line']}:\n"
        f"    error: {fs['error']}\n"
        + "\n".join(numbered))


def console_transcript(console, max_lines=40):
    """Render the tail of the console as ``[level] text`` lines, most recent
    last. Errors keep their 'error' tag so the model can spot them."""
    messages = getattr(console, "messages", None) or []
    tail = messages[-max_lines:] if max_lines else messages
    out = []
    for entry in tail:
        try:
            text, level = entry[0], entry[1]
        except Exception:
            out.append(str(entry))
            continue
        tag = level if level in ("error", "warn", "info") else "info"
        out.append(f"[{tag}] {text}")
    return "\n".join(out)


def scene_summary(world, max_names=60):
    """One-line overview of the scene: counts plus a bounded object list."""
    if world is None:
        return "(no world)"
    objs = getattr(world, "objects", None) or []
    scripts = len(getattr(world, "world_scripts", None) or [])
    counts = {}
    for o in objs:
        counts[getattr(o, "object_type", "?")] = counts.get(getattr(o, "object_type", "?"), 0) + 1
    count_str = ", ".join(f"{n}x {t}" for t, n in sorted(counts.items()))
    names = ", ".join(getattr(o, "name", "?") for o in objs[:max_names])
    if len(objs) > max_names:
        names += f", ... (+{len(objs) - max_names} more)"
    lines = [f"Scene: {len(objs)} object(s) ({count_str}); "
             f"{scripts} world script(s)."]
    if names:
        lines.append("Objects: " + names)
    return "\n".join(lines)


def build_context(question, world=None, console=None, selected=None,
                  max_console=40, max_script_lines=200):
    """Assemble the full text context handed to the AI for one question.

    Sections that are empty are omitted entirely so the prompt stays tight.
    """
    parts = []
    if world is not None:
        parts.append("=== SCENE ===\n" + scene_summary(world))

    sel = describe_selection(selected, max_script_lines=max_script_lines)
    if sel:
        parts.append("=== SELECTED OBJECT ===\n" + sel)

    mentions = find_mentions(question, world)
    if mentions:
        blocks = []
        for kind, ent in mentions:
            if kind == "world_script":
                blocks.append(describe_world_script(ent, max_script_lines))
            else:
                blocks.append(describe_object(ent, max_script_lines=max_script_lines))
        parts.append("=== MENTIONED (via @) ===\n" + "\n\n".join(blocks))

    # Failing scripts come right before the raw console tail: the AI gets the
    # exact source + line that threw, plus the surrounding log for context.
    failing = resolve_failing_scripts(console, world)
    if failing:
        blocks = [format_failing_script(fs, max_script_lines=max_script_lines)
                  for fs in failing]
        parts.append("=== FAILING SCRIPT(S) (from console errors) ===\n"
                     + "\n\n".join(blocks))

    transcript = console_transcript(console, max_console)
    if transcript.strip():
        parts.append("=== OUTPUT CONSOLE (most recent last) ===\n" + transcript)

    return "\n\n".join(parts).strip()
