"""InputProxy gamepad + key-edge tests.

Coverage: input.pressed()/released() edge triggers for keyboard, and the
new gamepad API — gamepad_hat, gamepad_stick (dead-zone rescaling),
gamepad_button_pressed/released — against a fake joystick.
"""

import pygame


class FakeJoystick:
    """Minimal stand-in for pygame.joystick.Joystick."""
    def __init__(self, buttons, axes, hat=(0, 0)):
        self.buttons = list(buttons)
        self.axes = list(axes)
        self.hat = hat

    def get_button(self, n):
        return self.buttons[n]

    def get_numbuttons(self):
        return len(self.buttons)

    def get_axis(self, n):
        return self.axes[n]

    def get_hat(self, hat_idx):
        return self.hat


def _input(monkeypatch):
    from scripting import InputProxy
    ip = InputProxy()
    # Keyboard state simulated from a `held` set rebuilt fresh every call,
    # so each update()'s snapshot differs frame to frame exactly like real
    # `pygame.key.get_pressed()`.
    held = set()
    monkeypatch.setattr(
        pygame.key, "get_pressed",
        lambda: [k in held for k in range(1024)])
    return ip, held


def test_key_edges_pressed_then_released(monkeypatch):
    ip, held = _input(monkeypatch)

    ip.update()                      # frame 1: nothing held
    assert ip.key("w") is False
    assert ip.pressed("w") is False
    assert ip.released("w") is False

    held.add(pygame.K_w)
    ip.update()                      # frame 2: w goes down
    assert ip.key("w") is True
    assert ip.pressed("w") is True
    assert ip.released("w") is False

    ip.update()                      # frame 3: still held
    assert ip.key("w") is True
    assert ip.pressed("w") is False
    assert ip.released("w") is False

    held.clear()
    ip.update()                      # frame 4: w released
    assert ip.key("w") is False
    assert ip.pressed("w") is False
    assert ip.released("w") is True


def test_key_edges_friendly_names(monkeypatch):
    ip, held = _input(monkeypatch)
    ip.update()
    held.add(pygame.K_SPACE)
    ip.update()
    assert ip.pressed("space") is True
    assert ip.pressed("spacebar") is False   # unknown name is just False


def test_unknown_key_edge_is_false(monkeypatch):
    ip, _held = _input(monkeypatch)
    ip.update()
    assert ip.pressed("not_a_key") is False
    assert ip.released("not_a_key") is False


def test_gamepad_hat_reads_dpad():
    from scripting import InputProxy
    ip = InputProxy()
    ip._joysticks = {0: FakeJoystick([0] * 8, [0.0, 0.0], hat=(0, -1))}
    ip._ensure_joysticks = lambda: None
    assert ip.gamepad_hat(0) == (0, -1)
    assert ip.gamepad_hat(1) == (0, 0)   # no second controller

    ip._joysticks[0].hat = (1, 0)
    assert ip.gamepad_hat(0) == (1, 0)


def test_gamepad_stick_dead_zone():
    from scripting import InputProxy
    fake = FakeJoystick([0] * 8, [-0.5, 0.6, 0.1, 0.0])
    ip = InputProxy()
    ip._joysticks = {0: fake}
    ip._ensure_joysticks = lambda: None

    x, y = ip.gamepad_stick(stick_index=0, dead_zone=0.2, index=0)
    # -0.5 → mag (0.5-0.2)/0.8 = 0.375 signed -,  0.6 → (0.6-0.2)/0.8 = 0.5
    assert x == -0.375 and y == 0.5

    # stick 1 has a small input inside the dead zone → snapped to zero
    xr, yr = ip.gamepad_stick(stick_index=1, dead_zone=0.2, index=0)
    assert (xr, yr) == (0.0, 0.0)


def test_gamepad_button_edges():
    from scripting import InputProxy
    ip = InputProxy()
    fake = FakeJoystick([0] * 8, [0.0, 0.0])
    ip._joysticks = {0: fake}
    ip._ensure_joysticks = lambda: None

    ip.update()                      # frame 1: all buttons up
    assert ip.gamepad_button(0) is False
    assert ip.gamepad_button_pressed(0) is False

    fake.buttons[0] = 1
    ip.update()                      # frame 2: button 0 pressed
    assert ip.gamepad_button(0) is True
    assert ip.gamepad_button_pressed(0) is True
    assert ip.gamepad_button_released(0) is False

    fake.buttons[0] = 1
    ip.update()                      # frame 3: still held
    assert ip.gamepad_button_pressed(0) is False

    fake.buttons[0] = 0
    ip.update()                      # frame 4: released
    assert ip.gamepad_button_released(0) is True
    assert ip.gamepad_button_pressed(0) is False