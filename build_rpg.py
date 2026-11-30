"""
build_rpg.py — Builds "Emberfall", a top-down action RPG, as a Launcher project.

Run from the project root:
    python build_rpg.py

This constructs a World with the engine's own object/script API and saves it
to projects/Emberfall.json — exactly the format the Studio (engine.py) saves
and the Launcher (launcher.py) plays. After running this, open the Launcher
(python launcher.py) and click the "Emberfall" card.

The game:
    - Top-down explore / fight / loot loop across four regions: Emberfall
      village, the wheat fields, the hollow woods, and the Ember Cave where
      Grimlock the Ashen Warden waits.
    - 8-way movement, a directional sword swing, and a dash with i-frames.
    - Three enemy types that each telegraph before they commit to an attack
      (slime hop, skeleton lunge, wraith drift), plus a three-phase boss that
      slams shockwaves and calls up adds.
    - XP and levelling, gold, a shop, potions, treasure chests, and NPCs
      with dialogue.
    - HUD with HP/XP bars, a boss bar, floating damage numbers, and
      victory/defeat screens. Your best clear time is saved between runs.

All game logic lives in the engine's sandboxed script strings below, using
exactly the globals the engine injects (see SCRIPTING_GUIDE.md §3). The world
runs at zero gravity, so the physics engine is used only to stop the player
and the monsters from walking through walls.

Two sandbox rules shape the code below, and they are easy to trip over:
  * There is no `__import__` in the sandbox, so scripts can NEVER write
    `import math` — `math`, `random` and `pygame` are already globals.
  * A script can only write the whitelisted attributes listed in
    scripting.ObjectProxy.__setattr__, so anything a script needs to remember
    about itself lives in a module-level global or a declared prop, never in
    a new attribute bolted onto `self` from Python.
"""

import os
import sys

from world import World
from objects import Part
from ui_objects import UILabel, UIPanel, UIBar
from components import ColliderComponent, TagComponent

PROJECT_NAME = "Emberfall"
OUT_PATH = os.path.join("projects", PROJECT_NAME + ".json")

MAP_W, MAP_H = 2600, 1800     # world size, also the camera bounds
DMG_SLOTS = 14                 # pooled floating damage-number labels
CAM_ZOOM = 1.15                # world units visible = canvas size / this

# Keys that mean "carry on" in a dialogue box or off the title card.
# on_keydown() receives pygame.key.name(event.key), and pygame calls the Enter
# key "return" - not "enter" - so a list holding only "enter" ignores the very
# key the prompt on screen tells the player to press. Names match literally,
# so accept every spelling pygame, SDL and a numpad can produce. A mouse click
# is not a key and is handled in on_global_click instead.
ADVANCE_KEYS = ("e", "return", "enter", "space", "spacebar",
                "kp_enter", "kp_return", "numpad_enter")


# ─────────────────────────────────────────────────────────────────────────────
# Player
# ─────────────────────────────────────────────────────────────────────────────

PLAYER_SCRIPT = r'''
SPEED      = 208.0
ACCEL      = 2400.0
FRICTION   = 2800.0
ATK_CD     = 0.32
ATK_REACH  = 78.0
ATK_ARC    = 0.30      # dot() threshold; 0.30 ~= a 145 degree cone
DASH_SPEED = 640.0
DASH_TIME  = 0.15
DASH_CD    = 0.85
HURT_TIME  = 0.65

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
    # The manager owns the numbers; seed them so this script is safe no
    # matter which on_start happens to run first.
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

    # A dialogue, the shop, the title card, or the end of the run all freeze
    # the player.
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
        # Normalise so diagonals aren't faster than straight lines.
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

    # Knockback rides on top of normal movement and decays fast.
    if knock > 0.0:
        k = knock / 0.28
        vx += fbx * 240.0 * k * dt * 4.0
        vy += fby * 240.0 * k * dt * 4.0

    self.velocity_x = vx
    self.velocity_y = vy

    if not frozen and atk_timer <= 0.0:
        if input.mouse_button(1) or input.key("j"):
            atk_timer = ATK_CD
            # One broadcast; every monster decides for itself whether the arc
            # reaches it. That keeps all the hit detection in one place.
            emit("sword_swing", self.x + self.width * 0.5,
                 self.y + self.height * 0.5,
                 face_x, face_y, ATK_REACH, ATK_ARC,
                 game.get("damage", 10))

    if not frozen and input.pressed("q"):
        emit("use_potion")

    if not frozen and input.pressed("e"):
        emit("interact_request", self.x + self.width * 0.5,
             self.y + self.height * 0.5)

    # Blink while hurt or dashing so the state is readable at a glance.
    if hurt_timer > 0.0:
        self.visible = (time.frame // 4) % 2 == 0
    else:
        self.visible = True


def on_hit_player(amount, sx, sy):
    """Any enemy that connects calls this. The player owns its own i-frames
    and knockback, so it handles the hit directly rather than being told to."""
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
    # The player owns its own i-frames; the manager owns the health bar, so
    # the hit is announced here and subtracted from game state there.
    emit("player_hurt", int(amount))
'''


# ─────────────────────────────────────────────────────────────────────────────
# Enemies
#
# Each one listens for "sword_swing" and tests the arc itself. Each also has a
# visible windup before it attacks — that readable tell is most of what makes
# the combat feel fair rather than random.
# ─────────────────────────────────────────────────────────────────────────────

SLIME_SCRIPT = r'''
hp = 26
MAXHP = 26
t = 0.0
hop = 0.0
hurt = 0.0
vx = 0.0
vy = 0.0


def on_start():
    global hp, MAXHP, t, hop, hurt, vx, vy
    hp = MAXHP
    t = 0.0
    hop = 0.0
    hurt = 0.0
    vx = 0.0
    vy = 0.0


def on_update(dt):
    global t, hop, hurt, vx, vy
    if game.get("state", "play") != "play":
        self.velocity_x = 0.0
        self.velocity_y = 0.0
        return

    t = t + dt
    hurt = max(0.0, hurt - dt)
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

    # Idle outside aggro so the world doesn't mob you all at once.
    if d > 265.0:
        self.velocity_x = 0.0
        self.velocity_y = 0.0
        return

    hop = hop - dt
    if hop <= 0.0:
        hop = 0.85
        vx = dx / d * 170.0
        vy = dy / d * 170.0
    # Heavy damping between hops -> movement in visible bursts, not a glide.
    self.velocity_x = self.velocity_x * 0.90 + vx * 0.10
    self.velocity_y = self.velocity_y * 0.90 + vy * 0.10

    if d < 48.0 and hurt <= 0.0:
        hurt = 0.7
        emit("hit_player", 7, scx, scy)

    # Squash and stretch, so the hop reads even on a flat rectangle.
    sq = 1.0 + 0.16 * math.sin(t * 7.0)
    self.height = 32.0 / sq
    self.width = 38.0 * sq

    if hurt > 0.0:
        self.color = (255, 150, 150)
    else:
        self.color = (110, 200, 110)


def on_sword_swing(cx, cy, fx, fy, reach, arc, dmg):
    global hp, hurt
    if hp <= 0:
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
    hp = hp - int(dmg)
    hurt = 0.14
    emit("enemy_hurt", scx, scy, int(dmg), 0)
    if hp <= 0:
        emit("enemy_died", 12, 6, scx, scy)
        destroy(self)
'''

SKELETON_SCRIPT = r'''
hp = 54
MAXHP = 54
mode = "idle"        # idle -> chase -> windup -> lunge -> recover
timer = 0.0
hurt = 0.0
dirx = 0.0
diry = 1.0


def on_start():
    global hp, MAXHP, mode, timer, hurt
    hp = MAXHP
    mode = "idle"
    timer = 0.0
    hurt = 0.0


def on_update(dt):
    global mode, timer, hurt, dirx, diry
    if game.get("state", "play") != "play":
        self.velocity_x = 0.0
        self.velocity_y = 0.0
        return

    hurt = max(0.0, hurt - dt)
    timer = timer - dt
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

    self.velocity_x = 0.0
    self.velocity_y = 0.0

    if mode == "idle":
        if d < 300.0:
            mode = "chase"
    elif mode == "chase":
        if d > 430.0:
            mode = "idle"
        elif d < 90.0 and timer <= 0.0:
            mode = "windup"
            timer = 0.45          # the tell: it stops dead and flashes
            dirx = dx / d
            diry = dy / d
        else:
            self.velocity_x = dx / d * 98.0
            self.velocity_y = dy / d * 98.0
    elif mode == "windup":
        if timer <= 0.0:
            mode = "lunge"
            timer = 0.30
            self.velocity_x = dirx * 430.0
            self.velocity_y = diry * 430.0
    elif mode == "lunge":
        if d < 64.0:
            emit("hit_player", 13, scx, scy)
            mode = "recover"
            timer = 0.55
            self.velocity_x = 0.0
            self.velocity_y = 0.0
        elif timer <= 0.0:
            mode = "recover"
            timer = 0.35
    elif mode == "recover":
        if timer <= 0.0:
            mode = "chase"
            timer = 0.5

    if mode == "windup":
        flash = (time.frame // 3) % 2 == 0
        self.color = (255, 240, 120) if flash else (226, 222, 210)
    elif hurt > 0.0:
        self.color = (255, 160, 160)
    else:
        self.color = (226, 222, 210)


def on_sword_swing(cx, cy, fx, fy, reach, arc, dmg):
    global hp, hurt
    if hp <= 0:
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
    hp = hp - int(dmg)
    hurt = 0.14
    emit("enemy_hurt", scx, scy, int(dmg), 0)
    if hp <= 0:
        emit("enemy_died", 26, 14, scx, scy)
        destroy(self)
'''

WRAITH_SCRIPT = r'''
hp = 38
MAXHP = 38
phase = 0.0
hurt = 0.0
sway = 0.0


def on_start():
    global hp, MAXHP, phase, hurt, sway
    hp = MAXHP
    phase = 0.0
    hurt = 0.0
    sway = random.random() * 6.0


def on_update(dt):
    global phase, hurt
    if game.get("state", "play") != "play":
        self.velocity_x = 0.0
        self.velocity_y = 0.0
        return

    phase = phase + dt
    hurt = max(0.0, hurt - dt)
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

    if d < 335.0:
        # Drifts in on a lazy weave, so you can't just straight-line it.
        self.velocity_x = (dx / d) * 140.0 + math.sin(phase * 2.4 + sway) * 46.0
        self.velocity_y = (dy / d) * 140.0 + math.cos(phase * 2.1 + sway) * 46.0
    else:
        self.velocity_x = 0.0
        self.velocity_y = 0.0

    if d < 50.0 and hurt <= 0.0:
        hurt = 0.9
        emit("hit_player", 9, scx, scy)

    if hurt > 0.0:
        self.color = (255, 150, 220)
    else:
        f = 0.5 + 0.5 * math.sin(phase * 3.0)
        self.color = (int(120 + 60 * f), int(90 + 40 * f), int(190 + 60 * f))


def on_sword_swing(cx, cy, fx, fy, reach, arc, dmg):
    global hp, hurt
    if hp <= 0:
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
    hp = hp - int(dmg)
    hurt = 0.14
    emit("enemy_hurt", scx, scy, int(dmg), 0)
    if hp <= 0:
        emit("enemy_died", 20, 11, scx, scy)
        destroy(self)
'''


# ─────────────────────────────────────────────────────────────────────────────
# Boss — Grimlock, the Ashen Warden. Three phases: a telegraphed claw, a slam
# that throws an expanding shockwave, and (from phase 2) calling up adds.
# ─────────────────────────────────────────────────────────────────────────────

BOSS_SCRIPT = r'''
MAXHP = 520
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
    global phase, mode, timer, hurt, dirx, diry, awake
    if game.get("state", "play") != "play":
        self.velocity_x = 0.0
        self.velocity_y = 0.0
        return

    hurt = max(0.0, hurt - dt)
    timer = timer - dt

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
        # Dozens of slimes should not spawn the second Play begins, so it
        # waits in its chamber until the player actually walks in.
        if d < 300.0:
            awake = True
            mode = "roar"
            timer = 1.1
            emit("boss_awake", MAXHP, hp)
        return

    # Phase up as it loses health: faster and tougher each step.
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
    speed = [0.0, 104.0, 128.0, 158.0][phase]

    if mode == "roar":
        if timer <= 0.0:
            mode = "chase"
            timer = 0.7
    elif mode == "chase":
        self.velocity_x = dx / d * speed
        self.velocity_y = dy / d * speed
        if timer <= 0.0:
            roll = random.random()
            if d < 125.0 and roll < 0.45:
                mode = "slam_wind"
                timer = 0.6
            elif d < 215.0 and roll < 0.80:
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
        if d < 98.0:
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
            if phase >= 2 and random.random() < 0.55:
                mode = "summon"
                timer = 0.8
                emit("boss_summon", scx, scy)
            else:
                mode = "recover"
                timer = 0.55
    elif mode == "summon":
        if timer <= 0.0:
            mode = "chase"
            timer = 0.6
    elif mode == "recover":
        if timer <= 0.0:
            mode = "chase"
            timer = 0.4

    if mode == "claw_wind" or mode == "slam_wind":
        flash = (time.frame // 3) % 2 == 0
        self.color = (255, 210, 90) if flash else (150, 60, 55)
    elif hurt > 0.0:
        self.color = (255, 170, 170)
    else:
        self.color = (150, 60, 55)


def on_sword_swing(cx, cy, fx, fy, reach, arc, dmg):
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
    # Later phases soak less damage, so the fight has a ramp to it.
    scale = [1.0, 1.0, 0.8, 0.62][phase]
    dealt = int(dmg * scale)
    hp = hp - dealt
    hurt = 0.10
    emit("enemy_hurt", scx, scy, dealt, 1)
    emit("boss_health", MAXHP, hp)
    if hp <= 0:
        emit("boss_defeated", scx, scy)
        destroy(self)
'''


# Expanding ring thrown out by the boss slam. It records its own centre on
# start, because a script can't bolt new attributes onto itself.
SHOCKWAVE_SCRIPT = r'''
LIFE = 1.05
MINR = 14.0
MAXR = 215.0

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
    # Cools from hot orange to dull red as it spreads.
    self.color = (int(255 - 60 * t), int(170 - 110 * t), int(70 - 40 * t))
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
    # A gentle hover, so treasure reads as interactive from across the room.
    self.y = base_y + 2.0 * math.sin(bob * 2.2)


def on_interact_request(px, py):
    # The Player broadcasts its own centre, so the signature is exactly (px, py)
    # - a handler that wants a different arity raises TypeError on E and gets
    # disabled for the rest of the session.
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
    # Same two arguments the Player broadcasts - see CHEST_SCRIPT.
    dx = self.x - px
    dy = self.y - py
    if dx * dx + dy * dy > 108.0 * 108.0:
        return
    emit("npc_talk", self.props.get("kind", "elder"))
'''


# ─────────────────────────────────────────────────────────────────────────────
# Floating damage numbers. One pooled label per slot: the manager writes a
# slot and this script animates itself and retires. Slots are round-robin, so
# a burst of hits recycles the oldest one.
# ─────────────────────────────────────────────────────────────────────────────

DMG_NUM_SCRIPT = r'''
SLOT = {slot}
DUR = 0.75


def on_start():
    self.visible = False


def on_update(dt):
    # The manager arms a slot by writing its remaining life; this script is the
    # one that spends it, so a burst of hits just re-arms whichever slots it
    # lands on instead of needing a separate free-list.
    life = game.get("dmg{slot}_life", 0.0) - dt
    game.set("dmg{slot}_life", life)
    if life <= 0.0:
        self.visible = False
        return
    # Rise and slow to a stop.
    t = 1.0 - life / DUR
    self.x = game.get("dmg{slot}_x", 0.0)
    self.y = game.get("dmg{slot}_y", 0.0) - 52.0 * t - 10.0 * t * t
    self.text = game.get("dmg{slot}_txt", "")
    self.text_color = game.get("dmg{slot}_col", (255, 255, 255))
    self.visible = True
'''


# ─────────────────────────────────────────────────────────────────────────────
# The manager — the one world script that owns the numbers, the HUD, the
# dialogue, the shop and the win/lose flow. Everything else just emits at it.
# ─────────────────────────────────────────────────────────────────────────────

MANAGER_SCRIPT = r'''
MAX_LEVEL = 12
XP_BASE = 34
DMG_SLOTS = {dmg_slots}
ADVANCE_KEYS = {advance_keys}

dmg_next = 0

DIALOGUE = {
    "elder": [
        "Elder Bram: Grimlock has woken in the Ember Cave.",
        "Elder Bram: It was our ward that drew the ash. It is our debt.",
        "Elder Bram: Take this blade. Mind the dark - the hollows bite back.",
    ],
    "elder_done": [
        "Elder Bram: The ash is thinning. I can feel it from here.",
        "Elder Bram: Emberfall is safe. Rest well, hero.",
    ],
    "healer": [
        "Sister Nym: Rest a moment.",
        "Sister Nym: Your wounds are closed. Go carefully.",
    ],
    "boss": [
        "GRIMLOCK: ash remembers every ember it has taken.",
        "Grimlock hefts its cleaver. The cave floor begins to glow.",
    ],
}

SHOP_ITEMS = [
    {"key": "1", "name": "Potion",        "base": 15, "kind": "potion"},
    {"key": "2", "name": "Sharpen blade", "base": 40, "kind": "blade"},
    {"key": "3", "name": "Reinforce",     "base": 45, "kind": "armor"},
]

# Everything that only belongs on screen while an overlay is up — the panels
# themselves plus their loose labels. The engine draws UIPanels in their own
# layer and only auto-hides widgets parented to a panel, so these have to be
# named explicitly or a stale label survives the next screen.
OVERLAY_WIDGETS = [
    "BossPanel", "BossName", "BossBar",
    "DialoguePanel", "DialogueText", "DialogueMore",
    "ShopPanel", "ShopTitle", "ShopItem0", "ShopItem1", "ShopItem2", "ShopHint",
    "WinTitle", "WinTime", "WinStats", "WinHint",
    "DeadTitle", "DeadStats", "DeadHint",
]


def on_start():
    global dmg_next
    dmg_next = 0
    game.set("state", "play")
    game.set("dialogue", 0)
    game.set("title_up", True)
    game.set("level", 1)
    game.set("xp", 0)
    game.set("xp_next", XP_BASE)
    game.set("gold", 0)
    game.set("potions", 2)
    game.set("damage", 10)
    game.set("max_hp", 100)
    game.set("hp", 100)
    game.set("kills", 0)
    game.set("boss_down", False)
    game.set("blade_lv", 0)
    game.set("armor_lv", 0)
    game.set("toast", "")
    game.set("toast_life", 0.0)
    game.set("boss_max", 0)
    game.set("boss_hp", 0)
    game.set("lines", [])
    game.set("line_idx", 0)
    game.set("shop_open", False)
    for i in range(DMG_SLOTS):
        game.set("dmg%d_life" % i, 0.0)
    _hide_all_overlays()
    _sync_hud()
    _show_overlay("title")


# ── Small HUD helpers ────────────────────────────────────────────────────────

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
    # The text has to be pushed into the label here — on_update only ever
    # counts the life down and switches it off again.
    _label("Toast", msg, color, 24, "center", visible=True)


def _popup(wx, wy, amount, color):
    """Floating damage number at a WORLD position. UILabels live in canvas
    space, so the world point has to be pushed through the camera first."""
    global dmg_next
    slot = dmg_next
    dmg_next = (dmg_next + 1) % DMG_SLOTS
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
           "LV %d    %d/%d HP    %dg    x%d potions"
           % (game.get("level", 1), int(hp), int(mx),
              game.get("gold", 0), game.get("potions", 0)),
           (255, 240, 210), 20)


def _sync_boss():
    b = world.find("BossBar")
    if b is not None:
        b.value = float(game.get("boss_hp", 0))
        b.max_value = float(max(1, game.get("boss_max", 1)))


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
            "" if gold >= cost else "   (not enough gold)")
        o.text_color = (255, 235, 170) if gold >= cost else (152, 132, 132)
        o.visible = True


def _open_shop():
    game.set("shop_open", True)
    world.input_locked = True
    _show("ShopTitle", True)
    _show("ShopHint", True)
    _show("ShopPanel", True)
    _refresh_shop()


def _close_shop():
    game.set("shop_open", False)
    world.input_locked = game.get("dialogue", 0) > 0
    _show("ShopPanel", False)
    for n in ("ShopTitle", "ShopItem0", "ShopItem1", "ShopItem2", "ShopHint"):
        _show(n, False)


def _buy(it):
    cost = _price(it)
    if game.get("gold", 0) < cost:
        _toast("Not enough gold.", (255, 150, 150), 1.4)
        return
    game.set("gold", game.get("gold", 0) - cost)
    if it["kind"] == "potion":
        game.set("potions", game.get("potions", 0) + 1)
        _toast("Bought a Potion.", (170, 255, 190))
    elif it["kind"] == "blade":
        game.set("blade_lv", game.get("blade_lv", 0) + 1)
        game.set("damage", game.get("damage", 10) + 3)
        _toast("Your blade bites deeper.  (+3 damage)", (255, 210, 130))
    else:
        game.set("armor_lv", game.get("armor_lv", 0) + 1)
        game.set("max_hp", game.get("max_hp", 100) + 20)
        game.set("hp", game.get("max_hp", 100))
        _toast("Your guard holds.  (+20 max HP, fully healed)", (170, 220, 255))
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
            # Any sign of intent clears the title card. Movement and the mouse
            # are held-state checks here because a click is the natural gesture
            # for "tap to start"; every other key arrives through on_keydown
            # below, and a real click arrives through on_global_click.
            if (input.key("left") or input.key("right")
                    or input.key("up") or input.key("down")
                    or input.pressed("e") or input.mouse_button(1)):
                _dismiss_title()
        return

    if game.get("state", "play") != "play":
        return

    if game.get("dialogue", 0) > 0:
        return          # on_keydown owns the advance key

    if game.get("shop_open", False):
        return

    _sync_hud()


def on_global_click(button, x, y):
    """"Tap anywhere" for the splash and for dialogue. Fires on EVERY script
    for a click anywhere on the canvas - unlike on_click, which only reaches
    the object under the cursor, and unlike input.mouse_button(), which is a
    held-state poll that misses a click the engine's UI layer swallows."""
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
        # Victory or defeat: R tears the scene down and rebuilds it.
        if key == "r":
            world.restart()
        return
    if game.get("dialogue", 0) > 0:
        # Reading the advance key in on_keydown rather than input.pressed()
        # in on_update matters: both are edge-triggered off the same physical
        # press, so using both would skip a line on every tap.
        if key in ADVANCE_KEYS:
            _advance_dialogue()
        elif key == "escape":
            game.set("lines", [])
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


# ── Events from the rest of the game ─────────────────────────────────────────

def on_player_hurt(amount):
    hp = game.get("hp", 100) - int(amount)
    game.set("hp", hp)
    _sync_hud()
    if hp <= 0 and game.get("state", "play") == "play":
        _defeat()


def on_hit_player(amount, sx, sy):
    # Purely the floating number here; the player applies the actual damage
    # and its own i-frames in its own on_hit_player.
    _popup(sx, sy, amount, (255, 112, 112))


def on_use_potion():
    if game.get("potions", 0) <= 0:
        _toast("No potions left.", (255, 150, 150), 1.2)
        return
    if game.get("hp", 0) >= game.get("max_hp", 100):
        _toast("Already at full health.", (200, 200, 200), 1.2)
        return
    game.set("potions", game.get("potions", 0) - 1)
    game.set("hp", min(game.get("max_hp", 100), game.get("hp", 0) + 45))
    _toast("You drink a potion.  (+45 HP)", (150, 255, 170), 1.6)
    _sync_hud()


def on_enemy_hurt(sx, sy, amount, is_boss):
    _popup(sx, sy, amount,
           (255, 245, 190) if not is_boss else (255, 190, 120))


def on_enemy_died(xp, gold, sx, sy):
    game.set("xp", game.get("xp", 0) + xp)
    game.set("gold", game.get("gold", 0) + gold)
    game.set("kills", game.get("kills", 0) + 1)
    _toast("+%dg   +%d xp" % (gold, xp), (255, 230, 150), 1.3)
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
    game.set("xp_next", int(nxt * 1.42) + 6)
    game.set("damage", game.get("damage", 10) + 2)
    game.set("max_hp", game.get("max_hp", 100) + 12)
    game.set("hp", game.get("max_hp", 100))
    _toast("LEVEL %d!   +2 damage, +12 max HP, fully healed" % lv,
           (255, 240, 130), 2.6)
    _sync_hud()


def on_chest_opened(kind, amount):
    amount = int(amount)
    if kind == "gold":
        game.set("gold", game.get("gold", 0) + amount)
        _toast("+%d gold" % amount, (255, 230, 150), 1.8)
    elif kind == "potion":
        game.set("potions", game.get("potions", 0) + 1)
        _toast("+1 Potion", (150, 255, 190), 1.8)
    else:
        game.set("potions", game.get("potions", 0) + 2)
        game.set("damage", game.get("damage", 10) + 1)
        _toast("Emberblade shard: +1 damage, +2 potions", (255, 170, 120), 2.2)
    _sync_hud()


def on_npc_talk(kind):
    if game.get("dialogue", 0) > 0 or game.get("shop_open", False):
        return
    if kind == "elder":
        _say("elder_done" if game.get("boss_down", False) else "elder")
    elif kind == "shop":
        _open_shop()
    elif kind == "healer":
        if game.get("hp", 0) < game.get("max_hp", 100):
            game.set("hp", game.get("max_hp", 100))
            _toast("Sister Nym heals you fully.", (150, 255, 190), 1.8)
            _sync_hud()
        _say("healer")


# ── Boss ─────────────────────────────────────────────────────────────────────

def on_boss_awake(mx, hp):
    game.set("boss_max", mx)
    game.set("boss_hp", hp)
    _sync_boss()
    _show("BossPanel", True)
    _show("BossBar", True)
    _show("BossName", True)
    _say("boss")
    _toast("GRIMLOCK awakens.", (255, 120, 110), 2.4)


def on_boss_health(mx, hp):
    game.set("boss_max", mx)
    game.set("boss_hp", max(0, hp))
    _sync_boss()


def on_boss_phase(n):
    _toast("Grimlock enters phase %d!" % n, (255, 120, 110), 2.0)


def on_boss_slam(sx, sy):
    # The script has to travel WITH the create call: create_part() fires
    # on_start() the instant the object enters the world, and that is the only
    # moment the ring can record its own centre before it starts expanding.
    world.create_part(sx - 14.0, sy - 14.0, 28, 28, name="Shockwave",
                      color=(255, 170, 70), collidable=False,
                      physics_enabled=False, z_index=3,
                      script=__SHOCKWAVE_SRC__)


def on_boss_summon(sx, sy):
    for i in range(2):
        a = i * 3.14159265 + random.random()
        s = spawn("SlimeTemplate", sx + math.cos(a) * 95.0,
                  sy + math.sin(a) * 95.0,
                  collidable=True, physics_enabled=True, visible=True)
        if s is not None:
            s.x = sx + math.cos(a) * 95.0
            s.y = sy + math.sin(a) * 95.0


def on_boss_defeated(sx, sy):
    if game.get("boss_down", False):
        return
    game.set("boss_down", True)
    game.set("state", "win")
    game.set("dialogue", 0)
    game.set("shop_open", False)
    world.input_locked = False
    _show_overlay("")
    _show("DialoguePanel", False)
    _show("ShopPanel", False)
    _hide_all_overlays()

    lv = game.get("level", 1)
    wins = game.get("wins", 0) + 1
    game.set("wins", wins)
    game.set("best_level", max(game.get("best_level", 0), lv))
    save.set("emberfall_wins", wins)
    save.set("emberfall_best_level", max(save.get("emberfall_best_level", 0), lv))

    elapsed = time.elapsed
    best = save.get("emberfall_best_time", 0.0)
    if best <= 0.0 or elapsed < best:
        save.set("emberfall_best_time", elapsed)
        _label("WinTime", "Cleared in %s   (new best)" % _fmt(elapsed),
               (255, 240, 180), 22, "center", visible=True)
    else:
        _label("WinTime", "Cleared in %s      best %s" % (_fmt(elapsed), _fmt(best)),
               (200, 220, 200), 22, "center", visible=True)
    _label("WinStats",
           "Level %d        %d foes slain        %d gold"
           % (lv, game.get("kills", 0), game.get("gold", 0)),
           (220, 230, 220), 20, "center", visible=True)
    _show("WinTitle", True)
    _show("WinHint", True)
    _show("WinPanel", True)
    _toast("The ash settles.", (255, 240, 200), 4.0)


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
    _show_overlay("")
    _show("DialoguePanel", False)
    _show("ShopPanel", False)
    _hide_all_overlays()
    p = world.find("Player")
    if p is not None:
        p.visible = False
    _label("DeadStats",
           "You fell at level %d, having cut down %d foes."
           % (game.get("level", 1), game.get("kills", 0)),
           (205, 195, 195), 20, "center", visible=True)
    _show("DeadTitle", True)
    _show("DeadHint", True)
    _show("DeadPanel", True)


def _dismiss_title():
    """Take the splash down. Shared by the key, held-input and click paths so
    they can never drift apart."""
    game.set("title_up", False)
    _show_overlay("")


def _show_overlay(which):
    _show("TitlePanel", which == "title")
    _show("WinPanel", which == "win")
    _show("DeadPanel", which == "dead")
    if which == "title":
        best = save.get("emberfall_best_time", 0.0)
        wins = save.get("emberfall_wins", 0)
        if best > 0.0:
            _label("TitleRecord",
                   "Best clear  %s          Victories  %d" % (_fmt(best), wins),
                   (180, 190, 215), 18, "center")
        else:
            _label("TitleRecord",
                   "The ward has not yet held. It is waiting for you.",
                   (180, 190, 215), 18, "center")
'''
# Two substitutions into the manager source. The shockwave travels as a
# repr()'d string literal (create_part wants real source text, not a name), and
# the damage-number pool size is baked in so the sandbox never has to know it.
MANAGER_SCRIPT = MANAGER_SCRIPT.replace("{dmg_slots}", str(DMG_SLOTS))
MANAGER_SCRIPT = MANAGER_SCRIPT.replace("{advance_keys}", repr(ADVANCE_KEYS))
MANAGER_SCRIPT = MANAGER_SCRIPT.replace("__SHOCKWAVE_SRC__", repr(SHOCKWAVE_SCRIPT))

DMG_NUM_SCRIPTS = [DMG_NUM_SCRIPT.replace("{slot}", str(i))
                   for i in range(DMG_SLOTS)]


# ─────────────────────────────────────────────────────────────────────────────
# Builder helpers
# ─────────────────────────────────────────────────────────────────────────────

def add_part(world, name, x, y, w, h, color, *, shape="rectangle",
             collidable=True, physics=False, z=0, script=None, tags=(),
             trigger=False, props=None, visible=True):
    """Add a Part with the handful of options this game needs."""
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
              bold=False, shadow=False):
    lb = UILabel(name=name, x=x, y=y, width=w, height=h)
    lb.text = text
    lb.font_size = size
    lb.text_color = color
    lb.align = align
    lb.visible = visible
    # World-space labels sit straight on top of the game, with no panel behind
    # them to give contrast, so anything short-lived (chest prompts, damage
    # numbers, toasts) gets weight and a drop shadow.
    lb.bold = bold
    lb.text_shadow = shadow
    world.objects.append(lb)
    return lb


def add_panel(world, name, x, y, w, h, *, bg=(20, 20, 30), alpha=232,
              border=(78, 74, 104), visible=True):
    pn = UIPanel(name=name, x=x, y=y, width=w, height=h)
    pn.bg_color = bg
    pn.alpha = alpha
    pn.border_color = border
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


# ─────────────────────────────────────────────────────────────────────────────
# The map
# ─────────────────────────────────────────────────────────────────────────────

# Ground / biome slabs. Drawn under everything, never collidable.
BIOMES = [
    ("Ground",      0,    0, 2600, 1800, (56, 92, 56),  -100),   # base green
    ("CaveFloor", 100,  100,  700,  560, (46, 38, 44),  -99),    # cave
    ("WoodsFloor",900,  100, 1700, 1000, (34, 58, 42),  -98),    # hollow woods
    ("FieldFloor",900, 1100, 1700,  700, (96, 104, 54), -97),    # wheat fields
    ("Village",   100, 1140,  820,  560, (92, 104, 68),  -96),    # packed earth
]

# Paths: pale dirt, cut between regions.
PATHS = [
    ("PathEast",  900, 1286, 1660, 76),
    ("PathNorth", 1760,  620,   76, 520),
    ("PathCave",  100,  600, 1740, 70),
    ("PathPlaza", 300, 1180,  520, 70),
]

# Wheat patches in the fields (purely decorative).
WHEAT = [
    (1020, 1180), (1200, 1230), (1400, 1180), (1620, 1240),
    (1840, 1180), (2060, 1230), (2280, 1180), (1120, 1520),
    (1340, 1580), (1560, 1520), (1800, 1580), (2060, 1520),
    (2320, 1570), (1980, 1360), (1500, 1360),
]

# Solid walls. (x, y, w, h)
WALLS = [
    # Outer boundary
    (0, 0, 2600, 40), (0, 1760, 2600, 40), (0, 0, 40, 1800), (2560, 0, 40, 1800),
    # Ember Cave chamber, with a 140px doorway at x 380..520
    (100, 100, 700, 36), (100, 100, 36, 560), (764, 100, 36, 560),
    (100, 624, 280, 36), (520, 624, 280, 36),
    # Cave inner pillars
    (250, 250, 46, 46), (610, 250, 46, 46), (430, 470, 46, 46),
    # Village houses
    (150, 1200, 160, 130), (360, 1200, 160, 130),
    (150, 1420, 160, 130), (360, 1420, 160, 130),
    # Woods: a short ruin wall and a hedgerow to break the sightlines
    (1980, 520, 400, 34), (1980, 520, 34, 200),
    (980, 760, 34, 260),
]

# Trees: solid trunk, drawn tall.
TREES = [
    (1000, 180), (1140, 300), (1300, 160), (1470, 380), (1650, 200),
    (1830, 320), (2010, 180), (2180, 300), (2360, 200), (2480, 420),
    (1080, 620), (1250, 780), (1430, 640), (1610, 900), (1790, 700),
    (2160, 620), (2340, 780), (2450, 960), (1900, 980), (1040, 1000),
    (2420, 1080), (1300, 1080),
]

# Rocks: small, solid.
ROCKS = [
    (1000, 1320), (1180, 1300), (1560, 1700), (2140, 1700), (2440, 1660),
    (1160, 660), (1880, 460), (2300, 520), (2420, 260), (900, 480),
]

# Decorative, non-solid scatter.
FLOWERS = [
    (960, 1240), (1010, 1300), (1090, 1220), (1150, 1330), (1230, 1270),
    (1310, 1220), (1420, 1300), (1500, 1250), (1610, 1330), (1720, 1280),
    (1850, 1330), (1930, 1250), (2100, 1300), (2180, 1240), (2300, 1320),
    (2400, 1260), (980, 1420), (1250, 1440), (1520, 1420), (1800, 1450),
    (2100, 1430), (2350, 1450),
]

HAY = [(1500, 1520), (1720, 1560), (1950, 1520)]

TORCHES = [(200, 180), (700, 180), (200, 580), (700, 580), (450, 300)]

# (name, x, y, kind, amount)
CHESTS = [
    ("Chest1", 1010, 1660, "gold",   25),
    ("Chest2", 1430, 1140, "gold",   30),
    ("Chest3", 2010, 1620, "gold",   40),
    ("Chest4", 1900,  430, "gold",   35),
    ("Chest5", 2320, 1120, "potion",  1),
    ("Chest6", 1250,  500, "shard",   1),
    ("Chest7", 2420,  240, "shard",   1),
]

# (name, x, y, kind, facing label)
NPCS = [
    ("Elder",  640, 1250, "elder",  "Elder Bram"),
    ("Vex",    830, 1250, "shop",   "Merchant Vex"),
    ("Nym",    700, 1470, "healer", "Sister Nym"),
]

# Enemies: (name, x, y, kind)
SLIMES = [
    ("Slime1",  980, 1620), ("Slime2", 1140, 1300), ("Slime3", 1330, 1520),
    ("Slime4", 1560, 1360), ("Slime5", 1790, 1560), ("Slime6", 2010, 1380),
    ("Slime7", 2240, 1600), ("Slime8", 2430, 1420), ("Slime9", 2130, 1150),
    ("Slime10", 2470, 1180), ("Slime11", 1620, 1180), ("Slime12", 1900, 1700),
]
SKELETONS = [
    ("Bone1", 1500, 880), ("Bone2", 1800, 600), ("Bone3", 2120, 840),
    ("Bone4", 2320, 480), ("Bone5", 1640, 380), ("Bone6", 2050, 280),
    ("Bone7", 1230, 900), ("Bone8", 2400, 900),
]
WRAITHS = [
    ("Wraith1", 1760, 1000), ("Wraith2", 2210, 960), ("Wraith3", 2420, 700),
    ("Wraith4", 1400, 240), ("Wraith5", 1960, 1120), ("Wraith6", 1120, 460),
]


# ─────────────────────────────────────────────────────────────────────────────
# World
# ─────────────────────────────────────────────────────────────────────────────

def build_world():
    world = World()
    world.gravity = 0.0            # top-down

    # ── Camera ─────────────────────────────────────────────────────────────
    cam = world.objects[0]
    cam.follow_target = "Player"
    cam.follow_speed = 6.0
    cam.deadzone_w = 70
    cam.deadzone_h = 70
    cam.bounds_enabled = True
    cam.bounds_x = 0.0
    cam.bounds_y = 0.0
    cam.bounds_w = float(MAP_W)
    cam.bounds_h = float(MAP_H)
    cam.zoom = CAM_ZOOM

    # ── Terrain ────────────────────────────────────────────────────────────
    for name, x, y, w, h, color, z in BIOMES:
        add_part(world, name, x, y, w, h, color,
                 collidable=False, z=z)

    for name, x, y, w, h in PATHS:
        add_part(world, name, x, y, w, h, (116, 100, 76),
                 collidable=False, z=-95)

    for i, (x, y) in enumerate(WHEAT, start=1):
        add_part(world, f"Wheat{i}", x, y, 150, 110, (146, 140, 74),
                 collidable=False, z=-94)

    for i, (x, y) in enumerate(FLOWERS, start=1):
        add_part(world, f"Flower{i}", x, y, 12, 12,
                 (240, 220, 120) if i % 3 else (250, 170, 200),
                 shape="circle", collidable=False, z=-93)

    for i, (x, y) in enumerate(HAY, start=1):
        add_part(world, f"Hay{i}", x, y, 78, 58, (196, 168, 88),
                 collidable=False, z=-92)

    for i, (x, y) in enumerate(TORCHES, start=1):
        add_part(world, f"Torch{i}", x, y, 26, 26, (255, 176, 74),
                 shape="circle", collidable=False, z=6)
        add_part(world, f"TorchGlow{i}", x - 26, y - 26, 78, 78, (120, 62, 24),
                 shape="circle", collidable=False, z=5)

    # ── Solid geometry ─────────────────────────────────────────────────────
    for i, (x, y, w, h) in enumerate(WALLS, start=1):
        add_part(world, f"Wall{i}", x, y, w, h, (62, 50, 46), z=1)

    for i, (x, y) in enumerate(TREES, start=1):
        add_part(world, f"Tree{i}", x, y, 52, 66, (44, 104, 56),
                 shape="circle", z=8)
        add_part(world, f"Trunk{i}", x + 20, y + 44, 12, 26, (78, 56, 38),
                 z=7)

    for i, (x, y) in enumerate(ROCKS, start=1):
        add_part(world, f"Rock{i}", x, y, 44, 38, (118, 116, 122),
                 shape="hexagon", z=4)

    # ── Player ─────────────────────────────────────────────────────────────
    player = add_part(world, "Player", 500, 1600, 34, 40, (250, 214, 130),
                      physics=True, z=5, script=PLAYER_SCRIPT,
                      tags=("player",))
    del player

    # ── NPCs ───────────────────────────────────────────────────────────────
    npc_colors = {"elder": (140, 130, 220), "shop": (240, 170, 90),
                  "healer": (150, 220, 190)}
    for name, x, y, kind, title in NPCS:
        add_part(world, name, x, y, 34, 42, npc_colors[kind],
                 collidable=False, z=5, script=NPC_SCRIPT,
                 props={"kind": kind})
        tag = add_label(world, f"Tag_{name}", x - 40, y - 46, 120, 22,
                        title, size=14, color=(235, 235, 255), align="center",
                        bold=True, shadow=True)
        world.attach_ui(tag.name, name, anchor="above", offset_y=-6)

    # ── Treasure ───────────────────────────────────────────────────────────
    for name, x, y, kind, amount in CHESTS:
        add_part(world, name, x, y, 40, 32, (176, 128, 58), z=4,
                 script=CHEST_SCRIPT, props={"loot": kind, "amount": amount})
        mark = add_label(world, f"Mark_{name}", x - 20, y - 44, 80, 22,
                         "?", size=20, color=(255, 226, 120), align="center",
                         bold=True, shadow=True)
        world.attach_ui(mark.name, name, anchor="above", offset_y=-4)

    # ── Monsters ───────────────────────────────────────────────────────────
    for name, x, y in SLIMES:
        add_part(world, name, x, y, 38, 32, (110, 200, 110),
                 physics=True, z=5, script=SLIME_SCRIPT, tags=("enemy",))

    for name, x, y in SKELETONS:
        add_part(world, name, x, y, 34, 46, (226, 222, 210),
                 physics=True, z=5, script=SKELETON_SCRIPT, tags=("enemy",))

    for name, x, y in WRAITHS:
        add_part(world, name, x, y, 36, 36, (150, 120, 220),
                 shape="circle", physics=True, z=5, script=WRAITH_SCRIPT,
                 tags=("enemy",))

    # Hidden blueprint for the boss's summoned adds, parked far off-map so it
    # can never be seen or touched.
    tmpl = add_part(world, "SlimeTemplate", -4000, -4000, 38, 32,
                    (110, 200, 110), collidable=False, physics=False,
                    z=5, script=SLIME_SCRIPT, visible=False)
    del tmpl

    # ── The boss ───────────────────────────────────────────────────────────
    add_part(world, "Grimlock", 450, 300, 96, 104, (150, 60, 55),
             physics=True, z=6, script=BOSS_SCRIPT, tags=("enemy", "boss"))

    # ── World script ───────────────────────────────────────────────────────
    mgr = world.add_world_script(name="GameManager")
    mgr.script = MANAGER_SCRIPT

    _build_hud(world)
    return world


# ─────────────────────────────────────────────────────────────────────────────
# HUD
# ─────────────────────────────────────────────────────────────────────────────

def _build_hud(world):
    add_panel(world, "HudPanel", 10, 8, 300, 74, bg=(18, 18, 26), alpha=190)
    add_bar(world, "HPBar", 22, 18, 276, 22,
            color=(196, 62, 62), low=(226, 54, 54), mid=(216, 168, 44))
    add_bar(world, "XPBar", 22, 46, 276, 10,
            color=(96, 150, 236), low=(96, 150, 236),
            mid=(96, 150, 236), show_text=False)
    add_label(world, "StatLabel", 22, 60, 420, 22, "", size=18,
              color=(255, 240, 210), bold=True, shadow=True)

    # Boss bar, centre-top, hidden until Grimlock wakes.
    add_panel(world, "BossPanel", 260, 14, 500, 62,
              bg=(28, 14, 16), alpha=205, visible=False)
    add_label(world, "BossName", 260, 20, 500, 24, "GRIMLOCK",
              size=20, color=(255, 150, 130), align="center", visible=False,
              bold=True, shadow=True)
    add_bar(world, "BossBar", 280, 48, 460, 20,
            color=(214, 66, 54), low=(214, 66, 54), mid=(214, 66, 54),
            show_text=False, visible=False)

    # Controls hint, bottom-left.
    add_label(world, "HintLabel", 14, 602, 760, 22,
              "WASD / arrows move     J or click attack     SHIFT dash"
              "     E talk / open     Q potion",
              size=15, color=(185, 192, 210), bold=True, shadow=True)

    # Toast line, bottom-centre.
    add_label(world, "Toast", 160, 556, 700, 30, "", size=24,
              color=(255, 235, 170), align="center", visible=False,
              bold=True, shadow=True)

    # Dialogue box.
    add_panel(world, "DialoguePanel", 150, 470, 720, 116,
              bg=(16, 16, 24), alpha=240, visible=False)
    add_label(world, "DialogueText", 170, 484, 680, 70, "", size=19,
              visible=False, bold=True, shadow=True)
    add_label(world, "DialogueMore", 170, 552, 680, 24, "", size=15,
              color=(190, 195, 215), align="right", visible=False,
              bold=True, shadow=True)

    # Shop.
    add_panel(world, "ShopPanel", 310, 190, 400, 220,
              bg=(24, 20, 16), alpha=240, visible=False)
    add_label(world, "ShopTitle", 330, 204, 360, 28, "Merchant Vex",
              size=22, color=(255, 214, 150), visible=False, bold=True,
              shadow=True)
    for i in range(3):
        add_label(world, f"ShopItem{i}", 330, 250 + i * 40, 360, 32, "",
                  size=19, color=(255, 235, 170), visible=False)
    add_label(world, "ShopHint", 330, 372, 360, 26,
              "Esc to leave", size=15, color=(180, 175, 168), visible=False)

    # Title card.
    add_panel(world, "TitlePanel", 210, 120, 600, 300,
              bg=(16, 14, 22), alpha=238)
    add_label(world, "TitleMain", 210, 148, 600, 70, "EMBERFALL",
              size=56, color=(255, 196, 110), align="center",
              bold=True, shadow=True)
    add_label(world, "TitleSub", 210, 226, 600, 130,
              "Grimlock has woken beneath the village.\n"
              "Cut through the fields and the hollow woods,\n"
              "and put it down.",
              size=19, color=(225, 220, 235), align="center")
    add_label(world, "TitleRecord", 210, 356, 600, 26, "",
              size=18, color=(198, 206, 228), align="center")
    add_label(world, "TitleHint", 210, 384, 600, 26,
              "press any key, or click, to begin", size=16,
              color=(185, 185, 200), align="center", bold=True, shadow=True)

    # Victory card.
    add_panel(world, "WinPanel", 210, 150, 600, 250,
              bg=(16, 22, 18), alpha=240, visible=False)
    add_label(world, "WinTitle", 210, 174, 600, 60, "THE ASH SETTLES",
              size=44, color=(150, 240, 170), align="center", visible=False,
              bold=True, shadow=True)
    add_label(world, "WinTime", 210, 244, 600, 30, "",
              size=22, color=(255, 240, 180), align="center", visible=False)
    add_label(world, "WinStats", 210, 286, 600, 30, "",
              size=20, color=(220, 230, 220), align="center", visible=False)
    add_label(world, "WinHint", 210, 340, 600, 30,
              "R to run it again", size=18,
              color=(160, 200, 170), align="center", visible=False)

    # Defeat card.
    add_panel(world, "DeadPanel", 210, 170, 600, 210,
              bg=(24, 14, 16), alpha=240, visible=False)
    add_label(world, "DeadTitle", 210, 196, 600, 60, "YOU FALLEN",
              size=46, color=(232, 96, 96), align="center", visible=False,
              bold=True, shadow=True)
    add_label(world, "DeadStats", 210, 266, 600, 30, "",
              size=20, color=(205, 195, 195), align="center", visible=False)
    add_label(world, "DeadHint", 210, 322, 600, 30,
              "R to rise again", size=18,
              color=(200, 160, 160), align="center", visible=False)

    # Pooled floating damage numbers, spread across the canvas.
    for i in range(DMG_SLOTS):
        add_label(world, f"Dmg{i}", 0, 0, 90, 26, "", size=22,
                  color=(255, 245, 190), align="center", visible=False,
                  bold=True, shadow=True)
        world.objects[-1].script = DMG_NUM_SCRIPTS[i]


# ─────────────────────────────────────────────────────────────────────────────
# Thumbnail / entry point
# ─────────────────────────────────────────────────────────────────────────────

def render_thumbnail(world, path, frames=110):
    """Run the game headlessly for a moment and save a real gameplay frame
    as the Launcher card thumbnail (PNG). Best-effort — never fails the
    build if a display/font isn't available."""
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
    renderer = Renderer()
    if cam is not None:
        renderer.cam_x, renderer.cam_y, renderer.zoom = cam.x, cam.y, cam.zoom

    def _step(n):
        """Run n frames the way launcher.Player does — including the camera,
        which owns where the player actually appears on screen."""
        for _ in range(n):
            scaled = time_tracker.tick(1 / 60)
            scripts.update(scaled)
            tweens.update(scaled)
            timers.update(scaled)
            physics.update(world, scaled, scripts)
            if cam is not None:
                renderer.cam_x, renderer.cam_y, renderer.zoom = cam.update(
                    scaled, world, GAME_WIDTH, GAME_HEIGHT)

    _step(frames)

    # Drop the title card for the shot — a Launcher card wants the actual game
    # on it, not the splash. The manager only clears that on real input, so
    # nudge its own game state the way a keypress would.
    _bt._engine_game.set("title_up", False)
    for nm in ("TitlePanel", "TitleMain", "TitleSub", "TitleRecord", "TitleHint"):
        o = next((x for x in world.objects if x.name == nm), None)
        if o is not None:
            o.visible = False
    _step(30)          # let the camera settle onto the player

    try:
        surface = pygame.Surface((GAME_WIDTH, GAME_HEIGHT))
        surface.fill((56, 92, 56))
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
