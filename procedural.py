"""Procedural generation helpers exposed to sandboxed scripts as
``math.noise`` / ``math.fbm`` / ``math.ridged``.

Scripts cannot ``import`` (the sandbox has no ``__import__``), so all
procedural generation must arrive through the injected ``math``
namespace. These are the same deterministic integer-hash value-noise
functions the engine's open-world demo games are built on: identical
inputs always produce identical outputs, and integer lattice points are
stable regardless of evaluation order — which is what makes chunked
terrain generation seamless.

Pure Python, no pygame dependency — safe to import from anywhere.
"""

import math as _math

DEFAULT_SEED = 1337


def _hash01(ix, iy, seed, salt=0):
    n = (ix * 374761393 + iy * 668265263 + seed * 2654435761 + salt * 40503) & 0xFFFFFFFF
    n ^= (n >> 13)
    n = (n * 1274126177) & 0xFFFFFFFF
    n ^= (n >> 16)
    return n / 4294967295.0


def _fade(t):
    return t * t * (3.0 - 2.0 * t)


def _lerp(a, b, t):
    return a + (b - a) * t


def value_noise(x, y, seed=DEFAULT_SEED, salt=0):
    """Smooth value noise in [0, 1]. ``seed``/``salt`` shift the field."""
    x0 = _math.floor(x)
    y0 = _math.floor(y)
    fx = _fade(x - x0)
    fy = _fade(y - y0)
    a = _hash01(x0, y0, seed, salt)
    b = _hash01(x0 + 1, y0, seed, salt)
    c = _hash01(x0, y0 + 1, seed, salt)
    d = _hash01(x0 + 1, y0 + 1, seed, salt)
    return _lerp(_lerp(a, b, fx), _lerp(c, d, fx), fy)


def fbm(x, y, seed=DEFAULT_SEED, salt=0, octaves=4, lac=2.0, gain=0.5):
    """Fractal Brownian motion (layered value noise) in [0, 1]."""
    amp = 1.0
    freq = 1.0
    total = 0.0
    norm = 0.0
    for i in range(int(octaves)):
        total += amp * value_noise(x * freq, y * freq, seed, salt + i * 101)
        norm += amp
        amp *= gain
        freq *= lac
    return total / norm if norm else 0.0


def ridged(x, y, seed=DEFAULT_SEED, salt=0, octaves=3):
    """Ridged multifractal noise in [0, 1] — sharp creases, good for
    mountain ranges."""
    amp = 1.0
    freq = 1.0
    total = 0.0
    norm = 0.0
    for i in range(int(octaves)):
        n = value_noise(x * freq, y * freq, seed, salt + i * 57)
        n = 1.0 - abs(n * 2.0 - 1.0)
        total += amp * n * n
        norm += amp
        amp *= 0.5
        freq *= 2.0
    return total / norm if norm else 0.0
