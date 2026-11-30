"""
build_gloamreach.py - Builds "Gloamreach", an OPEN-WORLD action RPG, as a
Launcher project.

Run from the project root:
    python build_gloamreach.py

Constructs a World with the engine's object/script API and saves it to
projects/Gloamreach.json in exactly the format the Studio/Launcher use. Then
open the Launcher (python launcher.py) and click the "Gloamreach" card.

The pitch:
    A wide, seamless vale (5200x3600) you can walk end to end with no loading
    screens. The sun has died and a "Gloom" rolls over the land on a real
    day/night clock. Four region Beacons hold the dark back: light one and its
    whole region comes back into colour, you gain a permanent boon, and the
    night loses some of its bite. Light all four and the Gloomheart wakes.

    Regions: Hearthvale (village hub: elder, merchant, healer), the Whispering
    Woods, Frostmoor, the Ashen Waste and the Gloomfen, with roads between.

    Systems: free-roam + sprint + dash + melee, roaming enemies that respawn,
    an XP/levels curve, gold, potions, an Ember pickup resource, treasure
    chests, a travelling HUD with a live minimap, a compass to the nearest
    unlit beacon, and a three-phase final boss behind a beacon gate.

Engine notes (same rules the Studio uses):
  * The sandbox has no __import__; math / random / pygame are already globals.
  * A script may only write the whitelisted attributes in
    scripting.ObjectProxy.__setattr__, so anything a script remembers lives in
    a module-level global or a declared prop - never a new attribute on self.
"""

import os
import sys

from world import World
from objects import Part
from ui_objects import UILabel, UIPanel, UIBar
from components import ColliderComponent, TagComponent

PROJECT_NAME = "Gloamreach"
OUT_PATH = os.path.join("projects", PROJECT_NAME + ".json")

MAP_W, MAP_H = 5200, 3600      # a single seamless open world
CAM_ZOOM = 0.85                # see a good slice of the vale at once
DMG_SLOTS = 14

ADVANCE_KEYS = ("e", "return", "enter", "space", "spacebar")


# ─────────────────────────────────────────────────────────────────────────────
# Player
# ─────────────────────────────────────────────────────────────────────────────

PLAYER_SCRIPT = r'''
SPEED = 250.0
SPRINT = 400.0
ACCEL = 2600.0
FRICTION = 3000.0
ATK_CD = 0.30
ATK_REACH = 82.0
ATK_ARC = 0.28
DASH_SPEED = 700.0
DASH_TIME = 0.14
DASH_CD = 0.8
HURT_TIME = 0.6

atk_timer = 0.0
dash_timer = 0.0
dash_cd = 0.0
hurt_timer = 0.0
knock = 0.0
face_x = 0.0
face_y = 1.0
fbx = 0.0
fby = 1.0


def on_start():
    global atk_timer, dash_timer, dash_cd, hurt_timer, knock
    global face_x, face_y
    atk_timer = 0.0
    dash_timer = 0.0
    dash_cd = 0.0
    hurt_timer = 0.0
    knock = 0.0
    face_x = 0.0
    face_y = 1.0
    if not game.has("max_hp"):
        game.set("max_hp", 100)
    if not game.has("hp"):
        game.set("hp", 100)
    if not game.has("damage"):
        game.set("damage", 10)


def on_update(dt):
    global atk_timer, dash_timer, dash_cd, hurt_timer, knock
    global face_x, face_y, fbx, fby

    atk_timer = max(0.0, atk_timer - dt)
    dash_cd = max(0.0, dash_cd - dt)
    hurt_timer = max(0.0, hurt_timer - dt)
    knock = max(0.0, knock - dt)

    frozen = (game.get("state", "play") != "play"
              or game.get("title_up", False)
              or game.get("dialogue", 0) > 0
              or game.get("shop_open", False))

    ix = 0.0
    iy = 0.0
    if not frozen:
        if input.key("left") or input.key("a"):
            ix -= 1.0
        if input.key("right") or input.key("d"):
            ix += 1.0
        if input.key("up") or input.key("w"):
            iy -= 1.0
        if input.key("down") or input.key("s"):
            iy += 1.0

    mag = math.sqrt(ix * ix + iy * iy)
    if mag > 1.0:
        ix = ix / mag
        iy = iy / mag
    if mag > 0.0:
        face_x = ix
        face_y = iy

    if (not frozen and input.pressed("shift") and dash_cd <= 0.0
            and mag > 0.0 and dash_timer <= 0.0):
        dash_timer = DASH_TIME
        dash_cd = DASH_CD
        hurt_timer = max(hurt_timer, DASH_TIME + 0.06)

    if dash_timer > 0.0:
        dash_timer = max(0.0, dash_timer - dt)
        speed = DASH_SPEED
    elif input.key("shift"):
        speed = SPRINT
    else:
        speed = SPEED

    vx = self.velocity_x
    vy = self.velocity_y
    if mag > 0.0:
        vx += ix * ACCEL * dt
        vy += iy * ACCEL * dt
        sp = math.sqrt(vx * vx + vy * vy)
        if sp > speed:
            vx = vx / sp * speed
            vy = vy / sp * speed
    else:
        if vx > 0.0:
            vx = max(0.0, vx - FRICTION * dt)
        elif vx < 0.0:
            vx = min(0.0, vx + FRICTION * dt)
        if vy > 0.0:
            vy = max(0.0, vy - FRICTION * dt)
        elif vy < 0.0:
            vy = min(0.0, vy + FRICTION * dt)

    if knock > 0.0:
        k = knock / 0.28
        vx += fbx * 260.0 * k * dt * 4.0
        vy += fby * 260.0 * k * dt * 4.0

    self.velocity_x = vx
    self.velocity_y = vy

    if not frozen and atk_timer <= 0.0:
        if input.mouse_button(1) or input.key("j"):
            atk_timer = ATK_CD
            emit("sword_swing", self.x + self.width * 0.5,
                 self.y + self.height * 0.5, face_x, face_y,
                 ATK_REACH, ATK_ARC, game.get("damage", 10))

    if not frozen and input.pressed("q"):
        emit("use_potion")
    if not frozen and input.pressed("e"):
        emit("interact_request", self.x + self.width * 0.5,
             self.y + self.height * 0.5)


def on_hit_player(amount, sx, sy):
    global hurt_timer, knock, fbx, fby
    if game.get("state", "play") != "play":
        return
    if hurt_timer > 0.0:
        return
    hurt_timer = HURT_TIME
    knock = 0.28
    dx = (self.x + self.width * 0.5) - sx
    dy = (self.y + self.height * 0.5) - sy
    d = math.sqrt(dx * dx + dy * dy)
    if d < 0.001:
        dx = 0.0
        dy = 1.0
        d = 1.0
    fbx = dx / d
    fby = dy / d
    world.camera.shake(intensity=7, duration=0.22)
    emit("player_hurt", int(amount))
'''


# ─────────────────────────────────────────────────────────────────────────────
# Enemies. One script, three behaviours selected by a "kind" prop, plus a
# respawn timer so the open world never runs out of things to fight.
#   shade - hops at you
#   hound - winds up, then lunges
#   wisp  - weaves in on a sine drift
# ─────────────────────────────────────────────────────────────────────────────

ENEMY_SCRIPT = r'''
BASE = {
    "shade": (30, 9, 150.0, 12, 6),
    "hound": (74, 15, 108.0, 26, 14),
    "wisp":  (48, 11, 142.0, 20, 11),
}
RESPAWN = 18.0

kind = "shade"
tier = 1
hp = 30
MAXHP = 30
dmg = 9
speed = 150.0
xp = 12
gold = 6
mode = "idle"
timer = 0.0
hurt = 0.0
dead = False
resp = 0.0
dirx = 0.0
diry = 1.0
t = 0.0
hx = 0.0
hy = 0.0


def _stats():
    global hp, MAXHP, dmg, speed, xp, gold
    b = BASE.get(kind, BASE["shade"])
    MAXHP = int(b[0] * (0.7 + 0.4 * tier))
    hp = MAXHP
    dmg = int(b[1] * (0.7 + 0.4 * tier))
    speed = b[2]
    xp = int(b[3] * tier)
    gold = int(b[4] * tier)


def on_start():
    global kind, tier, mode, timer, hurt, dead, resp, dirx, diry, t, hx, hy
    kind = self.props.get("kind", "shade")
    tier = int(self.props.get("tier", 1))
    hx = float(self.props.get("hx", self.x))
    hy = float(self.props.get("hy", self.y))
    _stats()
    mode = "idle"
    timer = 0.0
    hurt = 0.0
    dead = False
    resp = 0.0
    dirx = 0.0
    diry = 1.0
    t = random.random() * 5.0


def _respawn():
    global hp, mode, timer, hurt, dead, dirx, diry
    _stats()
    self.x = hx
    self.y = hy
    self.velocity_x = 0.0
    self.velocity_y = 0.0
    self.visible = True
    self.collidable = True
    self.physics_enabled = True
    mode = "idle"
    timer = 0.0
    hurt = 0.0
    dirx = 0.0
    diry = 1.0
    dead = False


def on_update(dt):
    global mode, timer, hurt, dead, resp, dirx, diry, t

    if dead:
        resp = resp - dt
        if resp <= 0.0:
            _respawn()
        return

    if game.get("state", "play") != "play":
        self.velocity_x = 0.0
        self.velocity_y = 0.0
        return

    t = t + dt
    hurt = max(0.0, hurt - dt)
    timer = timer - dt
    night = game.get("night", 0)
    spd = speed * (1.0 + 0.30 * night)

    p = world.find("Player")
    if p is None:
        return
    pcx = p.x + p.width * 0.5
    pcy = p.y + p.height * 0.5
    scx = self.x + self.width * 0.5
    scy = self.y + self.height * 0.5
    dx = pcx - scx
    dy = pcy - scy
    d = math.sqrt(dx * dx + dy * dy)
    if d < 0.001:
        return

    if kind == "shade":
        if d < 300.0:
            timer = timer - 0.0
            self.velocity_x = self.velocity_x * 0.9 + (dx / d * spd) * 0.1
            self.velocity_y = self.velocity_y * 0.9 + (dy / d * spd) * 0.1
            if d < 46.0 and hurt <= 0.0:
                hurt = 0.7
                emit("hit_player", dmg, scx, scy)
        else:
            self.velocity_x = 0.0
            self.velocity_y = 0.0
    elif kind == "hound":
        self.velocity_x = 0.0
        self.velocity_y = 0.0
        if mode == "idle":
            if d < 340.0:
                mode = "chase"
        elif mode == "chase":
            if d > 470.0:
                mode = "idle"
            elif d < 104.0 and timer <= 0.0:
                mode = "wind"
                timer = 0.45
                dirx = dx / d
                diry = dy / d
            else:
                self.velocity_x = dx / d * spd
                self.velocity_y = dy / d * spd
        elif mode == "wind":
            if timer <= 0.0:
                mode = "lunge"
                timer = 0.32
                self.velocity_x = dirx * (430.0 * (1.0 + 0.2 * night))
                self.velocity_y = diry * (430.0 * (1.0 + 0.2 * night))
        elif mode == "lunge":
            if d < 66.0 and hurt <= 0.0:
                emit("hit_player", dmg, scx, scy)
                hurt = 0.3
                mode = "recover"
                timer = 0.55
            elif timer <= 0.0:
                mode = "recover"
                timer = 0.4
        elif mode == "recover":
            if timer <= 0.0:
                mode = "chase"
                timer = 0.4
    else:  # wisp
        if d < 330.0:
            self.velocity_x = (dx / d) * spd + math.sin(t * 2.4 + hx) * 48.0
            self.velocity_y = (dy / d) * spd + math.cos(t * 2.1 + hy) * 48.0
            if d < 48.0 and hurt <= 0.0:
                hurt = 0.9
                emit("hit_player", dmg, scx, scy)
        else:
            self.velocity_x = 0.0
            self.velocity_y = 0.0

    if mode == "wind":
        self.color = (255, 240, 120)
    elif hurt > 0.0:
        self.color = (255, 160, 160)
    elif kind == "shade":
        self.color = (96, 86, 168)
    elif kind == "hound":
        self.color = (196, 120, 88)
    else:
        f = 0.5 + 0.5 * math.sin(t * 3.0)
        self.color = (int(110 + 50 * f), int(150 + 40 * f), int(210 + 40 * f))


def on_sword_swing(cx, cy, fx, fy, reach, arc, ddmg):
    global hp, hurt, dead, resp, mode
    if dead or hp <= 0:
        return
    scx = self.x + self.width * 0.5
    scy = self.y + self.height * 0.5
    dx = scx - cx
    dy = scy - cy
    d = math.sqrt(dx * dx + dy * dy)
    if d > reach + self.width * 0.5:
        return
    if d > 1.0:
        if (dx / d) * fx + (dy / d) * fy < arc:
            return
    hp = hp - int(ddmg)
    hurt = 0.14
    emit("enemy_hurt", scx, scy, int(ddmg), 0)
    if hp <= 0:
        dead = True
        resp = RESPAWN
        self.visible = False
        self.collidable = False
        self.physics_enabled = False
        mode = "idle"
        emit("enemy_died", xp, gold, scx, scy)
'''


# ─────────────────────────────────────────────────────────────────────────────
# Boss - the Gloomheart. Sealed until all four beacons burn.
# ─────────────────────────────────────────────────────────────────────────────

BOSS_SCRIPT = r'''
MAXHP = 640
hp = 520
phase = 1
mode = "sleep"
timer = 0.0
hurt = 0.0
dirx = 0.0
diry = 1.0
awake = False


def on_start():
    global hp, MAXHP, phase, mode, timer, hurt, awake
    hp = MAXHP
    phase = 1
    mode = "sleep"
    timer = 0.0
    hurt = 0.0
    awake = False


def on_update(dt):
    global phase, mode, timer, hurt, dirx, diry, awake, hp
    if game.get("state", "play") != "play":
        self.velocity_x = 0.0
        self.velocity_y = 0.0
        return

    ready = game.get("beacons_lit", 0) >= 4
    hurt = max(0.0, hurt - dt)
    timer = timer - dt

    if not game.get("boss_ready", False):
        # Dormant monolith: wraith-thin colour until the beacons are lit.
        self.color = (52, 48, 66)
        self.velocity_x = 0.0
        self.velocity_y = 0.0
        return

    p = world.find("Player")
    if p is None:
        return
    pcx = p.x + p.width * 0.5
    pcy = p.y + p.height * 0.5
    scx = self.x + self.width * 0.5
    scy = self.y + self.height * 0.5
    dx = pcx - scx
    dy = pcy - scy
    d = math.sqrt(dx * dx + dy * dy)
    if d < 0.001:
        return

    if not awake:
        if d < 340.0:
            awake = True
            mode = "roar"
            timer = 1.1
            emit("boss_awake", MAXHP, hp)
        return

    want = 1
    if hp < MAXHP * 0.34:
        want = 3
    elif hp < MAXHP * 0.67:
        want = 2
    if want != phase:
        phase = want
        mode = "roar"
        timer = 0.9
        emit("boss_phase", phase)
        world.camera.shake(intensity=12, duration=0.5)

    self.velocity_x = 0.0
    self.velocity_y = 0.0
    speed = [0.0, 110.0, 134.0, 166.0][phase]

    if mode == "roar":
        if timer <= 0.0:
            mode = "chase"
            timer = 0.7
    elif mode == "chase":
        self.velocity_x = dx / d * speed
        self.velocity_y = dy / d * speed
        if timer <= 0.0:
            roll = random.random()
            if d < 130.0 and roll < 0.45:
                mode = "slam_wind"
                timer = 0.6
            elif d < 230.0 and roll < 0.82:
                mode = "claw_wind"
                timer = 0.42
                dirx = dx / d
                diry = dy / d
            else:
                timer = 0.5
    elif mode == "claw_wind":
        if timer <= 0.0:
            mode = "claw"
            timer = 0.26
            self.velocity_x = dirx * 300.0
            self.velocity_y = diry * 300.0
    elif mode == "claw":
        if d < 100.0:
            emit("hit_player", 16 + phase * 3, scx, scy)
            mode = "recover"
            timer = 0.6
            self.velocity_x = 0.0
            self.velocity_y = 0.0
        elif timer <= 0.0:
            mode = "recover"
            timer = 0.3
    elif mode == "slam_wind":
        if timer <= 0.0:
            mode = "slam"
            timer = 0.22
            emit("boss_slam", scx, scy)
            world.camera.shake(intensity=16, duration=0.5)
    elif mode == "slam":
        if timer <= 0.0:
            mode = "recover"
            timer = 0.55
    elif mode == "recover":
        if timer <= 0.0:
            mode = "chase"
            timer = 0.4

    if mode == "claw_wind" or mode == "slam_wind":
        flash = (time.frame // 3) % 2 == 0
        self.color = (255, 210, 90) if flash else (128, 40, 70)
    elif hurt > 0.0:
        self.color = (255, 170, 170)
    else:
        self.color = (150, 40, 70)


def on_sword_swing(cx, cy, fx, fy, reach, arc, ddmg):
    global hp, hurt
    if hp <= 0 or not awake:
        return
    scx = self.x + self.width * 0.5
    scy = self.y + self.height * 0.5
    dx = scx - cx
    dy = scy - cy
    d = math.sqrt(dx * dx + dy * dy)
    if d > reach + self.width * 0.5:
        return
    if d > 1.0:
        if (dx / d) * fx + (dy / d) * fy < arc:
            return
    scale = [1.0, 1.0, 0.8, 0.62][phase]
    dealt = int(ddmg * scale)
    hp = hp - dealt
    hurt = 0.10
    emit("enemy_hurt", scx, scy, dealt, 1)
    emit("boss_health", MAXHP, hp)
    if hp <= 0:
        emit("boss_defeated", scx, scy)
        destroy(self)
'''


SHOCKWAVE_SCRIPT = r'''
LIFE = 1.05
MINR = 14.0
MAXR = 235.0

ax = 0.0
ay = 0.0
r = MINR
life = LIFE
hit_done = False


def on_start():
    global ax, ay, r, life, hit_done
    ax = self.x + self.width * 0.5
    ay = self.y + self.height * 0.5
    r = MINR
    life = LIFE
    hit_done = False
    self.collidable = False


def on_update(dt):
    global r, life, hit_done
    life = life - dt
    if life <= 0.0:
        destroy(self)
        return
    t = 1.0 - life / LIFE
    r = MINR + (MAXR - MINR) * t
    self.x = ax - r
    self.y = ay - r
    self.width = r * 2.0
    self.height = r * 2.0
    self.color = (int(120 - 40 * t), int(90 - 30 * t), int(210 - 60 * t))
    if not hit_done:
        p = world.find("Player")
        if p is not None:
            pcx = p.x + p.width * 0.5
            pcy = p.y + p.height * 0.5
            dx = pcx - ax
            dy = pcy - ay
            if dx * dx + dy * dy < r * r:
                hit_done = True
                emit("hit_player", 18, ax, ay)
'''


# ─────────────────────────────────────────────────────────────────────────────
# Interactive world objects
# ─────────────────────────────────────────────────────────────────────────────

CHEST_SCRIPT = r'''
opened = False
bob = 0.0
base_y = 0.0


def on_start():
    global opened, bob, base_y
    opened = False
    bob = random.random() * 6.0
    base_y = self.y


def on_update(dt):
    global bob
    if opened:
        return
    bob = bob + dt
    self.y = base_y + 2.0 * math.sin(bob * 2.2)


def on_interact_request(px, py):
    global opened
    if opened:
        return
    dx = self.x - px
    dy = self.y - py
    if dx * dx + dy * dy > 96.0 * 96.0:
        return
    opened = True
    self.color = (108, 78, 48)
    emit("chest_opened", self.props.get("loot", "gold"),
         self.props.get("amount", 20))
'''


EMBER_SCRIPT = r'''
bob = 0.0
base_y = 0.0
taken = False


def on_start():
    global bob, base_y, taken
    bob = random.random() * 6.0
    base_y = self.y
    taken = False


def on_update(dt):
    global bob, taken
    if taken:
        return
    bob = bob + dt
    self.y = base_y + 3.0 * math.sin(bob * 2.6)
    p = world.find("Player")
    if p is None:
        return
    dx = (p.x + p.width * 0.5) - (self.x + self.width * 0.5)
    dy = (p.y + p.height * 0.5) - (self.y + self.height * 0.5)
    if dx * dx + dy * dy < 40.0 * 40.0:
        taken = True
        self.visible = False
        self.collidable = False
        emit("ember_collected", float(self.props.get("wx", self.x)),
             float(self.props.get("wy", self.y)))
'''


BEACON_SCRIPT = r'''
lit = False
glow = 0.0
region = ""
boon = ""


def on_start():
    global lit, region, boon
    lit = False
    region = self.props.get("region", "")
    boon = self.props.get("boon", "damage")
    g = world.find(self.props.get("glow_name", ""))
    if g is not None:
        g.visible = True


def on_update(dt):
    global glow
    glow = glow + dt
    p = world.find("Player")
    if p is None or lit:
        return
    dx = (p.x + p.width * 0.5) - (self.x + self.width * 0.5)
    dy = (p.y + p.height * 0.5) - (self.y + self.height * 0.5)
    near = dx * dx + dy * dy < 150.0 * 150.0
    f = 0.5 + 0.5 * math.sin(glow * 3.0)
    if near:
        self.color = (int(180 + 60 * f), int(160 + 60 * f), 90)
    else:
        self.color = (86, 86, 104)


def on_interact_request(px, py):
    global lit
    if lit:
        return
    dx = self.x - px
    dy = self.y - py
    if dx * dx + dy * dy > 140.0 * 140.0:
        return
    lit = True
    self.color = (255, 216, 120)
    g = world.find(self.props.get("glow_name", ""))
    if g is not None:
        g.color = (255, 220, 150)
    emit("beacon_lit", region, boon)
'''


NPC_SCRIPT = r'''
bob = 0.0
base_y = 0.0


def on_start():
    global bob, base_y
    bob = random.random() * 6.0
    base_y = self.y


def on_update(dt):
    global bob
    bob = bob + dt
    self.y = base_y + 2.0 * math.sin(bob * 1.8)


def on_interact_request(px, py):
    dx = self.x - px
    dy = self.y - py
    if dx * dx + dy * dy > 110.0 * 110.0:
        return
    emit("npc_talk", self.props.get("kind", "elder"))
'''


DMG_NUM_SCRIPT = r'''
SLOT = {slot}
DUR = 0.75


def on_start():
    self.visible = False


def on_update(dt):
    life = game.get("dmg{slot}_life", 0.0) - dt
    game.set("dmg{slot}_life", life)
    if life <= 0.0:
        self.visible = False
        return
    t = 1.0 - life / DUR
    self.x = game.get("dmg{slot}_x", 0.0)
    self.y = game.get("dmg{slot}_y", 0.0) - 56.0 * t - 10.0 * t * t
    self.text = game.get("dmg{slot}_txt", "")
    self.text_color = game.get("dmg{slot}_col", (255, 255, 255))
    self.visible = True
'''


# ─────────────────────────────────────────────────────────────────────────────
# The manager - owns state, the day/night Gloom, beacons, HUD, minimap,
# compass, dialogue, shop and the win/lose flow.
# ─────────────────────────────────────────────────────────────────────────────

MANAGER_SCRIPT = r'''
MAX_LEVEL = 15
XP_BASE = 40
DAY_SECONDS = 150.0          # one full day
DMG_SLOTS = {dmg_slots}
ADVANCE_KEYS = {advance_keys}
MAP_W = {map_w}
MAP_H = {map_h}
BEACONS = __BEACONS__
REGIONS = __REGIONS__

DIALOGUE = {
    "elder": [
        "Elder Maro: The sun never rose again, wayfarer.",
        "Elder Maro: Only the four Beacons keep the Gloom from swallowing us.",
        "Elder Maro: Light them, and the vale breathes. Fail, and it does not.",
    ],
    "healer": [
        "Mender Sibe: Sit. Let me close those wounds.",
        "Mender Sibe: Keep your embers close - the dark is hungry tonight.",
    ],
    "shop": ["Trader Quill: Coin for steel, friend. Step up."],
    "beacon": [
        "The old stone drinks your light.",
        "Somewhere far off, a stretch of the vale remembers colour.",
    ],
    "gate": [
        "All four Beacons burn. The Gloomheart has felt it.",
        "To the north it stirs. Go, and end this.",
    ],
    "boss": [
        "Gloomheart: YOU LIT THEM. STILL THE NIGHT COMES FOR YOU.",
    ],
}

SHOP_ITEMS = [
    {"key": "1", "name": "Potion",       "base": 16, "kind": "potion"},
    {"key": "2", "name": "Temper blade", "base": 45, "kind": "blade"},
    {"key": "3", "name": "Ward plate",   "base": 50, "kind": "armor"},
]

OVERLAY_WIDGETS = [
    "TitlePanel", "TitleMain", "TitleSub", "TitleRecord", "TitleHint",
    "BossPanel", "BossName", "BossBar",
    "DialoguePanel", "DialogueText", "DialogueMore",
    "ShopPanel", "ShopTitle", "ShopItem0", "ShopItem1", "ShopItem2", "ShopHint",
    "WinPanel", "WinTitle", "WinTime", "WinStats", "WinHint",
    "DeadPanel", "DeadTitle", "DeadStats", "DeadHint",
]

REGION_TINT = {
    "Whispering Woods": ((30, 62, 44), (44, 96, 60)),
    "Frostmoor":        ((150, 162, 178), (206, 216, 232)),
    "Ashen Waste":      ((122, 106, 76), (168, 146, 104)),
    "Gloomfen":         ((44, 72, 68), (62, 104, 94)),
    "Hearthvale":       ((92, 120, 74), (128, 158, 96)),
}


def on_start():
    game.set("state", "play")
    game.set("title_up", True)
    game.set("max_hp", 100)
    game.set("hp", 100)
    game.set("damage", 10)
    game.set("level", 1)
    game.set("xp", 0)
    game.set("xp_next", XP_BASE)
    game.set("gold", 0)
    game.set("potions", 2)
    game.set("embers", 0)
    game.set("kills", 0)
    game.set("hour", 7.0)
    game.set("day", 1)
    game.set("night", 0)
    game.set("beacons_lit", 0)
    game.set("boss_ready", False)
    game.set("boss_down", False)
    game.set("boss_max", 0)
    game.set("boss_hp", 0)
    game.set("toast", "")
    game.set("toast_life", 0.0)
    game.set("lines", [])
    game.set("line_idx", 0)
    game.set("dialogue", 0)
    game.set("shop_open", False)
    game.set("region", "Hearthvale")
    for b in BEACONS:
        game.set("lit_" + b[0], False)
    for i in range(DMG_SLOTS):
        game.set("dmg%d_life" % i, 0.0)
    _hide_all_overlays()
    _sync_hud()
    _show_overlay("title")


def _label(name, text, color=(255, 255, 255), size=18, align="left", visible=None):
    o = world.find(name)
    if o is not None:
        o.text = text
        o.text_color = color
        o.font_size = size
        o.align = align
        if visible is not None:
            o.visible = visible
    return o


def _show(name, vis):
    o = world.find(name)
    if o is not None:
        o.visible = vis


def _hide_all_overlays():
    for n in OVERLAY_WIDGETS:
        _show(n, False)


def _toast(msg, color=(255, 235, 170), life=2.2):
    game.set("toast", msg)
    game.set("toast_col", color)
    game.set("toast_life", life)
    _label("Toast", msg, color, 23, "center", visible=True)


def _popup(wx, wy, amount, color):
    slot = game.get("dmg_next", 0)
    game.set("dmg_next", (slot + 1) % DMG_SLOTS)
    cam = world.camera
    z = cam.zoom
    if z <= 0.0:
        z = 1.0
    game.set("dmg%d_life" % slot, 0.75)
    game.set("dmg%d_x" % slot, (wx - cam.x) * z - 22.0)
    game.set("dmg%d_y" % slot, (wy - cam.y) * z)
    game.set("dmg%d_txt" % slot, str(int(amount)))
    game.set("dmg%d_col" % slot, color)


def _sync_hud():
    hp = game.get("hp", 100)
    mx = game.get("max_hp", 100)
    b = world.find("HPBar")
    if b is not None:
        b.value = float(hp)
        b.max_value = float(mx)
    b = world.find("XPBar")
    if b is not None:
        b.value = float(game.get("xp", 0))
        b.max_value = float(game.get("xp_next", XP_BASE))
    _label("StatLabel",
           "LV %d   %d/%d HP   %dg   %d embers   x%d potions"
           % (game.get("level", 1), int(hp), int(mx), game.get("gold", 0),
              game.get("embers", 0), game.get("potions", 0)),
           (255, 240, 210), 19)
    _label("BeaconLabel", "Beacons lit   %d / 4" % game.get("beacons_lit", 0),
           (255, 214, 130), 19, "left")


def _sync_boss():
    b = world.find("BossBar")
    if b is not None:
        b.value = float(game.get("boss_hp", 0))
        b.max_value = float(max(1, game.get("boss_max", 0)))


# ── Day / night Gloom ────────────────────────────────────────────────────────

def _update_gloom(dt):
    day = game.get("day", 1)
    hour = game.get("hour", 7.0) + dt * (24.0 / DAY_SECONDS)
    while hour >= 24.0:
        hour = hour - 24.0
        day = day + 1
    game.set("hour", hour)
    game.set("day", day)
    base = 0.5 + 0.5 * math.cos((hour / 24.0) * 6.283185307)
    lit = game.get("beacons_lit", 0)
    dark = max(0.0, base - 0.05 * lit)
    panel = world.find("GloomPanel")
    if panel is not None:
        panel.alpha = int(dark * 158)
        panel.bg_color = (8, 10, 28)
    game.set("night", 1 if base > 0.5 else 0)
    hh = int(hour)
    mm = int((hour - hh) * 60.0)
    _label("ClockLabel", "Day %d   %02d:%02d   %s"
           % (day, hh, mm, "NIGHT" if base > 0.5 else "day"),
           (150, 200, 255) if base > 0.5 else (255, 226, 150), 16, "right")


# ── Region, minimap, compass ─────────────────────────────────────────────────

def _region_at(x, y):
    for r in REGIONS:
        if x >= r[1] and x <= r[1] + r[3] and y >= r[2] and y <= r[2] + r[4]:
            return r[0]
    return "The Open Vale"


def _update_map():
    p = world.find("Player")
    if p is None:
        return
    px = p.x + p.width * 0.5
    py = p.y + p.height * 0.5
    reg = _region_at(px, py)
    if reg != game.get("region", ""):
        game.set("region", reg)
        _label("RegionLabel", reg, (230, 236, 255), 20, "right")
    # Minimap rect: MiniMap panel at (856,8,156,112)
    ox, oy, ow, oh = 860.0, 30.0, 148.0, 86.0
    o = world.find("MapPlayer")
    if o is not None:
        o.x = ox + (px / MAP_W) * ow - 3.0
        o.y = oy + (py / MAP_H) * oh - 3.0
    for i, b in enumerate(BEACONS):
        o = world.find("MapBeacon%d" % i)
        if o is not None:
            o.x = ox + (b[1] / MAP_W) * ow - 3.0
            o.y = oy + (b[2] / MAP_H) * oh - 3.0
    # Compass to the nearest unlit beacon.
    best = None
    bd = 1.0e18
    for b in BEACONS:
        if game.get("lit_" + b[0], False):
            continue
        dx = b[1] - px
        dy = b[2] - py
        d2 = dx * dx + dy * dy
        if d2 < bd:
            bd = d2
            best = b
    if best is None:
        # Point at the Gloomheart instead.
        dx = 2680.0 - px
        dy = 1240.0 - py
        d = math.sqrt(dx * dx + dy * dy)
        _label("Compass", "The Gloomheart waits to the %s   %dm"
               % (_dir(dx, dy), int(d / 10.0)), (255, 150, 140), 17, "right")
    else:
        dx = best[1] - px
        dy = best[2] - py
        d = math.sqrt(dx * dx + dy * dy)
        _label("Compass", "Beacon - %s: %s   %dm"
               % (best[3], _dir(dx, dy), int(d / 10.0)),
               (255, 226, 150), 17, "right")


def _dir(dx, dy):
    a = math.atan2(-dy, dx)
    deg = (math.degrees(a) + 360.0) % 360.0
    dirs = ["E", "NE", "N", "NW", "W", "SW", "S", "SE"]
    return dirs[int((deg + 22.5) % 360.0) // 45 % 8]


# ── Dialogue ─────────────────────────────────────────────────────────────────

def _say(key):
    lines = DIALOGUE.get(key)
    if not lines:
        return
    game.set("lines", lines)
    game.set("line_idx", 0)
    game.set("dialogue", 1)
    world.input_locked = True
    _label("DialogueText", lines[0], (255, 255, 255), 19, visible=True)
    _label("DialogueMore", "E / Enter - continue", (165, 170, 195), 15,
           "right", visible=True)
    _show("DialoguePanel", True)


def _advance_dialogue():
    lines = game.get("lines", [])
    i = game.get("line_idx", 0) + 1
    if i >= len(lines):
        game.set("dialogue", 0)
        world.input_locked = game.get("shop_open", False)
        _show("DialoguePanel", False)
        _show("DialogueText", False)
        _show("DialogueMore", False)
        return
    game.set("line_idx", i)
    _label("DialogueText", lines[i], (255, 255, 255), 19)


# ── Shop ─────────────────────────────────────────────────────────────────────

def _price(it):
    if it["kind"] == "blade":
        return it["base"] + 35 * game.get("blade_lv", 0)
    if it["kind"] == "armor":
        return it["base"] + 40 * game.get("armor_lv", 0)
    return it["base"]


def _refresh_shop():
    gold = game.get("gold", 0)
    for i in range(3):
        o = world.find("ShopItem%d" % i)
        if o is None:
            continue
        it = SHOP_ITEMS[i]
        cost = _price(it)
        o.text = "[%s] %s  -  %dg%s" % (
            it["key"], it["name"], cost,
            "" if gold >= cost else "   (need more gold)")
        o.text_color = (255, 235, 170) if gold >= cost else (152, 132, 132)
        o.visible = True


def _open_shop():
    game.set("shop_open", True)
    world.input_locked = True
    _label("ShopTitle", "Trader Quill", (255, 214, 150), 22, "left",
           visible=True)
    _show("ShopPanel", True)
    _show("ShopHint", True)
    _refresh_shop()


def _close_shop():
    game.set("shop_open", False)
    world.input_locked = game.get("dialogue", 0) > 0
    _show("ShopPanel", False)
    _show("ShopTitle", False)
    _show("ShopHint", False)
    for i in range(3):
        _show("ShopItem%d" % i, False)


def _buy(it):
    gold = game.get("gold", 0)
    cost = _price(it)
    if gold < cost:
        _toast("Not enough gold.", (255, 150, 150), 1.2)
        return
    game.set("gold", gold - cost)
    if it["kind"] == "potion":
        game.set("potions", game.get("potions", 0) + 1)
        _toast("Bought a Potion.", (170, 255, 190))
    elif it["kind"] == "blade":
        game.set("blade_lv", game.get("blade_lv", 0) + 1)
        game.set("damage", game.get("damage", 10) + 3)
        _toast("Your blade bites deeper.  (+3 damage)", (255, 210, 130))
    else:
        game.set("armor_lv", game.get("armor_lv", 0) + 1)
        mx = game.get("max_hp", 100) + 20
        game.set("max_hp", mx)
        game.set("hp", mx)
        _toast("Your ward holds.  (+20 max HP, healed)", (170, 220, 255))
    _sync_hud()
    _refresh_shop()


# ── Per-frame ────────────────────────────────────────────────────────────────

def on_update(dt):
    tl = game.get("toast_life", 0.0)
    if tl > 0.0:
        tl = tl - dt
        game.set("toast_life", tl)
        _show("Toast", tl > 0.0)

    if game.get("title_up", False):
        title = world.find("TitlePanel")
        if title is not None and title.visible:
            if (input.key("left") or input.key("right")
                    or input.key("up") or input.key("down")
                    or input.pressed("e") or input.mouse_button(1)):
                _dismiss_title()
        return

    _update_gloom(dt)

    if game.get("state", "play") != "play":
        return

    _update_map()

    if game.get("dialogue", 0) > 0:
        return
    if game.get("shop_open", False):
        return
    _sync_hud()


def on_global_click(button, x, y):
    if button != 1:
        return
    if game.get("title_up", False):
        _dismiss_title()
        return
    if game.get("state", "play") == "play" and game.get("dialogue", 0) > 0:
        _advance_dialogue()


def on_keydown(key):
    if game.get("title_up", False):
        _dismiss_title()
        return
    if game.get("state", "play") != "play":
        if key == "r":
            world.restart()
        return
    if game.get("dialogue", 0) > 0:
        if key in ADVANCE_KEYS:
            _advance_dialogue()
        elif key == "escape":
            game.set("dialogue", 0)
            world.input_locked = game.get("shop_open", False)
            _show("DialoguePanel", False)
            _show("DialogueText", False)
            _show("DialogueMore", False)
        return
    if game.get("shop_open", False):
        if key == "escape":
            _close_shop()
            return
        for i in range(3):
            if key == SHOP_ITEMS[i]["key"]:
                _buy(SHOP_ITEMS[i])
                return


# ── Events ───────────────────────────────────────────────────────────────────

def on_player_hurt(amount):
    hp = game.get("hp", 100) - int(amount)
    game.set("hp", hp)
    _sync_hud()
    if hp <= 0 and game.get("state", "play") == "play":
        _defeat()


def on_hit_player(amount, sx, sy):
    _popup(sx, sy, amount, (255, 112, 112))


def on_use_potion():
    if game.get("potions", 0) <= 0:
        _toast("No potions left.", (255, 150, 150), 1.2)
        return
    if game.get("hp", 0) >= game.get("max_hp", 100):
        _toast("Already at full health.", (200, 200, 200), 1.2)
        return
    game.set("potions", game.get("potions", 0) - 1)
    heal = 45 + 3 * game.get("level", 1)
    hp = min(game.get("max_hp", 100), game.get("hp", 0) + heal)
    game.set("hp", hp)
    _toast("+%d HP" % heal, (170, 255, 190))
    _sync_hud()


def on_enemy_hurt(sx, sy, amount, is_boss):
    _popup(sx, sy, amount, (255, 180, 110) if is_boss else (255, 235, 170))


def on_enemy_died(xp, gold, sx, sy):
    game.set("xp", game.get("xp", 0) + int(xp))
    game.set("gold", game.get("gold", 0) + int(gold))
    game.set("kills", game.get("kills", 0) + 1)
    _toast("+%dg   +%d XP" % (int(gold), int(xp)), (255, 230, 150), 1.2)
    _check_level()
    _sync_hud()


def _check_level():
    lv = game.get("level", 1)
    if lv >= MAX_LEVEL:
        return
    xp = game.get("xp", 0)
    nxt = game.get("xp_next", XP_BASE)
    if xp < nxt:
        return
    game.set("xp", xp - nxt)
    lv = lv + 1
    game.set("level", lv)
    game.set("xp_next", int(nxt * 1.42) + 8)
    game.set("damage", game.get("damage", 10) + 2)
    mx = game.get("max_hp", 100) + 12
    game.set("max_hp", mx)
    game.set("hp", mx)
    _toast("LEVEL %d!   +2 damage, +12 max HP" % lv, (255, 240, 130), 2.6)
    _sync_hud()


def on_chest_opened(kind, amount):
    amount = int(amount)
    if kind == "gold":
        game.set("gold", game.get("gold", 0) + amount)
        _toast("+%d gold" % amount, (255, 230, 150), 1.6)
    elif kind == "potion":
        game.set("potions", game.get("potions", 0) + 1)
        _toast("+1 Potion", (150, 255, 190), 1.6)
    else:
        game.set("embers", game.get("embers", 0) + 3)
        game.set("damage", game.get("damage", 10) + 1)
        _toast("Ember cache:  +3 embers, +1 damage", (255, 170, 120), 2.2)
    _sync_hud()


def on_ember_collected(wx, wy):
    game.set("embers", game.get("embers", 0) + 1)
    _popup(wx, wy, 1, (255, 200, 120))
    _sync_hud()


def on_npc_talk(kind):
    if game.get("dialogue", 0) > 0 or game.get("shop_open", False):
        return
    if kind == "elder":
        _say("gate" if game.get("beacons_lit", 0) >= 4 else "elder")
    elif kind == "shop":
        _open_shop()
    elif kind == "healer":
        mx = game.get("max_hp", 100)
        if game.get("hp", 0) < mx:
            game.set("hp", mx)
            _toast("Mender Sibe heals you fully.", (170, 220, 255), 1.6)
        _say("healer")


def on_beacon_lit(region, boon):
    # boon is baked per beacon; the beacon passes its region; find its key.
    for b in BEACONS:
        if b[3] == region and not game.get("lit_" + b[0], False):
            game.set("lit_" + b[0], True)
            break
    lit = game.get("beacons_lit", 0) + 1
    game.set("beacons_lit", lit)
    if boon == "armor":
        mx = game.get("max_hp", 100) + 25
        game.set("max_hp", mx)
        game.set("hp", mx)
        gain = "+25 max HP"
    elif boon == "speed":
        game.set("damage", game.get("damage", 10) + 4)
        heal = game.get("max_hp", 100)
        game.set("hp", heal)
        gain = "+4 damage, fully healed"
    else:
        game.set("damage", game.get("damage", 10) + 3)
        game.set("max_hp", game.get("max_hp", 100) + 10)
        gain = "+3 damage, +10 max HP"
    tint = REGION_TINT.get(_region_name_for_boon(region))
    if tint is not None:
        slab = world.find(_slab_name_for_region(region))
        if slab is not None:
            slab.color = tint[1]
    game.set("xp", game.get("xp", 0) + 40)
    _check_level()
    _toast("%s Beacon lit!   %s" % (region, gain), (255, 230, 150), 3.0)
    _sync_hud()
    if game.get("beacons_lit", 0) >= 4 and not game.get("boss_ready", False):
        game.set("boss_ready", True)
        _say("gate")
    else:
        _say("beacon")


def _region_name_for_boon(region):
    return region


def _slab_name_for_region(region):
    return region.replace(" ", "") + "Floor"


def on_boss_awake(mx, hp):
    game.set("boss_max", mx)
    game.set("boss_hp", hp)
    _sync_boss()
    _show("BossPanel", True)
    _show("BossName", True)
    _show("BossBar", True)
    _say("boss")


def on_boss_phase(n):
    _toast("The Gloomheart shifts - phase %d!" % n, (255, 130, 200), 2.0)


def on_boss_health(mx, hp):
    game.set("boss_max", mx)
    game.set("boss_hp", max(0, hp))
    _sync_boss()


def on_boss_slam(sx, sy):
    world.create_part(sx - 14.0, sy - 14.0, 28, 28, name="Shockwave",
                      color=(150, 110, 220), collidable=False,
                      physics_enabled=False, z_index=3,
                      script=__SHOCKWAVE_SRC__)


def on_boss_defeated(sx, sy):
    if game.get("boss_down", False):
        return
    game.set("boss_down", True)
    game.set("state", "win")
    game.set("dialogue", 0)
    world.input_locked = False
    _hide_all_overlays()
    p = world.find("Player")
    if p is not None:
        p.visible = True
    lv = game.get("level", 1)
    elapsed = time.elapsed
    best = save.get("gloamreach_best_time", 0.0)
    if best <= 0.0 or elapsed < best:
        save.set("gloamreach_best_time", elapsed)
        _label("WinTime", "Cleared in %s   (new best)" % _fmt(elapsed),
               (255, 240, 180), 22, "center", visible=True)
    else:
        _label("WinTime", "Cleared in %s     best %s"
               % (_fmt(elapsed), _fmt(best)), (200, 220, 200), 22, "center",
               visible=True)
    _label("WinStats",
           "Level %d    %d foes    %d embers    %d Beacons"
           % (lv, game.get("kills", 0), game.get("embers", 0),
              game.get("beacons_lit", 0)), (220, 230, 220), 20, "center",
           visible=True)
    _show("WinTitle", True)
    _show("WinPanel", True)
    _show("WinHint", True)
    _toast("The vale wakes.", (255, 240, 200), 4.0)


def _fmt(t):
    m = int(t // 60)
    s = int(t % 60)
    if m > 0:
        return "%dm %02ds" % (m, s)
    return "%.1fs" % s


def _defeat():
    game.set("state", "dead")
    game.set("dialogue", 0)
    world.input_locked = False
    _hide_all_overlays()
    p = world.find("Player")
    if p is not None:
        p.visible = False
    _label("DeadStats",
           "You fell in %s at level %d after %d kills."
           % (game.get("region", "the vale"), game.get("level", 1),
              game.get("kills", 0)), (205, 195, 195), 20, "center", visible=True)
    _show("DeadPanel", True)
    _show("DeadTitle", True)
    _show("DeadHint", True)


def _dismiss_title():
    game.set("title_up", False)
    _show_overlay("")


def _show_overlay(which):
    for n in ("TitlePanel", "TitleMain", "TitleSub", "TitleRecord",
              "TitleHint"):
        _show(n, which == "title")
    _show("WinPanel", which == "win")
    _show("DeadPanel", which == "dead")
    if which == "title":
        best = save.get("gloamreach_best_time", 0.0)
        if best > 0.0:
            _label("TitleRecord", "Best clear  %s" % _fmt(best),
                   (180, 190, 215), 18, "center")
        else:
            _label("TitleRecord",
                   "The vale is unlit. Only you can change that.",
                   (180, 190, 215), 18, "center")
'''

MANAGER_SCRIPT = MANAGER_SCRIPT.replace("{dmg_slots}", str(DMG_SLOTS))
MANAGER_SCRIPT = MANAGER_SCRIPT.replace("{map_w}", str(MAP_W))
MANAGER_SCRIPT = MANAGER_SCRIPT.replace("{map_h}", str(MAP_H))
MANAGER_SCRIPT = MANAGER_SCRIPT.replace("{advance_keys}", repr(ADVANCE_KEYS))
MANAGER_SCRIPT = MANAGER_SCRIPT.replace("__SHOCKWAVE_SRC__", repr(SHOCKWAVE_SCRIPT))

DMG_NUM_SCRIPTS = [DMG_NUM_SCRIPT.replace("{slot}", str(i))
                   for i in range(DMG_SLOTS)]


# ─────────────────────────────────────────────────────────────────────────────
# Map layout
# ─────────────────────────────────────────────────────────────────────────────

# (name, x, y, w, h, base_color, lit_color)
BIOMES = [
    ("GroundBase", 0, 0, MAP_W, MAP_H, (54, 74, 56), (54, 74, 56), -100),
    ("WhisperingWoodsFloor", 120, 160, 1780, 3280, (30, 62, 44), (44, 96, 60), -99),
    ("FrostmoorFloor", 1980, 120, 1520, 780, (150, 162, 178), (206, 216, 232), -98),
    ("AshenWasteFloor", 1980, 2680, 1640, 820, (122, 106, 76), (168, 146, 104), -97),
    ("GloomfenFloor", 3320, 880, 1760, 1960, (44, 72, 68), (62, 104, 94), -96),
    ("HearthvaleFloor", 2040, 1620, 920, 760, (92, 120, 74), (128, 158, 96), -95),
]

# Roads (pale dirt)
ROADS = [
    ("RoadWest", 1780, 1760, 340, 64),
    ("RoadNorth", 2620, 880, 64, 800),
    ("RoadSouth", 2620, 2320, 64, 420),
    ("RoadEast", 2960, 1810, 400, 64),
    ("RoadVillage", 2380, 1760, 300, 64),
]

# Region slabs referenced by the manager (name -> the Part above).
BIOME_NAMES = {b[0]: b for b in BIOMES}

BEACONS = [
    ("Whispering Woods", 950, 1800, "Whispering Woods", "damage"),
    ("Frostmoor", 2760, 470, "Frostmoor", "armor"),
    ("Ashen Waste", 2760, 3120, "Ashen Waste", "blade"),
    ("Gloomfen", 4160, 1850, "Gloomfen", "utility"),
]
# Manager wants (key, x, y, region). Rebuild from the tuple above.
BEACON_DATA = [(b[0], b[1], b[2], b[3]) for b in BEACONS]

REGION_DATA = [
    ("Whispering Woods", 120, 160, 1780, 3280),
    ("Frostmoor", 1980, 120, 1520, 780),
    ("Ashen Waste", 1980, 2680, 1640, 820),
    ("Gloomfen", 3320, 880, 1760, 1960),
    ("Gloomheart Spire", 2320, 900, 700, 620),
    ("Hearthvale", 2040, 1620, 920, 760),
]

MANAGER_SCRIPT = MANAGER_SCRIPT.replace("__BEACONS__", repr(BEACON_DATA))
MANAGER_SCRIPT = MANAGER_SCRIPT.replace("__REGIONS__", repr(REGION_DATA))

# Solid walls (x,y,w,h)
WALLS = [
    # world border
    (0, 0, MAP_W, 40), (0, MAP_H - 40, MAP_W, 40),
    (0, 0, 40, MAP_H), (MAP_W - 40, 0, 40, MAP_H),
    # Gloomheart Spire arena (doorway on the south wall)
    (2320, 900, 700, 36), (2320, 900, 36, 560), (2984, 900, 36, 560),
    (2320, 1424, 260, 36), (2780, 1424, 240, 36),
    # Hearthvale huts
    (2160, 1700, 180, 120), (2600, 1700, 180, 120),
    (2160, 2050, 220, 120), (2660, 2050, 200, 110),
]

TREES = [
    (300, 400), (620, 700), (260, 1100), (800, 1300), (1150, 500),
    (1450, 900), (1300, 1500), (700, 2000), (400, 2400), (1000, 2500),
    (1500, 2100), (1650, 1300), (900, 3000), (500, 3100), (1300, 3050),
    (1700, 2600), (1750, 400), (1100, 1700), (200, 1600), (1550, 3200),
]

ROCKS = [
    (2150, 2900), (2350, 3000), (2600, 2850), (2900, 3050), (3200, 2900),
    (3400, 3100), (2500, 3300), (3000, 2750), (3550, 2750),
]

FROST_ROCKS = [(2200, 300), (2500, 220), (2900, 300), (3200, 220), (3400, 500)]


CHESTS = [
    ("Chest1", 1400, 2100, "gold", 30),
    ("Chest2", 600, 900, "gold", 25),
    ("Chest3", 2700, 300, "potion", 1),
    ("Chest4", 3100, 3050, "gold", 40),
    ("Chest5", 4100, 1300, "gold", 35),
    ("Chest6", 3500, 2500, "potion", 1),
    ("Chest7", 2450, 1780, "shard", 1),
    ("Chest8", 4600, 1800, "shard", 1),
]

EMBERS = [
    (500, 600), (900, 1200), (1600, 700), (1250, 1800), (350, 2000),
    (1600, 2800), (900, 3300), (2200, 220), (2900, 200), (3350, 350),
    (2200, 2850), (2600, 3300), (3300, 2950), (3600, 1200), (4200, 1000),
    (4400, 2200), (3800, 2700), (3900, 2000),
]

EMBER_POS = EMBERS

NPCS = [
    ("Elder Maro", 2460, 1900, "elder", "Elder Maro"),
    ("Trader Quill", 2680, 1980, "shop", "Trader Quill"),
    ("Mender Sibe", 2320, 2050, "healer", "Mender Sibe"),
]

# (name, x, y, kind, tier)
ENEMIES = [
    # Whispering Woods
    ("Wd1", 500, 600, "shade", 1), ("Wd2", 900, 1200, "hound", 1),
    ("Wd3", 1300, 800, "shade", 1), ("Wd4", 700, 1700, "wisp", 2),
    ("Wd5", 400, 2200, "hound", 2), ("Wd6", 1200, 2500, "shade", 2),
    ("Wd7", 1600, 1600, "wisp", 2), ("Wd8", 900, 3000, "shade", 3),
    ("Wd9", 300, 2900, "hound", 3), ("Wd10", 1650, 3000, "wisp", 3),
    # Frostmoor
    ("Fr1", 2250, 350, "wisp", 2), ("Fr2", 2700, 300, "hound", 2),
    ("Fr3", 3150, 400, "shade", 2), ("Fr4", 3400, 700, "wisp", 3),
    # Ashen Waste
    ("As1", 2200, 2950, "shade", 2), ("As2", 2600, 3100, "hound", 3),
    ("As3", 3050, 2950, "shade", 3), ("As4", 3450, 3100, "wisp", 3),
    ("As5", 2700, 3300, "hound", 3), ("As6", 3200, 2850, "shade", 3),
    # Gloomfen
    ("Gf1", 3600, 1100, "wisp", 2), ("Gf2", 4000, 1400, "shade", 3),
    ("Gf3", 3700, 1800, "wisp", 3), ("Gf4", 4300, 2100, "hound", 3),
    ("Gf5", 3900, 2500, "shade", 3), ("Gf6", 4600, 1700, "wisp", 3),
]


def add_part(world, name, x, y, w, h, color, *, shape="rectangle",
             collidable=True, physics=False, z=0, script=None, tags=(),
             trigger=False, props=None, visible=True):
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
        setattr(tag, "tag" if i == 0 else f"tag{i + 1}", t)
        p.components.add(tag)
    if trigger:
        c = ColliderComponent()
        c.is_trigger = True
        p.components.add(c)
    for k, v in (props or {}).items():
        p.props[k] = {"value": v, "type": type(v).__name__,
                      "label": k, "default": v}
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
    lb.wrap = False
    world.objects.append(lb)
    return lb


def add_panel(world, name, x, y, w, h, *, bg=(20, 20, 30), alpha=232,
              border=(70, 70, 92), visible=True):
    pn = UIPanel(name=name, x=x, y=y, width=w, height=h)
    pn.bg_color = bg
    pn.alpha = alpha
    pn.border_color = border
    pn.border_width = 2
    pn.clip_children = False
    pn.visible = visible
    world.objects.append(pn)
    return pn


def add_dot(world, name, color, visible=True, size=6):
    pn = UIPanel(name=name, x=0, y=0, width=size, height=size)
    pn.bg_color = color
    pn.alpha = 255
    pn.border_width = 0
    pn.clip_children = False
    pn.visible = visible
    world.objects.append(pn)
    return pn


def add_bar(world, name, x, y, w, h, *, color=(200, 70, 70),
            low=(220, 60, 60), mid=(220, 180, 40), show_text=True,
            visible=True):
    b = UIBar(name=name, x=x, y=y, width=w, height=h)
    b.color = color
    b.low_color = low
    b.mid_color = mid
    b.show_text = show_text
    b.value = 100.0
    b.max_value = 100.0
    b.visible = visible
    world.objects.append(b)
    return b


def build_world():
    world = World()
    world.gravity = 0.0

    cam = world.objects[0]
    cam.follow_target = "Player"
    cam.follow_speed = 5.5
    cam.deadzone_w = 90
    cam.deadzone_h = 90
    cam.bounds_enabled = True
    cam.bounds_x = 0.0
    cam.bounds_y = 0.0
    cam.bounds_w = float(MAP_W)
    cam.bounds_h = float(MAP_H)
    cam.zoom = CAM_ZOOM

    # ── Terrain ────────────────────────────────────────────────────────────
    for name, x, y, w, h, base, lit, z in BIOMES:
        add_part(world, name, x, y, w, h, base, collidable=False, z=z)

    for name, x, y, w, h in ROADS:
        add_part(world, name, x, y, w, h, (120, 108, 84), collidable=False,
                 z=-94)

    for i, (x, y) in enumerate(TREES, start=1):
        add_part(world, f"Tree{i}", x, y, 54, 68, (40, 96, 54),
                 shape="circle", z=8)
        add_part(world, f"Trunk{i}", x + 21, y + 46, 12, 26, (78, 56, 38),
                 z=7)

    for i, (x, y) in enumerate(ROCKS, start=1):
        add_part(world, f"Rock{i}", x, y, 46, 40, (122, 118, 112),
                 shape="hexagon", z=4)

    for i, (x, y) in enumerate(FROST_ROCKS, start=1):
        add_part(world, f"FrostRock{i}", x, y, 44, 46, (198, 206, 220),
                 shape="hexagon", z=4)

    for i, (x, y, w, h) in enumerate(WALLS, start=1):
        add_part(world, f"Wall{i}", x, y, w, h, (70, 60, 58), z=1)

    # ── Player ─────────────────────────────────────────────────────────────
    add_part(world, "Player", 2500, 1900, 34, 40, (250, 214, 130),
             physics=True, z=5, script=PLAYER_SCRIPT, tags=("player",))

    # ── Beacons ────────────────────────────────────────────────────────────
    for i, (key, x, y, region, boon) in enumerate(BEACONS):
        glow = add_part(world, f"BeaconGlow{i}", x - 60, y - 60, 156, 156,
                        (120, 110, 70), shape="circle", collidable=False, z=2)
        glow.color = (70, 70, 84)
        add_part(world, f"Beacon{i}", x, y, 44, 60, (86, 86, 104), z=6,
                 collidable=False, script=BEACON_SCRIPT,
                 props={"region": region, "boon": boon,
                        "glow_name": f"BeaconGlow{i}"})
        tag = add_label(world, f"TagBeacon{i}", x - 60, y - 74, 164, 22,
                        region, size=14, color=(255, 226, 150), align="center")
        world.attach_ui(tag.name, f"Beacon{i}", anchor="above", offset_y=-8)

    # ── NPCs ───────────────────────────────────────────────────────────────
    for nm, x, y, kind, title in [("Elder", 2400, 1800, "elder", "Elder Maro"),
                                  ("Merchant", 2620, 1800, "shop", "Trader Quill"),
                                  ("Healer", 2500, 2100, "healer", "Mender Sibe")]:
        add_part(world, nm, x, y, 34, 44,
                 {"elder": (140, 130, 220), "shop": (240, 170, 90),
                  "healer": (150, 220, 190)}[kind],
                 collidable=False, z=5, script=NPC_SCRIPT, props={"kind": kind})
        tag = add_label(world, f"Tag_{nm}", x - 40, y - 46, 120, 22, title,
                        size=14, color=(235, 235, 255), align="center")
        world.attach_ui(tag.name, nm, anchor="above", offset_y=-6)

    # ── Treasure + embers ──────────────────────────────────────────────────
    for name, x, y, kind, amount in CHESTS:
        add_part(world, name, x, y, 42, 34, (176, 128, 58), z=4,
                 script=CHEST_SCRIPT, props={"loot": kind, "amount": amount})
        mark = add_label(world, f"Mark_{name}", x - 20, y - 44, 80, 22, "?",
                         size=20, color=(255, 226, 120), align="center")
        world.attach_ui(mark.name, name, anchor="above", offset_y=-4)

    for i, (x, y) in enumerate(EMBER_POS, start=1):
        add_part(world, f"Ember{i}", x, y, 16, 16, (255, 176, 74),
                 shape="circle", collidable=False, z=5, script=EMBER_SCRIPT,
                 props={"wx": float(x), "wy": float(y)})

    # ── Monsters ───────────────────────────────────────────────────────────
    for name, x, y, kind, tier in ENEMIES:
        col = {"shade": (96, 86, 168), "hound": (196, 120, 88),
               "wisp": (150, 170, 220)}[kind]
        shp = "circle" if kind == "wisp" else "rectangle"
        add_part(world, name, x, y, 36, 36, col, shape=shp, physics=True, z=5,
                 script=ENEMY_SCRIPT, tags=("enemy",),
                 props={"kind": kind, "tier": int(tier),
                        "hx": float(x), "hy": float(y)})

    # ── The boss ───────────────────────────────────────────────────────────
    add_part(world, "Gloomheart", 2680, 1120, 108, 120, (150, 60, 55),
             physics=True, z=6, script=BOSS_SCRIPT, tags=("enemy", "boss"))

    # ── World script ───────────────────────────────────────────────────────
    mgr = world.add_world_script(name="GameManager")
    mgr.script = MANAGER_SCRIPT

    _build_hud(world)
    return world


def _build_hud(world):
    # The Gloom overlay goes in first so the whole HUD rides above it.
    add_panel(world, "GloomPanel", 0, 0, 1020, 628, bg=(8, 10, 28), alpha=0,
              border=(8, 10, 28))

    add_panel(world, "HudPanel", 10, 8, 330, 96, bg=(18, 18, 26), alpha=196)
    add_bar(world, "HPBar", 22, 18, 306, 22,
            color=(196, 62, 62), low=(226, 54, 54), mid=(216, 168, 44))
    add_bar(world, "XPBar", 22, 46, 306, 10,
            color=(96, 150, 236), low=(96, 150, 236), mid=(96, 150, 236),
            show_text=False)
    add_label(world, "StatLabel", 22, 60, 440, 22, "", size=19,
              color=(255, 240, 210))
    add_label(world, "BeaconLabel", 14, 108, 300, 24, "Beacons lit   0 / 4",
              size=19, color=(255, 214, 130))
    add_label(world, "RegionLabel", 14, 134, 300, 24, "Hearthvale", size=20,
              color=(230, 236, 255))
    add_label(world, "Compass", 14, 162, 560, 24, "", size=18,
              color=(190, 220, 255))

    # Minimap (top-right)
    add_panel(world, "MiniMap", 856, 8, 156, 112, bg=(12, 14, 22), alpha=210)
    add_label(world, "MiniMapTitle", 856, 12, 156, 18, "THE VALE", size=14,
              color=(180, 190, 215), align="center")
    for i in range(4):
        add_dot(world, f"MapBeacon{i}", (90, 90, 110), size=7)
    add_dot(world, "MapPlayer", (255, 255, 255))

    add_label(world, "ClockLabel", 700, 128, 312, 22, "Day 1   07:00   day",
              size=16, color=(255, 226, 150), align="right")

    add_label(world, "HintLabel", 14, 604, 900, 20,
              "WASD move   SHIFT sprint / dash   J or click attack   "
              "E talk / light   Q potion", size=15, color=(185, 192, 210))

    add_label(world, "Toast", 160, 560, 700, 30, "", size=23,
              color=(255, 235, 170), align="center", visible=False)

    # Dialogue
    add_panel(world, "DialoguePanel", 150, 462, 720, 116, bg=(16, 16, 24),
              alpha=240, visible=False)
    add_label(world, "DialogueText", 170, 476, 680, 70, "", size=19,
              visible=False)
    add_label(world, "DialogueMore", 170, 544, 680, 24, "", size=15,
              color=(190, 195, 215), align="right", visible=False)

    # Shop
    add_panel(world, "ShopPanel", 310, 170, 400, 230, bg=(24, 20, 16),
              alpha=242, visible=False)
    add_label(world, "ShopTitle", 330, 184, 360, 28, "Trader Quill", size=22,
              color=(255, 214, 150), visible=False)
    for i in range(3):
        add_label(world, f"ShopItem{i}", 330, 232 + i * 40, 360, 32, "",
                  size=19, color=(255, 235, 170), visible=False)
    add_label(world, "ShopHint", 330, 362, 360, 26, "Esc to leave", size=15,
              color=(180, 175, 168), visible=False)

    # Title
    add_panel(world, "TitlePanel", 190, 110, 640, 330, bg=(14, 14, 24),
              alpha=240)
    add_label(world, "TitleMain", 190, 140, 640, 70, "GLOAMREACH", size=52,
              color=(255, 200, 120), align="center")
    add_label(world, "TitleSub", 190, 220, 640, 140,
              "The sun is gone and the Gloom is rising.\n"
              "Roam the vale, light the four Beacons,\n"
              "and face what waits in the dark.",
              size=18, color=(225, 220, 235), align="center")
    add_label(world, "TitleRecord", 190, 368, 640, 26, "", size=18,
              color=(198, 206, 228), align="center")
    add_label(world, "TitleHint", 190, 400, 640, 26,
              "press any key, or click, to begin", size=16,
              color=(185, 185, 200), align="center")

    # Boss bar
    add_panel(world, "BossPanel", 320, 8, 380, 58, bg=(26, 12, 18), alpha=205,
              visible=False)
    add_label(world, "BossName", 320, 12, 380, 22, "THE GLOOMHEART", size=18,
              color=(255, 130, 200), align="center", visible=False)
    add_bar(world, "BossBar", 336, 38, 348, 18, color=(180, 60, 150),
            low=(180, 60, 150), mid=(180, 60, 150), show_text=False,
            visible=False)

    # Win
    add_panel(world, "WinPanel", 190, 150, 640, 260, bg=(16, 22, 20),
              alpha=242, visible=False)
    add_label(world, "WinTitle", 190, 176, 640, 60, "THE GLOOM LIFTS",
              size=42, color=(150, 240, 170), align="center", visible=False)
    add_label(world, "WinTime", 190, 250, 640, 30, "", size=22,
              color=(255, 240, 180), align="center", visible=False)
    add_label(world, "WinStats", 190, 292, 640, 30, "", size=20,
              color=(220, 230, 220), align="center", visible=False)
    add_label(world, "WinHint", 190, 340, 640, 26,
              "R to roam again", size=17, color=(190, 220, 200),
              align="center", visible=False)

    # Dead
    add_panel(world, "DeadPanel", 190, 160, 640, 250, bg=(24, 14, 18),
              alpha=242, visible=False)
    add_label(world, "DeadTitle", 190, 186, 640, 60, "THE DARK TAKES YOU",
              size=38, color=(255, 120, 120), align="center", visible=False)
    add_label(world, "DeadStats", 190, 262, 640, 60, "", size=20,
              color=(210, 200, 200), align="center", visible=False)
    add_label(world, "DeadHint", 190, 340, 640, 26, "R to rise again",
              size=17, color=(210, 180, 180), align="center", visible=False)

    # Damage numbers
    for i in range(DMG_SLOTS):
        lb = add_label(world, f"Dmg{i}", 0, 0, 120, 26, "", size=20,
                       color=(255, 255, 255), align="center", visible=False)
        lb.script = DMG_NUM_SCRIPTS[i]


def render_thumbnail(world, path, frames=120):
    _os = os.environ
    _os.setdefault("SDL_VIDEODRIVER", "dummy")
    _os.setdefault("SDL_AUDIODRIVER", "dummy")

    import pygame
    pygame.init()

    import builtins as _bt
    from game_config import GAME_WIDTH, GAME_HEIGHT
    from renderer import Renderer
    from physics import PhysicsEngine
    from scripting import ScriptRunner
    from game_state import GameState
    from time_tracker import TimeTracker
    from tween import TweenManager
    from timers import TimerManager

    physics = PhysicsEngine();  physics.start()
    tweens = TweenManager();    tweens.start()
    timers = TimerManager();    timers.start()
    time_tracker = TimeTracker()

    logs = []
    scripts = ScriptRunner(lambda *a, **k: logs.append(a))
    _bt._engine_physics = physics
    _bt._engine_tweens = tweens
    _bt._engine_timers = timers
    _bt._engine_save = None
    _bt._engine_game = GameState()
    _bt._engine_world = world
    _bt._engine_scripts = scripts
    _bt._engine_time = time_tracker

    scripts.start(world)

    cam = next((o for o in world.objects if o.object_type == "Camera"), None)

    def _step(n):
        for _ in range(n):
            scaled = time_tracker.tick(1 / 60)
            scripts.update(scaled)
            tweens.update(scaled)
            timers.update(scaled)
            physics.update(world, scaled, scripts)

    _step(frames)

    _bt._engine_game.set("title_up", False)
    for nm in ("TitlePanel", "TitleMain", "TitleSub", "TitleRecord",
               "TitleHint"):
        o = next((x for x in world.objects if x.name == nm), None)
        if o is not None:
            o.visible = False
    if cam is not None:
        pass
    _step(20)

    renderer = Renderer()
    if cam is not None:
        renderer.cam_x, renderer.cam_y, renderer.zoom = cam.update(
            1 / 60, world, GAME_WIDTH, GAME_HEIGHT)

    try:
        surface = pygame.Surface((GAME_WIDTH, GAME_HEIGHT))
        surface.fill((54, 74, 56))
        renderer.draw_objects(surface, pygame.Rect(0, 0, GAME_WIDTH, GAME_HEIGHT),
                              world, None, dt=1 / 60)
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
    world.save(OUT_PATH)
    print(f"Saved project -> {OUT_PATH}")
    print(f"  {len(world.objects)} objects, "
          f"{len(world.world_scripts)} world script(s)")
    try:
        render_thumbnail(world, os.path.join("projects", PROJECT_NAME + ".png"))
        print(f"  thumbnail -> projects/{PROJECT_NAME}.png")
    except Exception as e:
        print(f"  (thumbnail skipped: {e})")
    print(f"Play it:  python launcher.py   (click the {PROJECT_NAME} card)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
