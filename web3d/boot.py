"""
Boot block — runs LAST in the shared namespace (after engine, scripting,
input_actions and game). Creates the Engine on top of the JS bridge,
installs the demo world, starts every object script and the camera script.

build.py embeds this file into index.html; selfcheck.py executes it too so
the local harness and the browser run byte-for-byte the same boot path.
"""

import sys as _sys
import types as _types

# Register the shared namespace as the "engine" module so lazy imports such
# as `from engine import PhysicsBody` keep working inside Pyodide.
if "engine" not in _sys.modules and "Engine" in globals():
    _m = _types.ModuleType("engine")
    _m.__dict__.update(globals())
    _sys.modules["engine"] = _m


def engine_boot():
    """Create + start the engine. `BRIDGE` is injected by the page (a JS
    module registered via pyodide.registerJsModule, or a stub for tests)."""
    global ENGINE
    eng = Engine(BRIDGE)
    eng.input.actions = ACTIONS
    build(eng)
    eng.start_scripts()
    eng._start_object_scripts(eng.world.camera)
    ENGINE = eng
    return eng


def selfcheck_start():
    """Wrapper used by web3d/selfcheck.py so tests share the same path."""
    eng = engine_boot()
    return {"engine": eng, "frame": engine_frame}