"""
web3d — default input action bindings.

Each action maps to one or more bindings; an action is "pressed" if any
binding reports true. InputProxy evaluates these live against the key set
the JS side sends each frame.

Binding shapes:
    {"type": "key",  "key": "w"}                     keyboard key (JS KeyboardEvent.key)
    {"type": "mouse","button": 0}                    mouse button held
    {"type": "axis", "action": "move_forward", "positive": true}   digital axis alias
    {"type": "gamepad", "name": "a"}                 (reserved)
"""

ACTIONS = {
    "move_forward":  [{"type": "key", "key": "w"}, {"type": "key", "key": "arrowup"}],
    "move_back":     [{"type": "key", "key": "s"}, {"type": "key", "key": "arrowdown"}],
    "move_left":     [{"type": "key", "key": "a"}, {"type": "key", "key": "arrowleft"}],
    "move_right":    [{"type": "key", "key": "d"}, {"type": "key", "key": "arrowright"}],
    "jump":          [{"type": "key", "key": " "}],
    "sprint":        [{"type": "key", "key": "shift"}],
    "pause":         [{"type": "key", "key": "escape"}],
}