"""
game_state.py — Shared in-memory state, readable/writable from every script.

A custom property (prop()) belongs to ONE object. This is a single shared
blackboard that every object's script can read and write — perfect for
things like a running score, wave number, or a game-over flag that lots of
different objects need to see, without wiring up emit()/on_event() for
every single read.

This is NOT the same as `save`:
  - `save`  writes to disk and survives between Play sessions / a compiled
            build — use it for high scores, unlocked levels, settings.
  - `game`  lives only in memory and resets every time you press Play (it
            DOES survive a world.load_scene() scene switch within the same
            Play session) — use it for anything that's only relevant to
            the current run, and that changes often (writing to disk on
            every frame would be wasteful).

Usage from any script — no setup required, just start using it:
    game.set("score", 0)
    game.increment("score", 10)
    score = game.get("score", 0)

    game.set("wave", 1)
    if game.get("game_over", False):
        ...
"""


class GameState:
    def __init__(self):
        self._data = {}

    def get(self, key, default=None):
        return self._data.get(key, default)

    def set(self, key, value):
        self._data[key] = value

    def increment(self, key, amount=1):
        """Add amount to key (creating it at 0 first if it doesn't exist
        yet). Returns the new value."""
        val = self._data.get(key, 0)
        try:
            val = val + amount
        except TypeError:
            val = amount
        self._data[key] = val
        return val

    def has(self, key):
        return key in self._data

    def delete(self, key):
        self._data.pop(key, None)

    def clear(self):
        self._data = {}

    def keys(self):
        return list(self._data.keys())