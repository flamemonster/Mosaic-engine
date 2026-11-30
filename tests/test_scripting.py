"""Tests for scripting.py — the sandboxed script runtime."""

import pytest

from scripting import (ScriptRunner, _safe_builtins, extract_prop_declarations,
                       WorldScriptInstance)
from scripting import ObjectProxy


def _make_runner(world):
    logs = []
    runner = ScriptRunner(lambda *a, **k: logs.append(a))
    runner.start(world)
    return runner, logs


def _add_scripted_part(world, script, name=None):
    from objects import Part
    p = Part(x=0, y=0)
    if name:
        p.name = name
    world.objects.append(p)
    p.script = script
    return p


# ─── Sandbox / builtins ───────────────────────────────────────────────────────

def test_safe_builtins_blocks_dangerous_names():
    blocked = {"__import__", "open", "eval", "exec", "compile", "input",
               "breakpoint", "globals", "locals", "exit"}
    safe = _safe_builtins()
    for name in blocked:
        assert name not in safe


def test_script_cannot_use_open(world):
    _add_scripted_part(world, "def on_start():\n    open('x')\n")
    runner, logs = _make_runner(world)
    insts = [i for i in runner._instances if i._obj.object_type == "Part"]
    inst = insts[0]
    assert not inst._valid
    # A runtime NameError is logged (and disables the script) rather than
    # setting inst._error (which is for compile-time errors only).
    assert any("open" in str(a) for a in logs)


def test_script_cannot_import(world):
    _add_scripted_part(world, "def on_start():\n    __import__('os')\n")
    runner, _ = _make_runner(world)
    inst = next(i for i in runner._instances if i._obj.object_type == "Part")
    assert not inst._valid


def test_script_runtime_error_disables_instance(world):
    p = _add_scripted_part(world, "def on_update(dt):\n    raise ValueError('boom')\n")
    runner, _ = _make_runner(world)
    inst = runner.get_instance(p)
    assert inst._valid
    inst.update(1 / 60)
    assert not inst._valid


def test_spawn_bad_template_logs_caller_script_and_line(world):
    """A spawn() failure must carry a jump_target pointing at the exact
    script + line that called it, so the Console can jump there and the AI
    Assistant can resolve the real failing script instead of guessing."""
    import builtins as _bt
    p = _add_scripted_part(world, (
        "def on_update(dt):\n"
        "    spawn('Nope', 0, 0)\n"
    ), name="Spawner")
    logs = []
    runner = ScriptRunner(lambda *a, **k: logs.append((a, k)))
    _bt._engine_world = world
    _bt._engine_scripts = runner
    try:
        runner.start(world)
        runner.get_instance(p).update(1 / 60)
    finally:
        _bt._engine_world = None
        _bt._engine_scripts = None

    spawn_logs = [kw for a, kw in logs if a and "spawn" in str(a[0])]
    assert spawn_logs, logs
    jump_target = spawn_logs[0].get("jump_target")
    assert jump_target is not None
    obj_name, comp_name, line = jump_target
    assert obj_name == "Spawner"
    assert comp_name is None
    assert line == 2


# ─── Lifecycle & proxies ──────────────────────────────────────────────────────

def test_on_start_and_on_update(world):
    p = _add_scripted_part(world, (
        "def on_start():\n"
        "    self.x = 99\n"
        "def on_update(dt):\n"
        "    self.y = self.y + dt * 100\n"
    ))
    runner, _ = _make_runner(world)
    inst = runner.get_instance(p)
    assert inst._valid
    assert p.x == 99
    y0 = p.y
    inst.update(0.5)
    assert p.y == pytest.approx(y0 + 50)


def test_module_state_persists(world):
    p = _add_scripted_part(world, (
        "COUNT = 0\n"
        "def on_update(dt):\n"
        "    global COUNT\n"
        "    COUNT += 1\n"
    ))
    runner, _ = _make_runner(world)
    inst = runner.get_instance(p)
    for _ in range(3):
        inst.update(1 / 60)
    assert inst._globals["COUNT"] == 3


def test_script_cannot_write_unknown_attribute(world):
    _add_scripted_part(world, "def on_start():\n    self.hacked = True\n")
    runner, logs = _make_runner(world)
    inst = next(i for i in runner._instances if i._obj.object_type == "Part")
    assert not inst._valid
    assert any("cannot write attribute" in str(a[0]) for a in logs)


def test_world_proxy_find_and_restricted_access(world):
    from objects import Part
    p = Part(name="Hero", x=5, y=6)
    world.objects.append(p)
    runner, _ = _make_runner(world)
    proxy = runner._world_proxy.find("Hero")
    assert isinstance(proxy, ObjectProxy)
    assert proxy.x == 5
    proxy.x = 77
    assert p.x == 77
    with pytest.raises(AttributeError):
        proxy.this_does_not_exist


# ─── prop() declarations ──────────────────────────────────────────────────────

def test_prop_registers_on_object(world):
    p = _add_scripted_part(world, (
        "def on_start():\n"
        "    hp = prop('hp', 100, 'int', 'Health')\n"
    ))   # noqa: E501
    runner, _ = _make_runner(world)
    assert "hp" in p.props
    assert p.props["hp"]["value"] == 100
    assert p.props["hp"]["type"] == "int"
    assert p.props["hp"]["label"] == "Health"

    # Second run keeps the (possibly edited) value.
    p.props["hp"]["value"] = 42
    _make_runner(world)
    assert p.props["hp"]["value"] == 42


def test_prop_auto_type_hint(world):
    p = _add_scripted_part(world, (
        "def on_start():\n"
        "    prop('speed', 5.5)\n"
        "    prop('on', True)\n"
        "    prop('tint', (255, 0, 0))\n"
    ))
    _make_runner(world)
    assert p.props["speed"]["type"] == "float"
    assert p.props["on"]["type"] == "bool"
    assert p.props["tint"]["type"] == "color"


def test_extract_prop_declarations_static_scan():
    script = (
        "def on_start():\n"
        "    prop('hp', 100, 'int', 'Health')\n"
        "    prop('computed', some_var)\n"
    )
    props = extract_prop_declarations(script)
    assert "hp" in props
    assert props["hp"]["value"] == 100
    assert "computed" not in props


# ─── emit() events ────────────────────────────────────────────────────────────

def test_emit_reaches_all_handlers(world):
    receiver = _add_scripted_part(world, (
        "def on_start():\n"
        "    prop('got', [], 'str', 'Events')\n"
        "def on_score(chg):\n"
        "    self.props['got'].append(chg)\n"
    ), name="Receiver")
    _add_scripted_part(world, "def on_update(dt):\n    pass\n", name="Nolistener")
    runner, _ = _make_runner(world)
    runner.call_fn("on_score", 10)
    runner.call_fn("on_score", 5)
    assert receiver.props["got"]["value"] == [10, 5]


# ─── Hot reload ───────────────────────────────────────────────────────────────

def test_hot_reload_replaces_successful_compile(world):
    p = _add_scripted_part(world, "def on_update(dt):\n    pass\n")
    runner, _ = _make_runner(world)
    inst = runner.get_instance(p)
    assert inst._valid and inst._globals.get("MARKER", None) is None

    p.script = "MARKER = 42\ndef on_update(dt):\n    pass\n"
    runner.reload_changed_scripts()
    new_inst = runner.get_instance(p)
    assert new_inst is not inst
    assert new_inst._globals["MARKER"] == 42


def test_hot_reload_keeps_last_good_on_failure(world):
    p = _add_scripted_part(world, "def on_update(dt):\n    pass\n")
    runner, _ = _make_runner(world)

    p.script = (  # deliberately broken — reload must NOT install it
        "def on_update(dt):\n"
        "    pass\n"
        "THIS IS NOT VALID PYTHON\n"
    )
    runner.reload_changed_scripts()
    inst = runner.get_instance(p)
    assert inst._valid   # still the good version


# ─── World scripts ────────────────────────────────────────────────────────────

def test_world_script_runs_and_props_on_world(world):
    ws = world.add_world_script(name="Manager")
    ws.script = (
        "def on_start():\n"
        "    prop('score', 0, 'int', 'Score')\n"
        "def on_add():\n"
        "    self.props['score'] += 5\n"
    )
    runner, _ = _make_runner(world)
    assert world.props["score"]["value"] == 0
    runner.call_fn("on_add")
    runner.call_fn("on_add")
    assert world.props["score"]["value"] == 10


# ─── ScriptRunner lifecycle ───────────────────────────────────────────────────

def test_stop_clears_instances(world):
    _add_scripted_part(world, "def on_update(dt):\n    pass\n")
    runner, _ = _make_runner(world)
    assert len(runner._instances) >= 1
    runner.stop()
    assert runner._instances == []


def test_destroy_removes_instances(world):
    p = _add_scripted_part(world, "def on_update(dt):\n    pass\n", name="Doomed")
    runner, _ = _make_runner(world)
    assert runner.get_instance(p) is not None
    runner.stop_for_object(p)
    assert runner.get_instance(p) is None