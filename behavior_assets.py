"""Load reusable per-object behavior scripts from ``game_behaviors/``."""

from pathlib import Path


BEHAVIOR_DIR = Path("game_behaviors")
_CACHE = {}


def find_behavior_asset(world, name):
    if world is None:
        return None
    return next((item for item in getattr(world, "behaviors", [])
                 if item.name == str(name or "").strip()), None)


def load_behavior(name, world=None):
    """Return a behavior's Python source, or None if it is missing/invalid.

    Project assets take priority. The file fallback supports projects built
    before behavior scripts were stored inside the project.
    """
    name = str(name or "").strip()
    if not name:
        return None
    if world is not None:
        asset = find_behavior_asset(world, name)
        if asset is not None:
            return asset.script if asset.enabled else ""
    filename = name if name.endswith(".py") else name + ".py"
    if Path(filename).name != filename or filename in (".py", "..py"):
        return None
    root = (Path.cwd() / BEHAVIOR_DIR).resolve()
    path = (root / filename).resolve()
    if path.parent != root:
        return None
    try:
        stat = path.stat()
        cached = _CACHE.get(filename)
        if cached and cached[:2] == (stat.st_mtime_ns, stat.st_size):
            return cached[2]
        source = path.read_text(encoding="utf-8")
        _CACHE[filename] = (stat.st_mtime_ns, stat.st_size, source)
        return source
    except (OSError, UnicodeError):
        return None
