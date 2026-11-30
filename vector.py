"""
vector.py — Lightweight 2D vector for scripts.

Usage from scripts:
    d = Vector2(self.x, self.y) - Vector2(target.x, target.y)
    if d.length() < 50:
        ...
    dir = d.normalized()
    self.x += dir.x * SPEED * dt
    self.y += dir.y * SPEED * dt

    # Handy helpers
    Vector2.zero, Vector2.one, Vector2.up, Vector2.down, Vector2.left, Vector2.right
    a.lerp(b, 0.1)          # move 10% of the way from a to b
    a.distance_to(b)
    a.dot(b)
    a.angle()               # radians
"""

import math
from typing import Any, ClassVar, Iterator, List, Self, Union


class Vector2:
    __slots__ = ("x", "y")

    x: float
    y: float

    def __init__(self, x: float = 0.0, y: float = 0.0) -> None:
        self.x = float(x)
        self.y = float(y)

    # ── Operators ────────────────────────────────────────────────────────────
    def __add__(self, o: Self) -> "Vector2": return Vector2(self.x + o.x, self.y + o.y)
    def __sub__(self, o: Self) -> "Vector2": return Vector2(self.x - o.x, self.y - o.y)
    def __mul__(self, s: float) -> "Vector2": return Vector2(self.x * s, self.y * s)
    def __rmul__(self, s: float) -> "Vector2": return Vector2(self.x * s, self.y * s)
    def __truediv__(self, s: float) -> "Vector2": return Vector2(self.x / s, self.y / s)
    def __neg__(self) -> "Vector2": return Vector2(-self.x, -self.y)
    def __eq__(self, o: Any) -> bool:
        return isinstance(o, Vector2) and self.x == o.x and self.y == o.y
    def __iter__(self) -> Iterator[float]:
        yield self.x; yield self.y
    def __repr__(self) -> str:
        return f"Vector2({self.x:.3f}, {self.y:.3f})"

    # ── Methods ──────────────────────────────────────────────────────────────
    def length(self) -> float:
        return math.hypot(self.x, self.y)

    def length_sq(self) -> float:
        return self.x * self.x + self.y * self.y

    def normalized(self) -> "Vector2":
        l = self.length()
        if l == 0:
            return Vector2(0, 0)
        return Vector2(self.x / l, self.y / l)

    def dot(self, o: Self) -> float:
        return self.x * o.x + self.y * o.y

    def distance_to(self, o: Self) -> float:
        return math.hypot(self.x - o.x, self.y - o.y)

    def angle(self) -> float:
        """Angle in radians from +x axis."""
        return math.atan2(self.y, self.x)

    def rotated(self, radians: float) -> "Vector2":
        c, s = math.cos(radians), math.sin(radians)
        return Vector2(self.x * c - self.y * s, self.x * s + self.y * c)

    def lerp(self, other: Self, t: float) -> "Vector2":
        t = max(0.0, min(1.0, t))
        return Vector2(self.x + (other.x - self.x) * t,
                        self.y + (other.y - self.y) * t)

    def copy(self) -> "Vector2":
        return Vector2(self.x, self.y)

    @staticmethod
    def from_angle(radians: float, length: float = 1.0) -> "Vector2":
        return Vector2(math.cos(radians) * length, math.sin(radians) * length)

    zero: ClassVar["Vector2"]
    one: ClassVar["Vector2"]
    up: ClassVar["Vector2"]
    down: ClassVar["Vector2"]
    left: ClassVar["Vector2"]
    right: ClassVar["Vector2"]


Vector2.zero  = Vector2(0, 0)
Vector2.one   = Vector2(1, 1)
Vector2.up    = Vector2(0, -1)
Vector2.down  = Vector2(0, 1)
Vector2.left  = Vector2(-1, 0)
Vector2.right = Vector2(1, 0)


def json_safe_default(o: Any) -> Union[List[Any], str]:
    """Fallback for json.dumps(..., default=json_safe_default) /
    json.dump(..., default=json_safe_default).

    Scripts are free to store almost anything as a custom prop's value
    (self.props["dir"] = Vector2(1, 0)) or with save.set(...)/game.set(...)
    — but the undo/snapshot system and save files are JSON, which only
    understands a handful of plain types. Without this, a single Vector2
    (or similar) ending up in a prop value crashes EVERY subsequent
    action that snapshots the world (which is most of them — reordering
    in the Explorer, moving an object, anything pushing undo), making
    the whole editor unusable rather than just that one value being off.

    Known types get a sensible, minimal-loss serialization (a Vector2
    becomes a plain [x, y] list); anything else falls back to being
    listed (if iterable) or stringified, so worst case you lose a
    little fidelity on an unusual value instead of crashing outright.
    """
    if isinstance(o, Vector2):
        return [o.x, o.y]
    try:
        return list(o)
    except TypeError:
        pass
    return str(o)