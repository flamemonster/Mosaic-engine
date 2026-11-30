"""Tests for procedural.py + its injection into the script sandbox as
math.noise / math.fbm / math.ridged."""

import pytest

import procedural
from scripting import ScriptRunner, _MATH_NS


def test_noise_deterministic():
    a = procedural.value_noise(12.34, 56.78)
    b = procedural.value_noise(12.34, 56.78)
    assert a == b


def test_noise_lattice_stable():
    """Integer lattice points are exact hash values — independent of any
    interpolation, so chunked generation always agrees at seams."""
    a = procedural.value_noise(3.0, 7.0, seed=42)
    b = procedural.value_noise(3.0, 7.0, seed=42)
    assert a == b
    assert 0.0 <= a <= 1.0


def test_noise_range_and_seed_effect():
    for x, y in [(0.5, 0.5), (-3.2, 8.9), (100.0, -100.0), (0.0, 0.0)]:
        v = procedural.value_noise(x, y)
        assert 0.0 <= v <= 1.0


def test_noise_seed_changes_field():
    assert procedural.value_noise(0.5, 0.5, seed=1) != \
        procedural.value_noise(0.5, 0.5, seed=2)


def test_fbm_range_and_bounded():
    for i in range(20):
        v = procedural.fbm(i * 0.37, i * -0.91)
        assert 0.0 <= v <= 1.0


def test_ridged_range():
    for i in range(20):
        v = procedural.ridged(i * 0.53, i * 0.17)
        assert 0.0 <= v <= 1.0


def test_math_namespace_has_stdlib_plus_noise():
    # Stdlib math passthrough
    assert _MATH_NS.sqrt(16) == 4.0
    assert _MATH_NS.pi == pytest.approx(3.14159, abs=0.001)
    assert _MATH_NS.floor(2.7) == 2
    # Procedural additions
    assert callable(_MATH_NS.noise)
    assert callable(_MATH_NS.fbm)
    assert callable(_MATH_NS.ridged)


def test_script_receives_math_namespace(world):
    from objects import Part
    p = Part(x=0, y=0)
    p.script = (
        "def on_start():\n"
        "    v = math.noise(1.5, 2.5)\n"
        "    game.set('n', v)\n"
        "    game.set('f', math.fbm(1.5, 2.5))\n"
        "    game.set('r', math.ridged(1.5, 2.5))\n"
    )
    world.objects.append(p)
    import builtins
    from game_state import GameState
    old = getattr(builtins, "_engine_game", None)
    builtins._engine_game = GameState()
    try:
        runner = ScriptRunner(lambda *a, **k: None)
        runner.start(world)
        inst = runner.get_instance(p)
        assert inst._valid
        n = builtins._engine_game.get("n")
        f = builtins._engine_game.get("f")
        r = builtins._engine_game.get("r")
        assert n is not None and 0.0 <= n <= 1.0
        assert f is not None and 0.0 <= f <= 1.0
        assert r is not None and 0.0 <= r <= 1.0
    finally:
        builtins._engine_game = old


def test_script_noise_matches_python_call(world):
    """The namespace function IS procedural.value_noise — no wrapper
    drift."""
    from objects import Part
    p = Part(x=0, y=0)
    p.script = (
        "def on_start():\n"
        "    game.set('v', math.noise(4.25, -8.5, 99, 7))\n"
    )
    world.objects.append(p)
    import builtins
    from game_state import GameState
    old = getattr(builtins, "_engine_game", None)
    builtins._engine_game = GameState()
    try:
        runner = ScriptRunner(lambda *a, **k: None)
        runner.start(world)
        assert runner.get_instance(p)._valid
        assert builtins._engine_game.get("v") == \
            procedural.value_noise(4.25, -8.5, 99, 7)
    finally:
        builtins._engine_game = old
