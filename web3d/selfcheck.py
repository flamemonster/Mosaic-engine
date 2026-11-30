"""
web3d — headless self-check. Runs the same code the browser runs (all .py
modules exec'd into one shared namespace) and steps a few frames with a stub
bridge, then asserts the engine produced a sensible snapshot.

Usage:  python web3d/selfcheck.py
"""

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
PY = os.path.join(HERE, "py")


class StubBridge:
    """Stand-in for the browser's js-side enginebridge module."""
    _slot = {}

    def console_log(self, msg): pass

    def audio_play(self, path, volume, loop): pass
    def audio_tone(self, freq, dur, volume, waveform): pass
    def audio_stop_all(self): pass

    def storage_load(self, slot):
        return dict(StubBridge._slot.get(slot, {}))

    def storage_save(self, slot, data):
        StubBridge._slot[slot] = dict(data)

    # SaveState expects .load/.save on the bridge object
    load = storage_load
    save = storage_save

    def net_broadcast(self, event, args): pass
    def net_poll(self): return []


def load_sources():
    # Use the SAME byte stream the browser executes (embedded blocks + boot),
    # so a bad embed (escaping, comment syntax, etc.) fails the self-check.
    from build import combined_source
    return combined_source()


def main():
    ns = {"BRIDGE": StubBridge()}
    code = load_sources()
    exec(compile(code, "<web3d>", "exec"), ns)
    s = ns["selfcheck_start"]()
    eng = s["engine"]

    from collections import Counter
    objs = eng.snapshot()["objects"]
    meshes = Counter(o["mesh"] for o in objs)
    print(f"objects: {len(objs)}  meshes: {dict(meshes)}")

    # no keys, no mouse → step 5 frames (gravity should settle the player)
    for _ in range(5):
        s["frame"]({})

    snap = eng.snapshot()
    print("player y after settle:", next(
        o["y"] for o in snap["objects"] if o["name"] == "Player"))
    print("snapshot keys:", sorted(snap.keys()))
    assert "objects" in snap and "camera" in snap and "hud" in snap
    player = next(o for o in snap["objects"] if o["name"] == "Player")
    assert player["y"] > 1.0, "player should be resting near its floor"
    assert eng.game.has("gems") is False or eng.game.get("gems", 0) >= 0

    # press W: player should move toward -Z
    s["frame"]({"keys": ["w"], "mdx": 0, "mdy": 0})
    snap2 = eng.snapshot()
    p2 = next(o for o in snap2["objects"] if o["name"] == "Player")
    print("player after W:", p2["x"], p2["z"])
    assert abs(p2["z"] - player["z"]) > 0.01 or abs(p2["x"] - player["x"]) > 0.01

    print("SELF-CHECK OK")
    return 0


if __name__ == "__main__":
    sys.exit(main())