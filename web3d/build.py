#!/usr/bin/env python3
"""
web3d build script.

Regenerates index.html from the Python sources in web3d/py/ plus the boot
block. The page embeds every Python file as a <script type="text/plain"> so
it works over file:// with no server (Pyodide + three.js still load from a
CDN for the runtime).

NOTE: <script> is a raw-text element — character references (like &lt;) are
NOT decoded and comments are NOT stripped. So the embedded body must stay
byte-for-byte valid Python; only `</script` (which would close the element)
may be neutralised.

Usage:  python build.py        (or:  python -c "from build import combined_source as s; print(len(s))")
"""

import pathlib
from html import escape as _unused  # placeholder reminder (do not rely on it)
__all__ = ["build_html", "combined_source"]

HERE = pathlib.Path(__file__).resolve().parent
PY = HERE / "py"

MODULES = ["engine.py", "scripting.py", "input_actions.py", "game.py"]
LANG = {"engine.py": "Python engine core",
        "scripting.py": "Python scripting runtime",
        "input_actions.py": "Default input actions",
        "game.py": "Demo game (world + object scripts)"}


def _neutralise(body: str) -> str:
    """Only escape what would end/steal the <script> element. `\\/` is a
    no-op inside Python strings/comments, so scripts with such text are
    still valid Python."""
    return body.replace("</script", "<\\/script").replace("<!--", "<\\!--")


def _read_parts():
    for name in MODULES:
        yield name, (PY / name).read_text(encoding="utf-8")
    yield "boot.py", (HERE / "boot.py").read_text(encoding="utf-8")


def combined_source() -> str:
    """The exact text the browser concatenates (textContent of the blocks),
    with the same `# title` headers. Used by both the page and selfcheck."""
    parts = []
    for name, body in _read_parts():
        title = LANG.get(name, "")
        header = f"{name} — {title}" if title else name
        parts.append(f"# {header}\n" + _neutralise(body))
    return "\n\n".join(parts)


def build_html() -> str:
    import datetime
    stamp = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
    blocks = []
    for name, body in _read_parts():
        title = LANG.get(name, "")
        lang = f' data-lang="{title}"' if title else ""
        blocks.append(
            f'    <script type="text/plain" data-src="{name}"{lang}>\n'
            f"# {name} — {title}\n"
            f"{_neutralise(body)}\n"
            f"    </script>")
    template = (HERE / "index.template.html").read_text(encoding="utf-8")
    return template.replace("<!-- PY-BLOCKS -->", "\n".join(blocks)) \
                   .replace("__BUILD__", stamp)


def main():
    (HERE / "index.html").write_text(build_html(), encoding="utf-8")
    n = len(list(_read_parts()))
    print(f"index.html regenerated ({n} embedded Python blocks)")


if __name__ == "__main__":
    main()