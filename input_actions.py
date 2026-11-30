"""
input_actions.py — Input Action Manager backend.

Lets a game define named ACTIONS ("jump", "fire", "move_left") instead of
scripts checking raw keys directly — the action can be rebound (by the
player, or by you while building the game) without touching any script
code, and can respond to MULTIPLE physical inputs at once (e.g. "jump" on
both Space and a gamepad button).

A binding is a small dict describing one physical input:
    {"type": "key",           "key": "space"}
    {"type": "mouse_button",  "button": 1}                      # 1/2/3
    {"type": "gamepad_button","button": 0, "index": 0}          # index = controller #
    {"type": "gamepad_axis",  "axis": 0, "direction": 1,
     "threshold": 0.5, "index": 0}   # direction: +1 or -1, threshold 0-1

Actions live inside PROFILES — named, complete sets of action->bindings
(e.g. "Default", "Left-Handed", "Gamepad Only"). Exactly one profile is
"active" at a time; input.action(name) always checks the active profile.
Swapping profiles (e.g. when a controller connects) is instant and
doesn't require restarting Play.

Persisted to input_actions.json at the project root — loaded once by the
Studio (engine.py) and the standalone Launcher (launcher.py) alike, so
actions work identically in both.
"""

import os
import json


ACTIONS_FILE = "input_actions.json"

BINDING_TYPES = ("key", "mouse_button", "gamepad_button", "gamepad_axis")


def _default_profiles():
    return {"Default": {}}


class InputActionMap:

    def __init__(self):
        self.profiles = _default_profiles()   # profile_name -> {action_name: [binding, ...]}
        self.active_profile = "Default"

    # ── Profiles ─────────────────────────────────────────────────────────────

    def add_profile(self, name, copy_from=None):
        name = (name or "").strip()
        if not name or name in self.profiles:
            return False
        if copy_from and copy_from in self.profiles:
            import copy as _copy
            self.profiles[name] = _copy.deepcopy(self.profiles[copy_from])
        else:
            self.profiles[name] = {}
        return True

    def remove_profile(self, name):
        if name in self.profiles and len(self.profiles) > 1:
            del self.profiles[name]
            if self.active_profile == name:
                self.active_profile = next(iter(self.profiles))
            return True
        return False

    def rename_profile(self, old_name, new_name):
        new_name = (new_name or "").strip()
        if not new_name or old_name not in self.profiles or new_name in self.profiles:
            return False
        self.profiles[new_name] = self.profiles.pop(old_name)
        if self.active_profile == old_name:
            self.active_profile = new_name
        return True

    def set_active_profile(self, name):
        if name in self.profiles:
            self.active_profile = name
            return True
        return False

    def active_bindings(self):
        """The {action_name: [binding, ...]} dict for the active profile."""
        return self.profiles.setdefault(self.active_profile, {})

    # ── Actions ──────────────────────────────────────────────────────────────

    def list_actions(self, profile=None):
        p = self.profiles.get(profile or self.active_profile, {})
        return sorted(p.keys())

    def add_action(self, name, profile=None):
        name = (name or "").strip()
        if not name:
            return False
        p = self.profiles.setdefault(profile or self.active_profile, {})
        if name in p:
            return False
        p[name] = []
        return True

    def remove_action(self, name, profile=None):
        p = self.profiles.get(profile or self.active_profile, {})
        if name in p:
            del p[name]
            return True
        return False

    def rename_action(self, old_name, new_name, profile=None):
        new_name = (new_name or "").strip()
        p = self.profiles.get(profile or self.active_profile, {})
        if not new_name or old_name not in p or new_name in p:
            return False
        p[new_name] = p.pop(old_name)
        return True

    # ── Bindings ─────────────────────────────────────────────────────────────

    def add_binding(self, action, binding, profile=None):
        p = self.profiles.setdefault(profile or self.active_profile, {})
        bindings = p.setdefault(action, [])
        if binding not in bindings:
            bindings.append(binding)
        return True

    def remove_binding(self, action, index, profile=None):
        p = self.profiles.get(profile or self.active_profile, {})
        bindings = p.get(action)
        if bindings is not None and 0 <= index < len(bindings):
            bindings.pop(index)
            return True
        return False

    def bindings_for(self, action, profile=None):
        p = self.profiles.get(profile or self.active_profile, {})
        return p.get(action, [])

    @staticmethod
    def describe_binding(binding):
        """Human-readable label for a binding, e.g. 'Space', 'Mouse 1',
        'Gamepad 0 Btn 2', 'Gamepad 0 Axis 0 +'."""
        t = binding.get("type")
        if t == "key":
            return binding.get("key", "?").capitalize()
        if t == "mouse_button":
            names = {1: "Left Click", 2: "Middle Click", 3: "Right Click"}
            return f"Mouse {names.get(binding.get('button', 1), binding.get('button'))}"
        if t == "gamepad_button":
            return f"Gamepad {binding.get('index', 0)} Btn {binding.get('button', 0)}"
        if t == "gamepad_axis":
            sign = "+" if binding.get("direction", 1) > 0 else "-"
            return f"Gamepad {binding.get('index', 0)} Axis {binding.get('axis', 0)} {sign}"
        return "?"

    # ── Persistence ──────────────────────────────────────────────────────────

    def to_dict(self):
        return {"profiles": self.profiles, "active_profile": self.active_profile}

    @classmethod
    def from_dict(cls, data):
        m = cls()
        profiles = data.get("profiles")
        if profiles:
            m.profiles = profiles
        active = data.get("active_profile")
        if active and active in m.profiles:
            m.active_profile = active
        elif m.profiles:
            m.active_profile = next(iter(m.profiles))
        return m

    def save(self, path=None):
        path = path or ACTIONS_FILE
        try:
            with open(path, "w") as f:
                json.dump(self.to_dict(), f, indent=2)
            return True
        except Exception as e:
            print(f"[InputActionMap] save failed: {e}")
            return False

    def load(self, path=None):
        path = path or ACTIONS_FILE
        if not os.path.exists(path):
            return False
        try:
            with open(path) as f:
                data = json.load(f)
            loaded = InputActionMap.from_dict(data)
            self.profiles = loaded.profiles
            self.active_profile = loaded.active_profile
            return True
        except Exception as e:
            print(f"[InputActionMap] load failed: {e}")
            return False
