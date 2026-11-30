"""
script_library.py — Reusable script snippets ("Scripts" tab in the Asset
Library). Save the text of any script you've written (from the Script
Editor's "Save to Library" button) under a name, then insert it into any
other script you're editing later — handy for boilerplate you use across
many objects (a state-machine skeleton, a common movement pattern, etc).

Stored as plain .py files under assets/scripts/ — you can also just drop
.py files in there yourself and they'll show up.
"""

import os


SCRIPTS_DIR = os.path.join("assets", "scripts")


# ── Built-in starter snippets ────────────────────────────────────────────────
# These ship with the editor so the Scripts library is useful immediately.
# A user file saved under the same name (assets/scripts/<name>.py) wins over
# the built-in version — see ScriptLibrary.list_scripts / load_script below.
BUILTIN_SCRIPTS = {
    "Lifecycle (on_start/on_update)": """\
# Basic lifecycle template — flesh out the two hooks you need
def on_start():
    pass   # runs once when Play is pressed

def on_update(dt):
    pass   # runs every frame; dt = seconds since last frame
""",
    "Move with WASD (top-down)": """\
# Top-down movement with WASD / arrow keys
SPEED = 200.0

def on_update(dt):
    import math as _m
    dx = 0
    dy = 0
    if input.key("left") or input.key("a"):
        dx -= 1
    if input.key("right") or input.key("d"):
        dx += 1
    if input.key("up") or input.key("w"):
        dy -= 1
    if input.key("down") or input.key("s"):
        dy += 1
    if dx or dy:
        length = _m.hypot(dx, dy)
        self.x += dx / length * SPEED * dt
        self.y += dy / length * SPEED * dt
""",
    "Move + jump (platformer)": """\
# Platformer walk + jump, with gravity applied by the script
MOVE_SPEED = 200.0
JUMP_SPEED = -450.0
GRAVITY = 900.0

def on_update(dt):
    dx = 0
    if input.key("left") or input.key("a"):
        dx -= 1
    if input.key("right") or input.key("d"):
        dx += 1
    self.velocity_x = dx * MOVE_SPEED
    self.velocity_y += GRAVITY * dt
    self.x += self.velocity_x * dt
    self.y += self.velocity_y * dt

def on_keydown(key):
    if key == "space" and self.velocity_y == 0:
        self.velocity_y = JUMP_SPEED
""",
    "Patrol back and forth": """\
# Walk between two X positions, flipping direction each time
SPEED = 100.0
LEFT_X = 100
RIGHT_X = 400

def on_update(dt):
    global SPEED
    self.x += SPEED * dt
    if self.x > RIGHT_X or self.x < LEFT_X:
        SPEED *= -1
""",
    "Shoot with Spawner": """\
# Fire a projectile using a Spawner component on this object
def on_keydown(key):
    if key == "space":
        spawner = self.get_component("Spawner")
        if spawner:
            spawner.spawn_now()
""",
    "Coin pickup on touch": """\
# Collectible — award points and hide when the player touches it
def on_collision_enter(other, side):
    if other.name == "Player":
        game.set("score", game.get("score", 0) + 100)
        audio.play("sounds/coin.wav", volume=0.8)
        self.visible = False
""",
    "Health + destroy on hit": """\
# Simple hit points — destroy this object when health runs out
HEALTH = 3

def on_collision_enter(other, side):
    if other.name == "Bullet":
        global HEALTH
        HEALTH -= 1
        print("Health:", HEALTH)
        if HEALTH <= 0:
            destroy(self)
""",
    "Timers (after / every)": """\
# Deferred and repeating callbacks — see timer helpers
def on_start():
    after(2.0, self_ready)   # run once, after 2 seconds
    every(1.0, tick)         # run every second

def self_ready():
    print("Script is ready!")

def tick():
    print("tick")
""",
    "Timed sequence (yield wait)": """\
# Coroutine sequence — runs each step over time
def on_start():
    start_sequence(do_sequence())

def do_sequence():
    yield wait(1.0)
    self.color = (255, 0, 0)
    yield wait(1.0)
    self.color = (0, 255, 0)
    yield wait(1.0)
    self.color = (255, 255, 255)
""",
    "Chase the player": """\
# Aim at and move toward the nearest object tagged with a name
TARGET_NAME = "Player"
CHASE_SPEED = 90.0   # px/sec

def on_update(dt):
    target = world.find_nearest(self.x, self.y, name=TARGET_NAME)
    if target is None:
        return
    self.face_toward(target.x, target.y)
    self.move_toward(target.x, target.y, CHASE_SPEED * dt)
""",
    "Face the mouse / aim": """\
# Point this object's rotation at the cursor
def on_update(dt):
    self.face_toward(input.mouse_x, input.mouse_y)
""",
    "Button click handler": """\
# React to clicks on THIS button (attach to a UIButton)
def on_click():
    print("Button clicked!")
    # world.find("MainMenu").visible = False
""",
    "HUD label sync": """\
# Keep a UILabel in sync with a value from the world or game
def on_update(dt):
    self.text = "Score: " + str(game.get("score", 0))
""",
}


class ScriptLibrary:
    def __init__(self, scripts_dir=None):
        self.scripts_dir = scripts_dir or SCRIPTS_DIR
        os.makedirs(self.scripts_dir, exist_ok=True)

    def _safe_name(self, name):
        return "".join(c for c in name if c.isalnum() or c in " _-").strip() or "script"

    def _path(self, name):
        return os.path.join(self.scripts_dir, self._safe_name(name) + ".py")

    @staticmethod
    def _user_script_names(scripts_dir):
        names = []
        try:
            for f in os.listdir(scripts_dir):
                if f.endswith(".py"):
                    names.append(f[:-3])
        except OSError:
            pass
        return names

    def list_scripts(self):
        """All available scripts — user files plus built-in snippets. A user
        file saved under a built-in name (assets/scripts/<name>.py) replaces
        that built-in instead of duplicating it."""
        names = set(self._user_script_names(self.scripts_dir))
        names.update(BUILTIN_SCRIPTS.keys())
        return sorted(names)

    def is_builtin(self, name):
        return name in BUILTIN_SCRIPTS and not os.path.exists(self._path(name))

    def exists(self, name):
        return os.path.exists(self._path(name)) or name in BUILTIN_SCRIPTS

    def save_script(self, name, text):
        with open(self._path(name), "w") as f:
            f.write(text)
        return True

    def load_script(self, name):
        path = self._path(name)
        if os.path.exists(path):
            try:
                with open(path) as f:
                    return f.read()
            except Exception:
                return None
        return BUILTIN_SCRIPTS.get(name)

    def delete_script(self, name):
        path = self._path(name)
        if os.path.exists(path):
            os.remove(path)
            return True
        return False

    def rename_script(self, old_name, new_name):
        old_path, new_path = self._path(old_name), self._path(new_name)
        if os.path.exists(old_path) and not os.path.exists(new_path):
            os.rename(old_path, new_path)
            return True
        return False
