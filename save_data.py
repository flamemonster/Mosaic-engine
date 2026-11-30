"""
save_data.py — Simple persistent key/value save system for games.

Games need to remember things across play sessions and across launches of
the compiled game: high scores, unlocked levels, settings, coin totals.
This gives every game a "save" global in scripts, backed by a small,
versioned JSON file on disk — no setup required. Existing plain-dictionary
save files load as version 0 and can be upgraded with migration functions.

Usage from scripts:
    save.set("high_score", 4200)
    best = save.get("high_score", 0)

    save.set("unlocked_levels", [1, 2, 3])
    if 4 in save.get("unlocked_levels", [1]):
        ...

    save.increment("coins", 10)     # coins += 10  (creates at 0 if missing)
    save.has("high_score")          # True/False
    save.delete("temp_flag")
    save.clear()                    # wipe everything in this slot

    save.save()   # flush to disk now (also happens automatically on
                   # every set()/increment()/delete()/clear() call, and
                   # on Stop, so you rarely need to call this manually)

Multiple save "slots" are supported for things like separate save files:
    save.set_slot("player2")
    save.set("high_score", 900)     # written to a different file

When a game's save format changes, use save.migrate(target_version, steps)
to run each required conversion in order before reading the new fields.

Data lives in a "saves/" folder next to the project, one JSON file per
slot (default slot is "default" → saves/default.json). This is separate
from world.json (the level/scene layout) — save data is player progress,
not level design.
"""

import json
import os
import copy
from typing import Any, Dict, List, Optional

from vector import json_safe_default


SAVES_DIR = "saves"
SAVE_FORMAT = "gameengine-save-v1"


class SaveData:

    def __init__(self, saves_dir: Optional[str] = None) -> None:
        self.saves_dir: str = saves_dir or SAVES_DIR
        os.makedirs(self.saves_dir, exist_ok=True)
        self._slot: str = "default"
        self._data: Dict[str, Any] = {}
        self._version: int = 0
        self._load_slot(self._slot)

    # ─── Slot management ────────────────────────────────────────────────────

    def _path(self, slot: str) -> str:
        safe = "".join(c for c in slot if c.isalnum() or c in " _-").strip() or "default"
        return os.path.join(self.saves_dir, safe + ".json")

    def _load_slot(self, slot: str) -> None:
        path = self._path(slot)
        if os.path.exists(path):
            try:
                with open(path, "r") as f:
                    raw = json.load(f)
                if (isinstance(raw, dict) and raw.get("__save_format__") == SAVE_FORMAT
                        and isinstance(raw.get("data"), dict)):
                    self._data = raw["data"]
                    self._version = max(0, int(raw.get("version", 0)))
                else:
                    # Old save files were plain dictionaries. They remain
                    # readable and begin at schema version 0.
                    self._data = raw if isinstance(raw, dict) else {}
                    self._version = 0
            except Exception:
                self._data = {}
                self._version = 0
        else:
            self._data = {}
            self._version = 0

    def set_slot(self, slot: str) -> None:
        """Switch active save slot, loading its data from disk."""
        self._slot = slot or "default"
        self._load_slot(self._slot)

    def current_slot(self) -> str:
        return self._slot

    def list_slots(self) -> List[str]:
        names = []
        for f in os.listdir(self.saves_dir):
            if f.endswith(".json"):
                names.append(f[:-5])
        return sorted(names)

    def get_version(self) -> int:
        """Return the active slot's data schema version (old saves are 0)."""
        return self._version

    def set_version(self, version: int) -> bool:
        """Set the active slot version after the game has updated its data."""
        try:
            version = int(version)
            if version < self._version or version < 0:
                return False
            old_version = self._version
            self._version = version
            if self.save():
                return True
            self._version = old_version
            return False
        except (TypeError, ValueError):
            return False

    def migrate(self, target_version: int, migrations: Dict[int, Any]) -> bool:
        """Upgrade this slot one version at a time.

        `migrations` maps each new version number to a function. Each
        function receives a copy of the save dictionary and may either
        mutate it or return a replacement dictionary. Nothing is committed
        if a migration is missing, errors, or returns a non-dictionary.
        """
        try:
            target_version = int(target_version)
            if target_version < self._version or target_version < 0:
                return False
            if target_version == self._version:
                return True
            data = copy.deepcopy(self._data)
            version = self._version
            while version < target_version:
                next_version = version + 1
                migration = migrations.get(next_version)
                if not callable(migration):
                    return False
                result = migration(data)
                if result is not None:
                    data = result
                if not isinstance(data, dict):
                    return False
                version = next_version

            old_data, old_version = self._data, self._version
            self._data, self._version = data, target_version
            if self.save():
                return True
            self._data, self._version = old_data, old_version
            return False
        except Exception:
            return False

    # ─── Data access ────────────────────────────────────────────────────────

    def get(self, key: str, default: Any = None) -> Any:
        return self._data.get(key, default)

    def has(self, key: str) -> bool:
        return key in self._data

    def set(self, key: str, value: Any) -> None:
        self._data[key] = value
        self.save()

    def increment(self, key: str, amount: int = 1) -> Any:
        val = self._data.get(key, 0)
        try:
            val = val + amount
        except TypeError:
            val = amount
        self._data[key] = val
        self.save()
        return val

    def delete(self, key: str) -> None:
        if key in self._data:
            del self._data[key]
            self.save()

    def clear(self) -> None:
        self._data = {}
        self.save()

    def keys(self) -> List[str]:
        return list(self._data.keys())

    # ─── Persistence ────────────────────────────────────────────────────────

    def save(self) -> bool:
        path = self._path(self._slot)
        temp_path = path + ".tmp"
        try:
            payload = {
                "__save_format__": SAVE_FORMAT,
                "version": self._version,
                "data": self._data,
            }
            with open(temp_path, "w", encoding="utf-8") as f:
                json.dump(payload, f, indent=2, default=json_safe_default)
            os.replace(temp_path, path)
            return True
        except Exception:
            try:
                if os.path.exists(temp_path):
                    os.remove(temp_path)
            except OSError:
                pass
            return False

    def load(self) -> None:
        self._load_slot(self._slot)
