"""
asset_favorites.py — Favorites for the Asset Library (star any asset,
across images/audio/fonts/animations/prefabs/scripts, for quick access
via the Favorites tab).

Persisted to assets/favorites.json. Keys are "category:name" strings
(e.g. "image:assets/bg.png", "script:enemy_ai") so the same base name
can't collide across categories.
"""

import os
import json


FAVORITES_FILE = os.path.join("assets", "favorites.json")


class FavoritesManager:
    def __init__(self, path=None):
        self.path = path or FAVORITES_FILE
        self._items = set()
        self._load()

    def _key(self, category, name):
        return f"{category}:{self._norm_name(name)}"

    @staticmethod
    def _norm_name(name):
        # Asset paths use "/" everywhere else in the engine; normalise the
        # separator so the same file can't be favourited twice on Windows
        # (the registry hands out os.path.normpath paths).
        return str(name).replace("\\", "/")

    def _norm_key(self, key):
        if ":" not in key:
            return key
        category, name = key.split(":", 1)
        return self._key(category, name)

    def _load(self):
        if os.path.exists(self.path):
            try:
                with open(self.path) as f:
                    self._items = {self._norm_key(k) for k in json.load(f)}
            except Exception:
                self._items = set()

    def _save(self):
        try:
            os.makedirs(os.path.dirname(self.path) or ".", exist_ok=True)
            with open(self.path, "w") as f:
                json.dump(sorted(self._items), f, indent=2)
        except Exception as e:
            print(f"[FavoritesManager] save failed: {e}")

    def is_favorite(self, category, name):
        return self._key(category, name) in self._items

    def toggle(self, category, name):
        k = self._key(category, name)
        if k in self._items:
            self._items.discard(k)
        else:
            self._items.add(k)
        self._save()
        return k in self._items

    def list_favorites(self):
        """Returns list of (category, name) tuples."""
        out = []
        for k in self._items:
            if ":" in k:
                cat, name = k.split(":", 1)
                out.append((cat, name))
        return sorted(out)
