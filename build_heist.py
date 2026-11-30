"""
build_heist.py - builds "Robbery Bob", a top-down 2D stealth-heist game.

An original game in the classic "grab the cash and get out" genre, built
entirely out of engine features so it opens instantly and runs headlessly:
no external assets, no image files, just coloured Parts and labels.

The scene is the Voltigrove Bank - a lobby, a safety room, and a vault behind
a door you have to crack. Bob walks in off the street, lifts four bags of
cash, and walks back to the getaway car while three guards patrol and two
cameras sweep. Get seen and the alarm climbs; let it reach full and you're
busted.

Layout (world 2400x1560, y grows downward):

        x 260                     1180        1504  1620      1740
    y 160  +-----------------------+--------+ . . . +---------+
         |                       |        |  VAULT DOOR        |
         |        LOBBY          |        | . . . +-----------+
         |                       |        +---+---+-----------+
         |                       |            SAFETY ROOM      |
         |                       |                         |
    y 760 |                       + . . . . . . . . . . . . +
         |                       :  <- doorway in the spine  |
    y1040 +------[front door]-----+--------------------------+
              x 880   1000
    y1064     ..............  street / getaway car  ..............

The game logic lives in the engine's sandboxed script strings below, using
exactly the globals the engine injects (see SCRIPTING_GUIDE.md section 3).
The world runs at zero gravity, so physics is only used to keep Bob and the
guards from walking through walls.
"""

import math
import os
import sys

from objects import Part, Camera
from world import World
from components import TagComponent
from ui_objects import UILabel, UIPanel, UIBar

PROJECT_NAME = "RobberyBob"

# ── World size ────────────────────────────────────────────────────────────────
WORLD_W, WORLD_H = 2400, 1560

# ── Bank geometry ─────────────────────────────────────────────────────────────
BANK_L, BANK_R = 260, 1740
BANK_T, BANK_B = 160, 1040
WALL = 24

DOOR_X0, DOOR_X1 = 880, 1000        # front entrance gap in the bottom wall
MID_X = 1180                       # interior spine wall
WING_DOOR_Y0, WING_DOOR_Y1 = 760, 900   # doorway through the spine
VAULT_Y = 640                      # wall between the vault and safety room
VAULT_DOOR_X0, VAULT_DOOR_X1 = 1504, 1620

# Solid walls. The two gaps (front door, spine doorway) plus the separately
# modelled vault door are what make the floor plan a floor plan.
WALLS = [
    (BANK_L, BANK_T - WALL, BANK_R - BANK_L, WALL),                    # top
    (BANK_L - WALL, BANK_T - WALL, WALL, BANK_B - BANK_T + 2 * WALL),  # left
    (BANK_R, BANK_T - WALL, WALL, BANK_B - BANK_T + 2 * WALL),          # right
    (BANK_L, BANK_B, DOOR_X0 - BANK_L, WALL),                          # bottom L
    (DOOR_X1, BANK_B, BANK_R - DOOR_X1, WALL),                         # bottom R
    (MID_X, BANK_T, WALL, WING_DOOR_Y0 - BANK_T),                      # spine up
    (MID_X, WING_DOOR_Y1, WALL, BANK_B - WING_DOOR_Y1),                # spine down
    (MID_X + WALL, VAULT_Y, VAULT_DOOR_X0 - MID_X - WALL, WALL),       # vault L
    (VAULT_DOOR_X1, VAULT_Y, BANK_R - VAULT_DOOR_X1, WALL),            # vault R
]

# Furniture you can hide behind. Guards path around them because they are
# solid too, so keep them clear of the patrol lanes.
COVER = [
    ("Counter", 700, 420, 300, 40, (122, 96, 62)),
    ("CounterReturn", 700, 460, 40, 150, (122, 96, 62)),
    ("LobbyCounter", 400, 640, 220, 40, (96, 92, 116)),
    ("SafetyDeskA", 1300, 700, 110, 50, (96, 92, 116)),
    ("SafetyDeskB", 1560, 700, 110, 50, (96, 92, 116)),
    ("VaultTable", 1330, 300, 180, 50, (108, 100, 126)),
]

# name, x, y, value
LOOT = [
    ("LobbyDesk", 430, 880, 250),
    ("BackOffice", 840, 300, 400),
    ("SafetyRoom", 1420, 950, 600),
    ("TheVault", 1420, 420, 1000),
]

# name, x, y, patrol loop
GUARDS = [
    ("Guard_Lobby", 380, 280, [(380, 280), (1020, 280), (1020, 940), (380, 940)]),
    ("Guard_Wing", 1300, 800, [(1300, 800), (1660, 800), (1660, 980), (1300, 980)]),
    ("Guard_Vault", 1300, 240, [(1300, 240), (1660, 240), (1660, 560), (1300, 560)]),
]

# name, x, y, sweep centre (degrees), sweep half-width
CAMERAS = [
    ("Cam_Lobby", 700, 200, 90.0, 55.0),
    ("Cam_Wing", 1560, 700, 270.0, 50.0),
]

PLAYER_SPAWN = (940, 1240)
CAR_X, CAR_Y = 940, 1340
KEYPAD = (1560, 700)

# Patrol trails: spacing between dots, and how they read against the floor.
# z sits above the room floors (-26..-28) but below cover (1), guards (8) and
# Bob (10), so a trail shows through open floor and is properly hidden behind
# a counter instead of floating over it.
PATH_DOT_SPACING = 46.0
PATH_DOT_Z = -8
PATH_DOT_COLOR = (74, 92, 128)
PATH_DOT_WAYPOINT_COLOR = (118, 140, 184)

TOTAL_LOOT = sum(v for _, _, _, v in LOOT)


# ─────────────────────────────────────────────────────────────────────────────
# Bob
# ─────────────────────────────────────────────────────────────────────────────

PLAYER_SCRIPT = r'''
WALK = 195.0
SNEAK = 96.0
SPRINT = 300.0
ACCEL = 14.0
FRICTION = 11.0

step_t = 0.0
facing = 90.0


def on_start():
    self.color = (236, 198, 88)          # yellow jacket
    self.rotation = 90.0


def on_update(dt):
    global step_t, facing
    # Frozen while a card is up, or the moment anyone can see him - being
    # spotted is meant to feel like the floor drops out.
    if game.get("frozen", False) or game.get("watchers", 0) > 0:
        self.velocity_x = 0.0
        self.velocity_y = 0.0
        return

    dx = 0.0
    dy = 0.0
    if input.key("a") or input.key("left"):
        dx -= 1.0
    if input.key("d") or input.key("right"):
        dx += 1.0
    if input.key("w") or input.key("up"):
        dy -= 1.0
    if input.key("s") or input.key("down"):
        dy += 1.0

    length = math.sqrt(dx * dx + dy * dy)
    if length > 0.0:
        dx /= length
        dy /= length

    sneaking = input.key("shift")
    sprinting = input.key("space") and not sneaking
    speed = SNEAK if sneaking else (SPRINT if sprinting else WALK)

    if length > 0.0:
        self.velocity_x += (dx * speed - self.velocity_x) * min(1.0, ACCEL * dt)
        self.velocity_y += (dy * speed - self.velocity_y) * min(1.0, ACCEL * dt)
        facing = math.degrees(math.atan2(dy, dx))
        self.rotation = facing
    else:
        self.velocity_x -= self.velocity_x * min(1.0, FRICTION * dt)
        self.velocity_y -= self.velocity_y * min(1.0, FRICTION * dt)

    # Sprinting is loud. Guards inside the radius come and look, which is the
    # whole reason to sneak instead.
    step_t += dt
    if sprinting and length > 0.0 and step_t >= 0.32:
        step_t = 0.0
        emit("noise", self.x, self.y, 300.0)
'''


# ─────────────────────────────────────────────────────────────────────────────
# Guards
# ─────────────────────────────────────────────────────────────────────────────

GUARD_SCRIPT = r'''
VIEW_RANGE = 330.0
VIEW_ANGLE = 66.0
PATROL_SPEED = 102.0
CHASE_SPEED = 168.0
TURN_RATE = 5.2
INVESTIGATE_TIME = 4.0

WAYPOINT_PREFIX = "__WAYPOINT_PREFIX__"
CONE_NAME = "__CONE__"

heading = 90.0
saw = False
reaction = 0.0
investigate = None
investigate_t = 0.0
search_x = 0.0
search_y = 0.0
patrol_points = []
agent = None
agent_mode = "patrol"


def on_start():
    global heading, patrol_points, agent, agent_mode
    points = world.find_all_by_name(WAYPOINT_PREFIX)
    patrol_points = []
    for point in points:
        patrol_points.append((point.center_x, point.center_y))
    agent = world.create_navigation_agent(self, speed=PATROL_SPEED,
                                           cell_size=24, repath_interval=0.25)
    agent.set_patrol(patrol_points)
    agent_mode = "patrol"
    if patrol_points:
        heading = math.degrees(math.atan2(patrol_points[0][1] - self.center_y,
                                          patrol_points[0][0] - self.center_x))
        self.rotation = heading
    self.color = (188, 74, 74)


def _cone():
    for o in world.objects:
        if o.name == CONE_NAME:
            return o
    return None


def _angle_diff(a, b):
    return abs(((a - b + 180.0) % 360.0) - 180.0)


def _can_see(player):
    """Distance + cone + a clear line, so a wall really does hide Bob."""
    dx = player.center_x - self.center_x
    dy = player.center_y - self.center_y
    dist = math.sqrt(dx * dx + dy * dy)
    if dist > VIEW_RANGE:
        return False
    to_player = math.degrees(math.atan2(dy, dx))
    if _angle_diff(to_player, heading) > VIEW_ANGLE * 0.5:
        return False
    hit, hx, hy, hd = world.raycast(self.center_x, self.center_y, dx, dy,
                                    VIEW_RANGE, exclude=self)
    return hit is None or hit.name == player.name


def on_noise(x, y, radius):
    global investigate, investigate_t, search_x, search_y
    if saw:
        return                      # already looking at him, nothing to add
    dist = math.sqrt((x - self.center_x) ** 2 + (y - self.center_y) ** 2)
    if dist <= radius:
        investigate = (x, y)
        investigate_t = INVESTIGATE_TIME
        search_x, search_y = x, y


def on_update(dt):
    global heading, saw, reaction, investigate, investigate_t
    global search_x, search_y, agent_mode

    player = None
    for o in world.objects:
        if o.name == "Bob":
            player = o
            break

    sees = player is not None and _can_see(player)

    # Edge-triggered so the manager gets one event per change of mind, not one
    # per frame.
    if sees and not saw:
        reaction = REACTION_DELAY
        emit("guard_saw", self.name, self.x, self.y)
    elif saw and not sees:
        emit("guard_lost", self.name)
    saw = sees

    if sees and reaction > 0.0:
        reaction -= dt

    if sees and reaction <= 0.0:
        # Follow Bob with A*, replanning as he moves.
        agent.speed = CHASE_SPEED
        if agent_mode != "chase":
            agent_mode = "chase"
        agent.chase(player, max_distance=VIEW_RANGE)
        investigate = None
        investigate_t = 0.0
        self.color = (232, 96, 72)
    elif investigate is not None:
        # Walk to the noise, then look around for a moment.
        agent.speed = PATROL_SPEED * 1.25
        if agent_mode != "investigate":
            agent_mode = "investigate"
            agent.set_destination(investigate[0], investigate[1])
        self.color = (222, 150, 78)
        noise_distance = math.sqrt((self.center_x - investigate[0]) ** 2 +
                                   (self.center_y - investigate[1]) ** 2)
        if noise_distance < 26.0:
            investigate_t -= dt
            if agent.destination is not None:
                agent.stop()
            if investigate_t <= 0.0:
                investigate = None
                search_x, search_y = 0.0, 0.0
                agent.set_patrol(patrol_points)
                agent_mode = "patrol"
        else:
            if agent.destination != investigate:
                agent.set_destination(investigate[0], investigate[1])
            investigate_t = INVESTIGATE_TIME
    else:
        self.color = (188, 74, 74)
        agent.speed = PATROL_SPEED
        if agent_mode != "patrol":
            agent_mode = "patrol"
            agent.set_patrol(patrol_points)

    if sees and reaction <= 0.0:
        tx, ty = player.center_x, player.center_y
    elif investigate is not None and math.sqrt((self.center_x - investigate[0]) ** 2 +
                                               (self.center_y - investigate[1]) ** 2) >= 26.0:
        tx, ty = investigate
    elif agent.destination is not None:
        tx, ty = agent.destination
    else:
        # Standing still: sweep the head so a stationary guard still checks
        # the room instead of staring at a wall.
        heading += 42.0 * dt
    if (sees and reaction <= 0.0) or agent.destination is not None or investigate is not None:
        want = math.degrees(math.atan2(ty - self.center_y, tx - self.center_x))
        diff = ((want - heading + 180.0) % 360.0) - 180.0
        step = TURN_RATE * dt * 60.0
        if abs(diff) <= step:
            heading = want
        else:
            heading += step if diff > 0.0 else -step

    # NavigationAgent handles solid walls and cover. Keep physics velocities
    # clear so the physics loop does not add a second movement step.
    self.velocity_x = 0.0
    self.velocity_y = 0.0
    agent.update(dt)

    self.rotation = heading

    cone = _cone()
    if cone is not None:
        cone.x = self.x + math.cos(math.radians(heading)) * 118.0
        cone.y = self.y + math.sin(math.radians(heading)) * 118.0
        cone.rotation = heading + 90.0
'''

GUARD_SCRIPT = GUARD_SCRIPT.replace(
    "REACTION_DELAY", "0.35")

GUARD_SCRIPTS = []
for _gname, _gx, _gy, _route in GUARDS:
    GUARD_SCRIPTS.append(
        GUARD_SCRIPT
        .replace("__WAYPOINT_PREFIX__", "Waypoint_" + _gname + "_")
        .replace("__CONE__", "Cone_" + _gname))


# ─────────────────────────────────────────────────────────────────────────────
# Cameras
# ─────────────────────────────────────────────────────────────────────────────

CAMERA_SCRIPT = r'''
VIEW_RANGE = 300.0
VIEW_ANGLE = 54.0
SPEED = 34.0

CENTER = __CENTER__
SWEEP = __SWEEP__
CONE_NAME = "__CONE__"

t = 0.0
heading = 0.0
saw = False


def on_start():
    global heading
    heading = CENTER
    self.rotation = heading
    self.color = (96, 104, 130)


def _cone():
    for o in world.objects:
        if o.name == CONE_NAME:
            return o
    return None


def _angle_diff(a, b):
    return abs(((a - b + 180.0) % 360.0) - 180.0)


def on_update(dt):
    global t, heading, saw
    t += dt
    heading = CENTER + math.sin(t * SWEEP) * 46.0
    self.rotation = heading

    cone = _cone()
    if cone is not None:
        cone.x = self.x + math.cos(math.radians(heading)) * 96.0
        cone.y = self.y + math.sin(math.radians(heading)) * 96.0
        cone.rotation = heading + 90.0

    player = None
    for o in world.objects:
        if o.name == "Bob":
            player = o
            break

    sees = False
    if player is not None:
        dx = player.center_x - self.center_x
        dy = player.center_y - self.center_y
        dist = math.sqrt(dx * dx + dy * dy)
        if dist <= VIEW_RANGE:
            if _angle_diff(math.degrees(math.atan2(dy, dx)),
                           heading) <= VIEW_ANGLE * 0.5:
                hit, hx, hy, hd = world.raycast(self.center_x, self.center_y,
                                                dx, dy, VIEW_RANGE,
                                                exclude=self)
                sees = hit is None or hit.name == player.name

    if sees and not saw:
        emit("cam_saw", self.name, self.x, self.y)
    elif saw and not sees:
        emit("cam_lost", self.name)
    saw = sees
'''

CAMERA_SCRIPTS = []
for _cname, _cx, _cy, _ccenter, _csweep in CAMERAS:
    CAMERA_SCRIPTS.append(
        CAMERA_SCRIPT
        .replace("__CENTER__", repr(float(_ccenter)))
        .replace("__SWEEP__", repr(float(_csweep) / 46.0))
        .replace("__CONE__", "Cone_" + _cname))


# ─────────────────────────────────────────────────────────────────────────────
# Loot, keypad, getaway
# ─────────────────────────────────────────────────────────────────────────────

LOOT_SCRIPT = r'''
VALUE = __VALUE__
taken = False
bob = 0.0


def on_start():
    self.color = (108, 226, 156)
    self.visible = True


def on_update(dt):
    global bob
    if taken or not self.visible:
        return
    bob += dt
    # A slow breath so a stack of bags doesn't look like static.
    self.y = __Y__ + math.sin(bob * 2.4) * 4.0
    self.rotation = math.sin(bob * 1.7) * 6.0


def on_taken(name):
    # emit() reaches every bag, so only the one named actually leaves.
    global taken
    if name != self.name:
        return
    taken = True
    self.visible = False
'''

LOOT_SCRIPTS = []
for _lname, _lx, _ly, _lval in LOOT:
    LOOT_SCRIPTS.append(
        LOOT_SCRIPT.replace("__VALUE__", str(_lval))
                     .replace("__Y__", repr(float(_ly))))


# ─────────────────────────────────────────────────────────────────────────────
# The manager: state, alarm, HUD, interaction, win/lose
# ─────────────────────────────────────────────────────────────────────────────

MANAGER_SCRIPT = r'''
INTERACT_RANGE = 78.0
ALARM_UP = 34.0
ALARM_DOWN = 24.0
ALARM_MAX = 100.0

state = "title"
alarm = 0.0
loot_taken = 0
loot_value = 0
elapsed = 0.0
vault_open = False
seen_names = []
toast_t = 0.0
flash = 0.0


def on_start():
    game.set("watchers", 0)
    game.set("state", "title")
    set_ui("TitleCard")


def _o(name):
    for o in world.objects:
        if o.name == name:
            return o
    return None


def _set(o, **kw):
    if o is None:
        return
    for k, v in kw.items():
        setattr(o, k, v)


def set_ui(which):
    """Show exactly one card at a time and hide the rest."""
    for name in ("TitleCard", "BustedCard", "EscapedCard"):
        _set(_o(name), visible=(name == which))
    # Bob only walks while a card isn't covering the screen.
    game.set("frozen", which != "")


def toast(text, color=(255, 236, 176)):
    global toast_t
    _set(_o("Toast"), text=text, visible=True, text_color=color)
    toast_t = 2.4


def on_guard_saw(name, gx, gy):
    if name not in seen_names:
        seen_names.append(name)
    game.set("watchers", len(seen_names))


def on_guard_lost(name):
    if name in seen_names:
        seen_names.remove(name)
    game.set("watchers", len(seen_names))


def on_cam_saw(name, cx, cy):
    on_guard_saw(name, cx, cy)


def on_cam_lost(name):
    on_guard_lost(name)


def on_loot_taken(name, value):
    global loot_taken, loot_value
    loot_taken += 1
    loot_value += value
    _set(_o("Objective"), text=_objective_text())
    _set(_o("LootCount"), text="%d/%d" % (loot_taken, len(LOOT_NAMES)))
    toast("+ $%d  (%d of %d)" % (value, loot_taken, len(LOOT_NAMES)),
          (150, 240, 180))


def _objective_text():
    if loot_taken >= len(LOOT_NAMES):
        return "Get back to the car"
    return "Lift the cash  (%d of %d)" % (loot_taken, len(LOOT_NAMES))


def on_vault_opened():
    global vault_open
    vault_open = True
    door = _o("VaultDoor")
    if door is not None:
        door.collidable = False
        door.visible = False
    _set(_o("Keypad"), color=(96, 200, 128), visible=False)
    toast("The vault is open", (170, 220, 255))


def on_keydown(key):
    if state == "title":
        if key in START_KEYS:
            _begin()
        return
    if state in ("busted", "escaped"):
        if key == "r":
            world.restart()
        return
    if key == "e":
        _interact()


def _begin():
    global state, elapsed
    state = "play"
    game.set("state", "play")
    set_ui("")
    elapsed = 0.0
    toast("In. Take everything.", (200, 220, 255))


def _nearest(names, max_dist=INTERACT_RANGE):
    bob = _o("Bob")
    if bob is None:
        return None, None
    best = None
    best_d = max_dist
    for n in names:
        o = _o(n)
        if o is None or not o.visible:
            continue
        d = math.sqrt((o.center_x - bob.center_x) ** 2 +
                      (o.center_y - bob.center_y) ** 2)
        if d <= best_d:
            best_d = d
            best = o
    return best, best_d


def _interact():
    if not vault_open:
        pad = _o("Keypad")
        bob = _o("Bob")
        if pad is not None and bob is not None:
            d = math.sqrt((pad.center_x - bob.center_x) ** 2 +
                          (pad.center_y - bob.center_y) ** 2)
            if d <= INTERACT_RANGE:
                emit("vault_opened")
                return

    bag, _ = _nearest(LOOT_NAMES)
    if bag is not None:
        emit("taken", bag.name)
        emit("loot_taken", bag.name, LOOT_VALUES[bag.name])
        return

    car = _o("Getaway")
    bob = _o("Bob")
    if car is not None and bob is not None:
        d = math.sqrt((car.center_x - bob.center_x) ** 2 +
                      (car.center_y - bob.center_y) ** 2)
        if d <= INTERACT_RANGE + 40.0:
            if loot_taken >= len(LOOT_NAMES):
                _escape()
            else:
                toast("Not leaving empty-handed - %d bag(s) left"
                      % (len(LOOT_NAMES) - loot_taken), (250, 170, 170))


def _escape():
    global state
    state = "escaped"
    game.set("state", "escaped")
    bonus = int(max(0.0, 240.0 - elapsed) * 2.0)
    total = loot_value + bonus
    _set(_o("EscapedTitle"), text="CLEAN GETAWAY")
    _set(_o("EscapedScore"), text="$%d  loot  +  $%d  time bonus  =  $%d"
          % (loot_value, bonus, total))
    best = save.get("heist_best", 0)
    if total > best:
        save.set("heist_best", total)
        _set(_o("EscapedBest"), text="New best haul:  $%d" % total)
    else:
        _set(_o("EscapedBest"), text="Best so far:  $%d" % best)
    _set(_o("EscapedHint"), text="R to run it again")
    set_ui("EscapedCard")


def _bust():
    global state
    state = "busted"
    game.set("state", "busted")
    _set(_o("BustedStats"), text="They got you with $%d of $%d"
          % (loot_value, TOTAL_LOOT))
    _set(_o("BustedHint"), text="R to try again")
    set_ui("BustedCard")


def on_global_click(button, x, y):
    # A click anywhere works too - the title and the end cards shouldn't
    # demand the keyboard.
    if button != 1:
        return
    if state == "title":
        _begin()
    elif state in ("busted", "escaped"):
        world.restart()


def on_update(dt):
    global alarm, elapsed, toast_t, flash

    if toast_t > 0.0:
        toast_t -= dt
        if toast_t <= 0.0:
            _set(_o("Toast"), visible=False)

    if state != "play":
        return

    elapsed += dt

    watchers = game.get("watchers", 0)
    if watchers > 0:
        alarm += ALARM_UP * dt
        flash = 1.0
    else:
        alarm -= ALARM_DOWN * dt
        flash = max(0.0, flash - dt * 2.0)

    if alarm >= ALARM_MAX:
        alarm = ALARM_MAX
        _bust()
        return

    if alarm < 0.0:
        alarm = 0.0

    bar = _o("AlarmBar")
    if bar is not None:
        bar.value = alarm
        bar.max_value = ALARM_MAX

    bob = _o("Bob")
    if bob is not None and watchers > 0:
        _set(_o("Bob"), color=(236, 120, 96))

    secs = int(elapsed)
    _set(_o("Timer"), text="%d:%02d" % (secs // 60, secs % 60))
    _set(_o("AlarmHint"), text=_alarm_text())


def _alarm_text():
    n = game.get("watchers", 0)
    if n <= 0:
        return "Unseen"
    if n == 1:
        return "Spotted"
    return "Spotted x%d" % n
'''

MANAGER_SCRIPT = MANAGER_SCRIPT.replace(
    "__LOOT_NAMES__", repr([n for n, _, _, _ in LOOT])).replace(
    "LOOT_NAMES", repr([n for n, _, _, _ in LOOT])).replace(
    "LOOT_VALUES", repr({n: v for n, _, _, v in LOOT})).replace(
    "TOTAL_LOOT", str(TOTAL_LOOT)).replace(
    "START_KEYS", repr(("e", "return", "enter", "space", "spacebar")))


# ─────────────────────────────────────────────────────────────────────────────
# Builder helpers
# ─────────────────────────────────────────────────────────────────────────────

def _route_dots(route, spacing=PATH_DOT_SPACING):
    """Sample a guard's closed waypoint loop into evenly spaced points.

    The loop closes, so the last waypoint is joined back to the first -
    skipping that segment leaves a guard-sized gap in the trail exactly where
    the guard turns around, which is the most important part to see.

    Waypoints get pushed too (returned first, one per leg start) because where
    a guard stops and changes direction is what you actually plan around.
    Returns [(x, y, is_waypoint), ...].
    """
    pts = list(route)
    if len(pts) < 2:
        return [(x, y, True) for x, y in pts]

    dots = []
    for i in range(len(pts)):
        ax, ay = pts[i]
        bx, by = pts[(i + 1) % len(pts)]
        dx, dy = bx - ax, by - ay
        length = math.hypot(dx, dy)
        if length < 1.0:
            continue
        steps = max(1, int(length // spacing))
        for s in range(steps):
            t = s / float(steps)
            dots.append((ax + dx * t, ay + dy * t, s == 0))
    # No trailing append: the wrap-around leg's first dot already lands on the
    # final waypoint, so adding it again double-counts that corner.
    return dots


def add_part(world, name, x, y, w, h, color, *, shape="rectangle",
             collidable=False, physics=False, z=0, script=None, tags=(),
             visible=True):
    """Decorative by default.

    Anything drawn but not meant to block movement has to opt out of
    collision, and forgetting that is silent: the floors span the whole map,
    so a solid "Ground" ejects everyone standing on it down the screen."""
    p = Part(name=name, x=x, y=y, width=w, height=h)
    p.color = color
    p.shape = shape
    p.collidable = collidable
    p.physics_enabled = physics
    p.z_index = z
    p.visible = visible
    if script:
        p.script = script
    for i, t in enumerate(tags[:3]):
        tag = TagComponent()
        setattr(tag, "tag" if i == 0 else "tag%d" % (i + 1), t)
        p.components.add(tag)
    world.objects.append(p)
    return p


def add_label(world, name, x, y, w, h, text, *, size=18,
              color=(255, 255, 255), align="left", visible=True,
              bold=True, shadow=True):
    lb = UILabel(name=name, x=x, y=y, width=w, height=h)
    lb.text = text
    lb.font_size = size
    lb.text_color = color
    lb.align = align
    lb.visible = visible
    lb.bold = bold
    lb.text_shadow = shadow
    world.objects.append(lb)
    return lb


def add_panel(world, name, x, y, w, h, *, bg=(20, 20, 30), alpha=236,
              border=(78, 74, 104), visible=True):
    pn = UIPanel(name=name, x=x, y=y, width=w, height=h)
    pn.bg_color = bg
    pn.alpha = alpha
    pn.border_color = border
    pn.visible = visible
    world.objects.append(pn)
    return pn


def add_bar(world, name, x, y, w, h, color, *, low=None, mid=None,
            show_text=True, visible=True):
    b = UIBar(name=name, x=x, y=y, width=w, height=h)
    b.value = 0.0
    b.max_value = 100.0
    b.color = color
    b.low_color = low if low else color
    b.mid_color = mid if mid else color
    b.show_text = show_text
    b.visible = visible
    world.objects.append(b)
    return b


# ─────────────────────────────────────────────────────────────────────────────
# The scene
# ─────────────────────────────────────────────────────────────────────────────

def build_world():
    world = World()
    world.gravity = 0.0            # top-down

    # ── Camera ────────────────────────────────────────────────────────────
    cam = Camera(name="Camera", x=WORLD_W / 2, y=WORLD_H / 2)
    cam.follow_target = "Bob"
    cam.follow_speed = 6.0
    cam.deadzone_w = 120
    cam.deadzone_h = 90
    cam.zoom = 1.0
    cam.bounds_enabled = True
    cam.bounds_x, cam.bounds_y = 0, 0
    cam.bounds_w, cam.bounds_h = WORLD_W, WORLD_H
    world.objects.append(cam)

    # ── Ground ────────────────────────────────────────────────────────────
    add_part(world, "Ground", 0, 0, WORLD_W, WORLD_H, (22, 22, 28), z=-30)
    add_part(world, "Street", 0, BANK_B + WALL, WORLD_W,
             WORLD_H - BANK_B - WALL, (34, 34, 42), z=-28)
    add_part(world, "RoadLine", 0, 1430, WORLD_W, 10, (58, 58, 70), z=-27)

    add_part(world, "LobbyFloor", BANK_L, BANK_T, MID_X - BANK_L,
             BANK_B - BANK_T, (44, 42, 56), z=-26)
    add_part(world, "VaultFloor", MID_X + WALL, BANK_T,
             BANK_R - MID_X - WALL, VAULT_Y - BANK_T, (40, 40, 58), z=-26)
    add_part(world, "WingFloor", MID_X + WALL, VAULT_Y + WALL,
             BANK_R - MID_X - WALL, BANK_B - VAULT_Y - WALL, (48, 44, 52),
             z=-26)

    # ── Walls ─────────────────────────────────────────────────────────────
    # These and only these are solid; the floors above are pure paint.
    for i, (x, y, w, h) in enumerate(WALLS):
        add_part(world, "Wall_%d" % i, x, y, w, h, (74, 70, 92),
                 collidable=True, z=2)

    # Front door frame, purely decorative so the way in reads as a door.
    add_part(world, "DoorLintel", DOOR_X0 - 16, BANK_B - 8,
             DOOR_X1 - DOOR_X0 + 32, 14, (96, 92, 116), z=3)
    add_part(world, "VaultLintel", VAULT_DOOR_X0 - 14, VAULT_Y - 6,
             VAULT_DOOR_X1 - VAULT_DOOR_X0 + 28, 12, (96, 92, 116), z=3)

    # The vault door itself - solid until Bob cracks the keypad.
    add_part(world, "VaultDoor", VAULT_DOOR_X0, VAULT_Y,
             VAULT_DOOR_X1 - VAULT_DOOR_X0, WALL, (168, 92, 84),
             collidable=True, z=4)
    add_part(world, "Keypad", KEYPAD[0] - 12, KEYPAD[1] - 18, 24, 36,
             (110, 200, 240), z=5)

    # ── Cover ─────────────────────────────────────────────────────────────
    # Solid, so they actually block sightlines - that's the whole point.
    for name, x, y, w, h, color in COVER:
        add_part(world, name, x, y, w, h, color, collidable=True, z=1)

    # ── Loot ──────────────────────────────────────────────────────────────
    for (name, x, y, _v), script in zip(LOOT, LOOT_SCRIPTS):
        add_part(world, name, x, y, 34, 26, (108, 226, 156), shape="circle",
                 physics=False, collidable=False, z=6, script=script,
                 tags=("loot",))

    # ── Guards + their vision cones ───────────────────────────────────────
    for (name, x, y, _route), script in zip(GUARDS, GUARD_SCRIPTS):
        add_part(world, "Cone_" + name, x + 118, y, 210, 150,
                 (78, 66, 58), shape="triangle", collidable=False,
                 z=-20, visible=True)
        add_part(world, name, x, y, 34, 34, (188, 74, 74), shape="circle",
                 physics=False, collidable=True, z=8, script=script,
                 tags=("guard",))

    # ── Patrol paths, as dots ─────────────────────────────────────────────
    # Every guard walks a closed waypoint loop, which is invisible until you
    # watch it for a minute and get killed by the bit you misread. A dotted
    # trail turns "where does that guard actually go" into a glance.
    for name, _x, _y, route in GUARDS:
        waypoint_index = 0
        for i, (dx, dy, is_wp) in enumerate(_route_dots(route)):
            color = (PATH_DOT_WAYPOINT_COLOR if is_wp else PATH_DOT_COLOR)
            # Waypoints are slightly fatter so the corners of the loop read as
            # corners, not as just another dot in a line.
            size = 9 if is_wp else 6
            obj_name = "Waypoint_%s_%02d" % (name, waypoint_index) if is_wp else "Path_%s_%02d" % (name, i)
            if is_wp:
                waypoint_index += 1
            add_part(world, obj_name,
                     dx - size / 2.0, dy - size / 2.0, size, size, color,
                     shape="circle", collidable=False, z=PATH_DOT_Z,
                     tags=("path",))

    # ── Cameras + cones ───────────────────────────────────────────────────
    for (name, x, y, _c, _s), script in zip(CAMERAS, CAMERA_SCRIPTS):
        add_part(world, "Cone_" + name, x + 96, y, 170, 120,
                 (66, 70, 92), shape="triangle", collidable=False, z=-20)
        add_part(world, name, x, y, 28, 20, (96, 104, 130), z=9,
                 script=script, tags=("camera",))

    # ── Bob and the getaway ───────────────────────────────────────────────
    bob = add_part(world, "Bob", PLAYER_SPAWN[0], PLAYER_SPAWN[1], 32, 32,
                   (236, 198, 88), shape="circle", physics=True,
                   collidable=True, z=10, script=PLAYER_SCRIPT,
                   tags=("player",))
    bob.rotation = 90.0

    car = add_part(world, "Getaway", CAR_X - 62, CAR_Y - 30, 124, 60,
                   (86, 190, 126), shape="rectangle", z=7)
    tag = add_label(world, "CarTag", CAR_X - 70, CAR_Y - 58, 140, 22,
                    "GETAWAY", size=15, color=(150, 230, 180),
                    align="center")
    world.attach_ui(tag.name, car.name, anchor="above", offset_y=-6)

    # ── Manager ───────────────────────────────────────────────────────────
    mgr = add_part(world, "GameManager", 0, 0, 8, 8, (0, 0, 0),
                   collidable=False, physics=False, z=0)
    mgr.visible = False
    mgr.script = MANAGER_SCRIPT

    # ── HUD ───────────────────────────────────────────────────────────────
    add_label(world, "Objective", 22, 22, 460, 26,
              "Lift the cash  (0 of %d)" % len(LOOT), size=20,
              color=(235, 230, 245))
    add_label(world, "LootCount", 900, 22, 120, 26, "0/%d" % len(LOOT),
              size=20, color=(150, 240, 180), align="right")
    add_label(world, "Timer", 14, 50, 120, 24, "0:00", size=17,
              color=(200, 205, 225))

    add_panel(world, "AlarmPanel", 14, 84, 250, 44, bg=(18, 18, 26),
              alpha=180)
    add_bar(world, "AlarmBar", 22, 92, 234, 16, (86, 200, 140),
            low=(226, 74, 74), mid=(232, 186, 72))
    add_label(world, "AlarmHint", 22, 108, 234, 20, "Unseen", size=14,
              color=(190, 196, 215))

    add_label(world, "HintLabel", 14, 602, 800, 22,
              "WASD move     SHIFT sneak     SPACE sprint (loud)"
              "     E act     R restart",
              size=15, color=(195, 200, 218))

    add_label(world, "Toast", 160, 552, 700, 30, "", size=22,
              color=(255, 236, 176), align="center", visible=False)

    # Title card.
    add_panel(world, "TitleCard", 210, 110, 600, 300, bg=(16, 14, 22))
    add_label(world, "TitleMain", 210, 138, 600, 64, "ROBBERY BOB",
              size=48, color=(255, 196, 110), align="center")
    add_label(world, "TitleSub", 210, 208, 600, 120,
              "The Voltigrove Bank, closing time.\n"
              "Four bags of cash, three guards, two cameras.\n"
              "Take everything, then get back to the car.",
              size=18, color=(225, 220, 235), align="center")
    add_label(world, "TitleHint", 210, 360, 600, 26,
              "press any key, or click, to begin", size=16,
              color=(190, 190, 205), align="center")

    # Busted card.
    add_panel(world, "BustedCard", 210, 160, 600, 220, bg=(26, 14, 16),
              visible=False)
    add_label(world, "BustedTitle", 210, 184, 600, 58, "BUSTED",
              size=46, color=(232, 96, 96), align="center", visible=False)
    add_label(world, "BustedStats", 210, 250, 600, 30, "", size=20,
              color=(215, 205, 205), align="center", visible=False)
    add_label(world, "BustedHint", 210, 306, 600, 30, "R to try again",
              size=18, color=(205, 165, 165), align="center", visible=False)

    # Escaped card.
    add_panel(world, "EscapedCard", 210, 150, 600, 250, bg=(14, 22, 18),
              visible=False)
    add_label(world, "EscapedTitle", 210, 176, 600, 58, "CLEAN GETAWAY",
              size=40, color=(150, 240, 170), align="center", visible=False)
    add_label(world, "EscapedScore", 210, 244, 600, 28, "", size=20,
              color=(255, 240, 180), align="center", visible=False)
    add_label(world, "EscapedBest", 210, 276, 600, 26, "", size=18,
              color=(200, 230, 210), align="center", visible=False)
    add_label(world, "EscapedHint", 210, 336, 600, 30, "", size=18,
              color=(160, 200, 170), align="center", visible=False)

    return world


# ─────────────────────────────────────────────────────────────────────────────
# Thumbnail / entry point
# ─────────────────────────────────────────────────────────────────────────────

def render_thumbnail(world, path, frames=150, dt=1 / 60):
    """Render a few seconds of play so the project card shows the bank with
    Bob in it rather than an empty floorplan."""
    try:
        os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
        os.environ.setdefault("SDL_AUDIODRIVER", "dummy")
        import pygame
        pygame.init()
        pygame.display.set_mode((320, 200))
    except Exception:
        pass

    try:
        from physics import PhysicsEngine
        from scripting import ScriptRunner
        from tween import TweenManager
        from timers import TimerManager
        from game_state import GameState
        from time_tracker import TimeTracker
        import builtins as _bt
    except Exception:
        return False

    phys = PhysicsEngine()
    phys.gravity = getattr(world, "gravity", 800.0)
    phys.start()
    tweens, timers = TweenManager(), TimerManager()
    tweens.start()
    timers.start()
    tt = TimeTracker()
    scripts = ScriptRunner(lambda *a, **k: None)
    scripts.start(world)

    _bt._engine_physics = phys
    _bt._engine_tweens = tweens
    _bt._engine_timers = timers
    _bt._engine_game = GameState()
    _bt._engine_world = world
    _bt._engine_scripts = scripts
    _bt._engine_time = tt
    _bt._engine_restart_request = False
    _bt._engine_quit_request = False
    _bt._engine_scene_switch_request = None

    try:
        import pygame
        from renderer import Renderer
        surface = pygame.Surface((960, 600))
        renderer = Renderer()
        canvas = pygame.Rect(0, 0, 960, 600)
        for _ in range(frames):
            scaled = tt.tick(dt)
            scripts.update(scaled)
            tweens.update(scaled)
            timers.update(scaled)
            phys.update(world, scaled, scripts)
            renderer.draw_objects(surface, canvas, world, dt=dt)
        pygame.image.save(surface, path)
    finally:
        for name in ("_engine_physics", "_engine_tweens", "_engine_timers",
                     "_engine_save", "_engine_game", "_engine_world",
                     "_engine_scripts", "_engine_time"):
            setattr(_bt, name, None)
    return True


def main():
    os.makedirs("projects", exist_ok=True)
    world = build_world()
    out = os.path.join("projects", PROJECT_NAME + ".json")
    world.save(out)
    print("Saved project -> %s" % out)
    print("  %d objects, %d world script(s), $%d of loot"
          % (len(world.objects), len(world.world_scripts), TOTAL_LOOT))
    try:
        render_thumbnail(world, os.path.join("projects",
                                             PROJECT_NAME + ".png"))
        print("  thumbnail -> projects/%s.png" % PROJECT_NAME)
    except Exception as e:
        print("  (thumbnail skipped: %s)" % e)
    print("Play it:  python launcher.py   (click the %s card)" % PROJECT_NAME)
    return 0


if __name__ == "__main__":
    sys.exit(main())
