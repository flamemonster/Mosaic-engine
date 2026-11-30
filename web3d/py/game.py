"""
web3d — demo game (gather-the-gems).

Runs at boot via build(eng): lays out an arena, a physics-y player capsule,
rotating collectible spheres, obstacles and a follow camera. The object
scripts live in the same shared namespace as the engine core, so they get
safe globals (world, input, game, save, time, audio, network, prop, spawn,
destroy, emit, tween, after, every, ui_set, math, random, Vector3/vec) plus
`self`.
"""

# ── player ───────────────────────────────────────────────────────────────────

PLAYER_SCRIPT = """
def on_start():
    self.collidable = True
    world.add_physics(self)
    prop("speed", 7.5, "float", "Move speed")
    prop("jump", 9.5, "float", "Jump strength")
    ui_set("score", "Gems", "0")
    save.set("best", save.get("best", 0))
    ui_set("best", "Best", str(save.get("best", 0)))

def on_update(dt):
    fwd   = input.action("move_forward")
    back  = input.action("move_back")
    left  = input.action("move_left")
    right = input.action("move_right")

    yaw = math.radians(world.camera.ry)
    fx, fz = -math.sin(yaw), -math.cos(yaw)
    rx, rz =  math.cos(yaw), -math.sin(yaw)

    mx = fx * (1 if fwd else 0) + rx * ((1 if right else 0) - (1 if left else 0))
    mz = fz * (1 if fwd else 0) + rz * ((1 if right else 0) - (1 if left else 0))
    mag = math.sqrt(mx * mx + mz * mz)
    if mag > 1e-6:
        mx /= mag; mz /= mag
        # face the direction you are moving (visual feedback; yaw in degrees)
        self.ry = math.degrees(math.atan2(mx, mz))

    body = self.get_component("PhysicsBody")
    body.velocity.x = mx * self.props["speed"]
    body.velocity.z = mz * self.props["speed"]
    if input.pressed(" ") and abs(body.velocity.y) < 0.01:
        body.velocity.y = self.props["jump"]

def on_collision_enter(other):
    if other.has_tag("gem"):
        gems = game.increment("gems")
        best = save.get("best", 0)
        save.set("best", max(best, gems))
        ui_set("score", "Gems", str(gems))
        ui_set("best", "Best", str(save.get("best", 0)))
        audio.tone(660 + gems * 40, 0.12, 0.4)
        destroy(other)
    elif other.has_tag("obstacle"):
        audio.tone(120, 0.08, 0.35)
"""


# ── collectible gem ───────────────────────────────────────────────────────────

GEM_SCRIPT = """
def on_start():
    self.ry = random.uniform(0, 360)

def on_update(dt):
    self.ry += 120.0 * dt
"""


# ── respawner: every() + spawn() + find_by_tag() ─────────────────────────────

RESPAWN_SCRIPT = """
def on_start():
    every(2.5, drop)

def drop():
    if len(world.find_by_tag("gem")) < 8:
        spawn("Gem", random.uniform(-15, 15), 6.0, random.uniform(-15, 15))
"""


# ── follow camera ────────────────────────────────────────────────────────────

CAMERA_SCRIPT = """
DIST = 8.0
HEIGHT = 2.6

def on_start():
    self.ry = 0.0
    self.pitch = -10.0
    self._px = None

def on_update(dt):
    self.ry   += input.mouse_dx * 0.18
    self.pitch -= input.mouse_dy * 0.15
    if self.pitch < -85: self.pitch = -85
    if self.pitch >   20: self.pitch = 20

    p = world.find("Player")
    if p is None:
        return
    yaw = math.radians(self.ry)
    d = DIST + 3.0 if input.action("sprint") else DIST
    tx = p.x + math.sin(yaw) * d
    ty = p.y + math.cos(math.radians(self.pitch)) * HEIGHT
    tz = p.z + math.cos(yaw) * d

    # lerp (camera lag) makes movement clearly visible on screen
    if self._px is None:
        self.x, self.y, self.z = tx, ty, tz
    else:
        k = min(1.0, 10.0 * dt)
        self.x += (tx - self.x) * k
        self.y += (ty - self.y) * k
        self.z += (tz - self.z) * k
    self._px = p.x
"""


# ── bobbing + spinning platform ───────────────────────────────────────────────

PAD_SCRIPT = """
def on_start():
    self.sy = 1.0

def on_update(dt):
    self.ry += 30.0 * dt
    tween(self, "sy", 1.4 + 0.4 * math.sin(time.elapsed * 2.0), 0.5)
"""


# ── templates ─────────────────────────────────────────────────────────────────

def _player():
    o = GameObject3D("Player", "capsule", 0, 0, 0)
    o.radius, o.height = 0.45, 1.1
    o.color = (70, 160, 235)
    o.collidable = True
    o.script = PLAYER_SCRIPT
    return o


def _gem():
    o = GameObject3D("gem", "sphere", 0, 0, 0)
    o.radius = 0.5
    o.color = (250, 205, 60)
    o.collidable = True
    o.script = GEM_SCRIPT
    o.tags = ["gem"]
    return o


def _respawner():
    o = GameObject3D("__respawner", "sphere", 0, 14, 0)
    o.radius = 0.1
    o.visible = False
    o.script = RESPAWN_SCRIPT
    return o


# ── world builder (called by the boot block) ─────────────────────────────────

def build(eng):
    w = eng.world

    ground = w.add_box("Ground", 0, -0.5, 0, size=(40, 1, 40), color=(95, 150, 90))
    ground.collidable = True
    ground.tags = ["ground"]

    for (sx, sz) in ((-20, 0), (20, 0), (0, -20), (0, 20)):
        w.add_box("Wall", sx, 1.0, sz,
                  size=(1, 4, 40) if abs(sx) else (40, 4, 1),
                  color=(110, 110, 125), collidable=True)

    w.define_template("Player", _player)
    w.define_template("Gem", _gem)
    w.define_template("Respawner", _respawner)

    w.spawn("Player", 0, 2, 0)
    for cx, cz in ((-7, 6), (6, -7), (8, 7), (-8, -6), (0, 12), (12, 0),
                   (-12, -12), (3, 3)):
        w.spawn("Gem", cx, 2.0, cz)

    for (ox, oz) in ((6, 2), (-5, -6), (9, -9), (-10, 4), (0, -10)):
        o = w.add_box("Obstacle", ox, 1.5, oz, size=(2, 3, 2), color=(150, 115, 105))
        o.tags = ["obstacle"]

    pad = w.add_box("Pad", -12, 0.75, 8, size=(3, 1.5, 3), color=(200, 90, 90))
    pad.tags = ["pad"]
    pad.script = PAD_SCRIPT

    w.spawn("Respawner", 0, 0, 0)

    w.camera.script = CAMERA_SCRIPT