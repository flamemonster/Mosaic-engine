"""
build_wildlands.py - Builds "Wildlands", an INFINITE procedural top-down
explorer, as a Launcher project.

Run from the project root:
    python build_wildlands.py

Then open the Launcher (python launcher.py) and click the "Wildlands" card.

The pitch:
    There is no map. You are dropped into an endless fractal continent that
    only exists in the tiles around you. Walk in any direction forever: the
    streaming terrain director keeps a fixed-size window of tiles centered on
    you, generates whatever it exposes with deterministic value noise
    (identical every play — same seed, same world), and forgets tiles you
    leave behind. Biome changes emerge from noise (plains, forest, marsh,
    desert, snow, rock and mountain, plus coasts and oceans), trees / pines /
    cacti / reeds / rocks / flowers are scattered per-biome, glowing crystals
    are tucked away to collect, and slimes hunt you across anything that isn't
    solid ground.

    Controls: WASD / arrows to move, Space to swing your blade, Shift to
    dodge-roll (briefly invulnerable), gather cyan crystals, R to respawn
    after death.

Built ENTIRELY on the engine's open-world (Tier 1) features — it is the
reference game for them:
  * math.fbm / math.noise               -> the terrain + prop/slime placement
                                           (sandboxed scripts cannot import,
                                           so procedural.py is injected as
                                           `math`; see SCRIPTING_GUIDE §3)
  * Tilemap streaming                   -> a 48x32 sliding window over an
                                           infinite world (tm.stream())
  * per-tile collision + move_actor     -> water / rock / mountain genuinely
                                           block Hero and the slimes, with
                                           slide-along-wall movement
  * world.raycast                       -> slime line-of-sight (solid tiles
                                           and collidable objects stop it)
  * world.blocked                       -> land checks before spawning things
  * y_sorted                            -> Hero, props, crystals and slimes
                                           draw by feet, so you can walk
                                           behind trees

Engine notes (same rules the Studio uses):
  * The sandbox has no __import__; math / random / pygame are already globals.
  * A script may only write the whitelisted attributes in
    scripting.ObjectProxy.__setattr__, so anything a script remembers lives in
    a module-level global or the shared `game` blackboard.
"""

import os
import sys

from world import World
from objects import Part, Sprite, Tilemap
from ui_objects import UILabel, UIPanel, UIBar

PROJECT_NAME = "Wildlands"
OUT_PATH = os.path.join("projects", PROJECT_NAME + ".json")
TILESET_PATH = os.path.join("assets", "tilesets", "wildlands.png")
SPRITE_DIR = os.path.join("assets", "sprites", "wildlands")

SEED = 20261018
TILE = 32

# The streaming window (in tiles). Only the window exists; the world doesn't.
WIN_COLS, WIN_ROWS = 48, 32
CHUNK = 1              # recenter every tile so Hero stays dead-center in the
                       # window: only tiles already off-screen ever drop out
STREAM_RADIUS = 3
GROW = 24              # generate every empty tile within this many tiles
PUMP = 160            # ...but only this many per frame (no hitches)

HERO_START_TILE = (24, 16)   # center of the starting window

# Tile ids, in tileset order (row-major; see build_tileset)
T_DEEP, T_WATER, T_SAND, T_GRASS, T_FOREST, T_ROCK, T_MOUNT, T_SNOW = range(8)

TILE_COLORS = {
    T_DEEP:   (24, 56, 108),
    T_WATER:  (44, 102, 166),
    T_SAND:   (222, 204, 150),
    T_GRASS:  (92, 146, 72),
    T_FOREST: (58, 108, 54),
    T_ROCK:   (120, 116, 122),
    T_MOUNT:  (158, 158, 166),
    T_SNOW:   (230, 236, 242),
}

# ─────────────────────────────────────────────────────────────────────────────
# Hero
# ─────────────────────────────────────────────────────────────────────────────

HERO_SCRIPT = r'''
# ── Hero ────────────────────────────────────────────────────────────────────
# Momentum movement (accelerate, coast, then stop), a 3-direction walk cycle,
# a sword arc on Space, and a dodge-roll on Shift that grants i-frames. Every
# impact throws juice: a rotating slash, floating numbers, a particle burst
# and a camera shake.

ACCEL = 1500.0         # px/s^2 of shove while a key is held
FRICTION = 11.0        # how fast you coast to a stop (exponential)
SPEED = 190.0          # soft cap on run speed
IFRAME = 0.6
CONTACT_DMG = 9
REGEN = 2.5

ATK_RANGE = 50.0
ATK_HALF_ARC = 1.25    # radians either side of facing
ATK_DMG = 14
ATK_CD = 0.34
ATK_TIME = 0.16        # how long the swing roots you

ROLL_SPEED = 470.0
ROLL_TIME = 0.22       # i-frames last exactly this long
ROLL_CD = 0.7

TAU = 6.2831853
PI = 3.1415926

vx = 0.0
vy = 0.0
face_x = 0.0
face_y = 1.0
dirn = "down"
iframe = 0.0
walk_t = 0.0
atk_cd = 0.0
atk_t = 0.0
roll_cd = 0.0
roll_t = 0.0
roll_x = 0.0
roll_y = 0.0


def on_start():
    global vx, vy, face_x, face_y, dirn, iframe, walk_t
    global atk_cd, atk_t, roll_cd, roll_t, roll_x, roll_y
    vx = 0.0
    vy = 0.0
    face_x = 0.0
    face_y = 1.0
    dirn = "down"
    iframe = 0.0
    walk_t = 0.0
    atk_cd = 0.0
    atk_t = 0.0
    roll_cd = 0.0
    roll_t = 0.0
    roll_x = 0.0
    roll_y = 0.0
    if not game.has("max_hp"):
        game.set("max_hp", 100)
    if not game.has("hp"):
        game.set("hp", 100)
    self.animator.play("walk_down")


def _kill(o):
    def _f():
        destroy(o)
    return _f


def _float(x, y, txt, col):
    lb = spawn("FloatTpl", x, y)
    if lb is None:
        return
    lb.text = txt
    lb.text_color = col
    tween(lb, "y", y - 26.0, 0.7, "ease_out")
    after(0.7, _kill(lb))


def _burst(x, y, col, n, reach):
    for i in range(n):
        ang = TAU * i / n
        p = world.create_part(x, y, 5, 5, name="Spark", color=col,
                              shape="circle", collidable=False,
                              z_index=30)
        if p is None:
            continue
        tween(p, "x", x + math.cos(ang) * reach, 0.32, "ease_out")
        tween(p, "y", y + math.sin(ang) * reach, 0.32, "ease_out")
        tween(p, "width", 1.0, 0.32, "ease_out")
        tween(p, "height", 1.0, 0.32, "ease_out")
        after(0.32, _kill(p))


def _shake(amount):
    cam = world.find("Camera")
    if cam is not None:
        cam.shake(amount, 0.18)


def _face_clip():
    if dirn == "side":
        self.animator.play("walk_side")
        self.animator.set_flip(face_x < 0.0, False)
    else:
        self.animator.play("walk_" + dirn)


def _swing():
    global atk_cd, atk_t
    atk_cd = ATK_CD
    atk_t = ATK_TIME
    dmg = int(game.get("atk_dmg", ATK_DMG))
    aim = math.atan2(face_y, face_x)
    sl = spawn("SlashTpl", self.center_x + face_x * 16.0,
               self.center_y + face_y * 16.0)
    if sl is not None:
        sl.rotation = math.degrees(aim)
        tween(sl, "width", 60.0, 0.16, "ease_out")
        tween(sl, "height", 60.0, 0.16, "ease_out")
        after(0.16, _kill(sl))
    _shake(5)

    # Everything the sword can reach: every live slime, plus the boss if it's
    # out there. Each target owns its own hurt/death reaction — we announce.
    targets = []
    for key in list(game.get("slimes", {}).keys()):
        s = world.find(game.get("slimes", {})[key])
        if s is not None:
            targets.append((s, "slime_hit"))
    bname = game.get("boss")
    if bname:
        b = world.find(bname)
        if b is not None:
            targets.append((b, "boss_hit"))

    landed = False
    for s, ev in targets:
        dx = s.center_x - self.center_x
        dy = s.center_y - self.center_y
        d = math.sqrt(dx * dx + dy * dy)
        if d > ATK_RANGE or d < 0.01:
            continue
        diff = (math.atan2(dy, dx) - aim + PI) % TAU - PI
        if abs(diff) > ATK_HALF_ARC:
            continue
        landed = True
        kx = dx / d
        ky = dy / d
        emit(ev, s.name, dmg, kx, ky)
        _burst(s.center_x, s.center_y, (176, 244, 186), 6, 18.0)
        _float(s.center_x, s.center_y - 18.0, "-" + str(dmg), (255, 236, 150))
    if landed:
        _shake(7)


def on_update(dt):
    global vx, vy, face_x, face_y, dirn, iframe, walk_t
    global atk_cd, atk_t, roll_cd, roll_t, roll_x, roll_y
    if game.get("dead", False):
        return

    iframe = max(0.0, iframe - dt)
    atk_cd = max(0.0, atk_cd - dt)
    roll_cd = max(0.0, roll_cd - dt)
    atk_t = max(0.0, atk_t - dt)

    ix = 0.0
    iy = 0.0
    if input.key("left") or input.key("a"):
        ix -= 1.0
    if input.key("right") or input.key("d"):
        ix += 1.0
    if input.key("up") or input.key("w"):
        iy -= 1.0
    if input.key("down") or input.key("s"):
        iy += 1.0
    mag = math.sqrt(ix * ix + iy * iy)
    if mag > 0.0:
        ix /= mag
        iy /= mag

    if input.pressed("space") and atk_cd <= 0.0 and roll_t <= 0.0:
        _swing()
    if input.pressed("shift") and roll_t <= 0.0 and roll_cd <= 0.0:
        if mag > 0.0:
            roll_x = ix
            roll_y = iy
        else:
            roll_x = face_x
            roll_y = face_y
        roll_t = ROLL_TIME
        roll_cd = ROLL_CD

    if roll_t > 0.0:
        roll_t = max(0.0, roll_t - dt)
        vx = roll_x * ROLL_SPEED
        vy = roll_y * ROLL_SPEED
        iframe = IFRAME            # untouchable through the roll
        self.rotation += 360.0 * dt
        walk_t += dt * 9.0
    else:
        if mag > 0.0 and atk_t <= 0.0:
            face_x = ix
            face_y = iy
            dirn = "side" if abs(ix) > abs(iy) else ("up" if iy < 0.0 else "down")
            vx += ix * ACCEL * dt
            vy += iy * ACCEL * dt
            walk_t += dt * 7.0
        cap = game.get("move_speed", SPEED)
        sp = math.sqrt(vx * vx + vy * vy)
        if sp > cap:
            vx = vx / sp * cap
            vy = vy / sp * cap
        damp = 1.0 / (1.0 + FRICTION * dt)
        vx *= damp
        vy *= damp
        if mag == 0.0 and sp < 6.0:
            vx = 0.0
            vy = 0.0
        self.rotation *= 0.82

    self.move_actor(vx * dt, vy * dt)

    # Animation: the walk cycle freezes on frame 0 when standing still.
    if roll_t > 0.0:
        self.animator.stop()
    elif math.sqrt(vx * vx + vy * vy) > 14.0:
        _face_clip()
    else:
        _face_clip()
        self.animator.set_frame(0)
        self.animator.stop()

    # Bumped by a slime — both sides are script-driven, so this is geometric.
    if iframe <= 0.0:
        for nm in self.get_touching():
            boss = nm.startswith("Boss")
            if nm.startswith("Slime") or boss:
                cdmg = 18 if boss else game.get("contact_dmg", CONTACT_DMG)
                game.set("hp", game.get("hp", 100) - cdmg)
                iframe = IFRAME
                _shake(9 if boss else 6)
                world.flash((255, 60, 60), 0.14, 90 if boss else 60)
                _burst(self.center_x, self.center_y, (255, 120, 120), 5, 16.0)
                _float(self.center_x, self.center_y - 22.0,
                       "-" + str(cdmg), (255, 130, 130))
                vx = -face_x * 220.0
                vy = -face_y * 220.0
                break

    hp = game.get("hp", 100)
    mx = game.get("max_hp", 100)
    if iframe <= 0.0 and 0 < hp < mx:
        game.set("hp", min(mx, hp + REGEN * dt))

    # Juice: a red wash + darkening vignette that grows as HP drops — the
    # screen itself warns you you're close to death.
    ratio = hp / mx if mx > 0 else 1.0
    if ratio < 0.4:
        world.tint((170, 0, 0), int((0.4 - ratio) / 0.4 * 70.0))
        world.vignette(0.35 + (0.4 - ratio) / 0.4 * 0.45)
    else:
        world.tint((170, 0, 0), 0)
        world.vignette(0.0)

    if game.get("hp", 100) <= 0:
        game.set("hp", 0)
        game.set("dead", True)
        world.tint((120, 0, 0), 110)
        world.vignette(0.85)
        self.visible = False


def on_slime_died(x, y):
    # The slime fires this just before it is destroyed.
    _burst(x, y, (150, 220, 160), 8, 26.0)
    game.set("toast", "+1 slime down")
    game.set("toast_t", 1.3)
'''

# ─────────────────────────────────────────────────────────────────────────────
# Slimes
# ─────────────────────────────────────────────────────────────────────────────

SLIME_SCRIPT = r'''
# ── Slime ───────────────────────────────────────────────────────────────────
# Hops on a looping squash/stretch cycle and chases the Hero when it has line
# of sight. When it gets close it coils (a shivering telegraph) then lunges —
# readable, so the hit feels fair. The Hero announces the sword with
# emit("slime_hit", ...); this script owns the hurt-flash, knockback and the
# particle puff on death. Stats are baked per variant (see _slime_script).

HP = __HP__
CHASE_SPEED = __CHASE__
WANDER_SPEED = __WANDER__
SIGHT = __SIGHT__
BUMP_DMG = __BUMP__
KNOCK = __KNOCK__
XP = __XP__
TEMPLATE = __TPL__   # the hidden template's name — it must not run as a live slime

COIL_RANGE = 96.0      # close enough to wind up a pounce
COIL_TIME = 0.34       # telegraph — the shiver before the leap
LUNGE_TIME = 0.18
LUNGE_SPEED = 235.0
LUNGE_CD = 1.3

hp = HP
hit_cd = 0.0
hurt_t = 0.0
wob = 0.0
phase = 0.0
home_x = 0.0
home_y = 0.0
kvx = 0.0
kvy = 0.0
state = 0              # 0 roam/chase, 1 coil, 2 lunge
state_t = 0.0
lunge_cd = 0.0
lx = 0.0
ly = 0.0
alive = True


def on_start():
    global hp, hit_cd, hurt_t, wob, phase, home_x, home_y, kvx, kvy
    global state, state_t, lunge_cd, lx, ly, alive
    if self.name == TEMPLATE:
        alive = False          # the hidden template itself never acts
        return
    alive = True
    hp = HP
    hit_cd = 0.0
    hurt_t = 0.0
    wob = 0.0
    phase = self.x * 0.017 + self.y * 0.031
    home_x = self.x
    home_y = self.y
    kvx = 0.0
    kvy = 0.0
    state = 0
    state_t = 0.0
    lunge_cd = 0.0
    lx = 0.0
    ly = 0.0
    self.animator.play("hop")


def _sees(hero):
    dx = hero.center_x - self.center_x
    dy = hero.center_y - self.center_y
    d = math.sqrt(dx * dx + dy * dy)
    if d < 1.0 or d > SIGHT:
        return False
    # Solid tiles block the ray, so slimes can't see you through a lake or a
    # cliff (props don't — they aren't collidable).
    hit = world.raycast(self.center_x, self.center_y,
                        dx / d, dy / d, d + 2.0, exclude=self)
    if hit[0] is None:
        return True
    return hit[0].name == "Hero"


def _die():
    emit("slime_died", self.center_x, self.center_y)
    game.set("xp", game.get("xp", 0) + XP)
    destroy(self)


def on_slime_hit(name, dmg, kx, ky):
    global hp, hurt_t, kvx, kvy, state
    if not alive or name != self.name:
        return
    hp = hp - dmg
    hurt_t = 0.14
    state = 0              # a hit interrupts any wind-up
    kvx = kx * KNOCK
    kvy = ky * KNOCK
    self.animator.play("hurt")
    if hp <= 0:
        game.increment("kills")
        _die()


def on_update(dt):
    global hit_cd, hurt_t, wob, kvx, kvy, hp
    global state, state_t, lunge_cd, lx, ly
    if not alive or game.get("dead", False):
        return
    hit_cd = max(0.0, hit_cd - dt)
    lunge_cd = max(0.0, lunge_cd - dt)
    wob += dt
    if hurt_t > 0.0:
        hurt_t = max(0.0, hurt_t - dt)
        if hurt_t == 0.0:
            self.animator.play("hop")

    hero = world.find("Hero")
    if hero is None:
        return

    dx = hero.center_x - self.center_x
    dy = hero.center_y - self.center_y
    d = math.sqrt(dx * dx + dy * dy)
    if d < 1e-6:
        d = 1e-6

    vx = 0.0
    vy = 0.0
    if hurt_t > 0.0:
        # Recoil — steer nothing while the knockback plays out.
        vx = kvx
        vy = kvy
        kvx *= 0.85
        kvy *= 0.85
    elif state == 2:
        state_t -= dt
        vx = lx * LUNGE_SPEED
        vy = ly * LUNGE_SPEED
        if state_t <= 0.0:
            state = 0
    elif state == 1:
        state_t -= dt
        vx = 0.0
        vy = 0.0
        self.rotation = math.sin(wob * 42.0) * 9.0     # the shiver
        if state_t <= 0.0:
            state = 2
            state_t = LUNGE_TIME
            lx = dx / d
            ly = dy / d
    else:
        self.rotation *= 0.8
        if _sees(hero) and d < SIGHT:
            if d < COIL_RANGE and lunge_cd <= 0.0:
                state = 1
                state_t = COIL_TIME
                lunge_cd = LUNGE_CD
            else:
                vx = dx / d * CHASE_SPEED
                vy = dy / d * CHASE_SPEED
        else:
            # Wander in a slow circle; drift home when it strays too far.
            hx = home_x - self.x
            hy = home_y - self.y
            if abs(hx) > 230 or abs(hy) > 230:
                hd = math.sqrt(hx * hx + hy * hy)
                vx = hx / hd * WANDER_SPEED
                vy = hy / hd * WANDER_SPEED
            else:
                ang = phase + wob * 0.6
                vx = math.cos(ang) * WANDER_SPEED
                vy = math.sin(ang) * WANDER_SPEED

    self.move_actor(vx * dt, vy * dt)

    # Bump combat (the slime's half — the Hero's half lives in its script).
    if hit_cd <= 0.0:
        for nm in self.get_touching():
            if nm == "Hero":
                hp = hp - BUMP_DMG
                hit_cd = 0.45
                if hp <= 0:
                    game.increment("kills")
                    _die()
                break
'''


def _slime_script(hp, chase, wander, sight, bump, knock, xp, tpl):
    """Bake a variant's stats into the slime script (same code, new numbers)."""
    s = SLIME_SCRIPT
    for token, val in (("__HP__", hp), ("__CHASE__", chase),
                       ("__WANDER__", wander), ("__SIGHT__", sight),
                       ("__BUMP__", bump), ("__KNOCK__", knock), ("__XP__", xp),
                       ("__TPL__", repr(tpl))):
        s = s.replace(token, str(val))
    return s


# ─────────────────────────────────────────────────────────────────────────────
# Feedback actor — the floating damage number every hit spawns
# ─────────────────────────────────────────────────────────────────────────────

FLOAT_SCRIPT = r'''
# A short-lived UI label that drifts upward and is destroyed by its tween's
# on-done (see Hero._float). Nothing to update here.
'''

# ─────────────────────────────────────────────────────────────────────────────
# Boss — the Slime King
# ─────────────────────────────────────────────────────────────────────────────

BOSS_SCRIPT = r'''
# ── Slime King ──────────────────────────────────────────────────────────────
# A lumbering boss: hops after the Hero, telegraphs a slam (a shiver) that
# sends out a damaging shockwave ring, and periodically calls in slimes. The
# manager spawns it once the kill count is high enough and rewards the kill.
# Its spawn()ed name starts with "Boss" so the Hero's contact check bites.

HP = 260
SPEED = 58.0
KNOCK = 60.0
STOMP_CD = 3.4
WINDUP = 0.55
STOMP_R = 120.0
STOMP_DMG = 16
SUMMON_CD = 6.5

hp = HP
hurt_t = 0.0
wob = 0.0
state = 0            # 0 approach, 1 wind-up, 2 recover
state_t = 0.0
stomp_cd = 0.0
summon_cd = 0.0
kvx = 0.0
kvy = 0.0
alive = True


def on_start():
    global hp, hurt_t, wob, state, state_t, stomp_cd, summon_cd, kvx, kvy, alive
    if self.name == "BossTpl":
        alive = False          # the hidden template itself never acts
        return
    alive = True
    hp = HP
    hurt_t = 0.0
    wob = 0.0
    state = 0
    state_t = 0.0
    stomp_cd = STOMP_CD
    summon_cd = SUMMON_CD
    kvx = 0.0
    kvy = 0.0
    self.animator.play("hop")
    game.set("boss", self.name)
    game.set("boss_hp", hp)
    game.set("boss_max", HP)


def _killp(o):
    def _f():
        destroy(o)
    return _f


def _shock(x, y):
    for i in range(18):
        ang = 6.2831853 * i / 18.0
        p = world.create_part(x, y, 6, 6, name="Shock", color=(184, 244, 206),
                              shape="circle", collidable=False, z_index=29)
        if p is None:
            continue
        tween(p, "x", x + math.cos(ang) * 96.0, 0.4, "ease_out")
        tween(p, "y", y + math.sin(ang) * 96.0, 0.4, "ease_out")
        tween(p, "width", 1.0, 0.4, "ease_out")
        tween(p, "height", 1.0, 0.4, "ease_out")
        after(0.4, _killp(p))


def _stomp():
    hero = world.find("Hero")
    cam = world.find("Camera")
    if cam is not None:
        cam.shake(13, 0.32)
    _shock(self.center_x, self.center_y)
    if hero is not None:
        dx = hero.center_x - self.center_x
        dy = hero.center_y - self.center_y
        if math.sqrt(dx * dx + dy * dy) < STOMP_R:
            game.set("hp", game.get("hp", 100) - STOMP_DMG)


def on_boss_hit(name, dmg, kx, ky):
    global hp, hurt_t, kvx, kvy
    if not alive or name != self.name:
        return
    hp = hp - dmg
    hurt_t = 0.12
    kvx = kx * KNOCK
    kvy = ky * KNOCK
    self.animator.play("hurt")
    game.set("boss_hp", max(0, hp))
    if hp <= 0:
        game.increment("bosses")
        emit("boss_died", self.center_x, self.center_y)
        destroy(self)


def on_update(dt):
    global hurt_t, wob, state, state_t, stomp_cd, summon_cd, kvx, kvy
    if not alive or game.get("dead", False):
        return
    wob += dt
    stomp_cd = max(0.0, stomp_cd - dt)
    summon_cd = max(0.0, summon_cd - dt)
    if hurt_t > 0.0:
        hurt_t = max(0.0, hurt_t - dt)
        if hurt_t == 0.0:
            self.animator.play("hop")

    hero = world.find("Hero")
    if hero is None:
        return
    dx = hero.center_x - self.center_x
    dy = hero.center_y - self.center_y
    d = math.sqrt(dx * dx + dy * dy)
    if d < 1e-6:
        d = 1e-6

    vx = 0.0
    vy = 0.0
    if hurt_t > 0.0:
        vx = kvx
        vy = kvy
        kvx *= 0.85
        kvy *= 0.85
    elif state == 1:
        state_t -= dt
        vx = 0.0
        vy = 0.0
        self.rotation = math.sin(wob * 46.0) * 6.0      # brace, about to slam
        if state_t <= 0.0:
            state = 2
            state_t = 0.35
            self.rotation = 0.0
            _stomp()
    elif state == 2:
        state_t -= dt
        vx = 0.0
        vy = 0.0
        if state_t <= 0.0:
            state = 0
    else:
        self.rotation *= 0.8
        if stomp_cd <= 0.0 and d < STOMP_R + 24.0:
            state = 1
            state_t = WINDUP
            stomp_cd = STOMP_CD
        else:
            vx = dx / d * SPEED
            vy = dy / d * SPEED
        if summon_cd <= 0.0:
            summon_cd = SUMMON_CD
            emit("boss_summon", self.center_x, self.center_y)

    self.move_actor(vx * dt, vy * dt)
'''


# ─────────────────────────────────────────────────────────────────────────────
# Terrain director (the World Script)
# ─────────────────────────────────────────────────────────────────────────────

MANAGER_SCRIPT = r'''
# ── Wildlands terrain director ──────────────────────────────────────────────
# Owns everything that isn't one object: the sliding terrain window, biome
# generation, prop / crystal / slime population, and the HUD.

SEED = __SEED__
TILE = __TILE__
GROW = __GROW__
PUMP = __PUMP__

PROP_R = 20              # props exist within this many tiles of Hero
CULL_R = 30              # ...and are removed beyond this
CRYSTAL_R = 26
SLIME_R = 30
SCAN_R = 30              # population considers every tile within this radius
SCAN_BUDGET = 140        # ...but only this many per frame (see _scan_slice)
MAX_SLIMES = 8
MAX_PICKUP = 26.0        # px — walk this close to a crystal to take it
CHEST_PICK = 26.0
CHEST_R = 30
SHRINE_PICK = 30.0
SHRINE_R = 30
BOSS_KILLS = 12          # kills needed to wake the Slime King

# The deed chain shown on the HUD. Each entry: [kind, need, label]; progress is
# measured from the baseline captured when the deed becomes active.
QUESTS = [
    ["slay",   6,  "slay 6 slimes"],
    ["gather", 4,  "gather 4 crystals"],
    ["level",  2,  "reach level 2"],
    ["slay",   16, "slay 16 slimes"],
    ["boss",   1,  "fell the Slime King"],
]

T_DEEP, T_WATER, T_SAND, T_GRASS, T_FOREST, T_ROCK, T_MOUNT, T_SNOW = range(8)

BIOME_TILE = {
    "Deep": (T_DEEP, True), "Water": (T_WATER, True), "Ocean": (T_DEEP, True),
    "Shore": (T_SAND, False), "Beach": (T_SAND, False),
    "Plains": (T_GRASS, False), "Meadow": (T_GRASS, False),
    "Desert": (T_SAND, False), "Forest": (T_FOREST, False),
    "Marsh": (T_GRASS, False), "Rock": (T_ROCK, True),
    "Mountain": (T_MOUNT, True), "Snow": (T_SNOW, False),
}

WALKABLE = ("Shore", "Plains", "Desert", "Forest", "Marsh", "Snow")
LAND = ("Plains", "Forest", "Marsh", "Desert", "Snow")

terrain = None
pending = []
scan_q = []
scan_seen = set()


def on_start():
    global terrain, pending, scan_q, scan_seen
    terrain = world.find("Terrain")
    game.set("hp", 100)
    game.set("max_hp", 100)
    game.set("crystals", 0)
    game.set("kills", 0)
    game.set("dead", False)
    game.set("toast", "")
    game.set("toast_t", 0.0)
    game.set("intro_t", 13.0)
    game.set("pending_tiles", 0)
    game.set("props", {})
    game.set("crystals_at", {})
    game.set("slimes", {})
    game.set("chests", {})
    game.set("shrines", {})
    # Progression
    game.set("xp", 0)
    game.set("level", 1)
    game.set("atk_dmg", 14)
    game.set("move_speed", 190.0)
    game.set("seen_biomes", {})
    # The Slime King
    game.set("boss", None)
    game.set("boss_spawned", False)
    game.set("boss_hp", 0)
    game.set("boss_max", 1)
    game.set("bosses", 0)
    # Deed chain baselines
    game.set("quest_i", 0)
    game.set("qbk", 0)
    game.set("qbc", 0)
    game.set("qbl", 1)
    game.set("qbb", 0)

    hero = world.find("Hero")
    if hero is not None:
        _place_on_land(hero)
    pending = []
    scan_q = []
    scan_seen = set()
    if terrain is not None and hero is not None:
        terrain.stream(hero.center_x, hero.center_y)
        _queue_missing(hero)
        _pump()
        _refill_scan(hero)
    _sync_ui()


# ── Terrain ─────────────────────────────────────────────────────────────────

def _biome(c, r):
    """Deterministic biome from three noise fields — the sandbox `math`
    carries noise/fbm (see procedural.py).

    value_noise/fbm are bell-shaped around 0.5, so the thresholds below
    sit at measured quantiles of this exact field (5% deep, 5% water,
    5% shore, 8% rock, 5% mountain; moisture splits marsh 15 / forest 20
    / plains; temperature adds snow 6% and desert). Frequencies were
    raised to 0.016 / 0.011 / 0.006 so biomes read as patches rather
    than continent-sized blobs; thresholds were re-derived against
    SEED 20261018 with those frequencies."""
    e = math.fbm(c * 0.016, r * 0.016, SEED, 0, octaves=4)
    m = math.fbm(c * 0.011 + 90.0, r * 0.011 + 90.0, SEED, 600, octaves=3)
    t = math.fbm(c * 0.006 + 40.0, r * 0.006 + 40.0, SEED, 300, octaves=3)
    if e < 0.283:
        return "Deep"
    if e < 0.325:
        return "Water"
    if e < 0.354:
        return "Shore"
    if e > 0.756:
        return "Mountain"
    if e > 0.700:
        return "Rock"
    if t < 0.364:
        return "Snow"
    if t > 0.652 and m < 0.401:
        return "Desert"
    if m > 0.663:
        return "Marsh"
    if m > 0.583:
        return "Forest"
    return "Plains"


def _gen_cell(c, r):
    tid, solid = BIOME_TILE[_biome(c, r)]
    terrain.set_tile(c, r, tid)
    terrain.set_solid(c, r, solid)


def _queue_missing(hero):
    """Queue every empty tile in the watched radius for generation,
    nearest-first, so the ground under Hero's feet appears first."""
    global pending
    hx = int(hero.center_x // TILE)
    hy = int(hero.center_y // TILE)
    queue = []
    for r in range(hy - GROW, hy + GROW + 1):
        for c in range(hx - GROW, hx + GROW + 1):
            if terrain.get_tile(c, r) == -1:
                dc = c - hx
                dr = r - hy
                queue.append((dc * dc + dr * dr, c, r))
    # Descending, so pop() (the pump) hands out the closest tiles first.
    queue.sort(reverse=True)
    pending = [(c, r) for _, c, r in queue]
    game.set("pending_tiles", len(pending))


def _pump():
    """Fill a slice of the queue each frame so streaming never hitches."""
    global pending
    if not pending:
        return
    n = min(PUMP, len(pending))
    for _ in range(n):
        c, r = pending.pop()
        _gen_cell(c, r)
    game.set("pending_tiles", len(pending))


def _place_on_land(hero):
    """Nudge Hero onto walkable ground near where it currently stands
    (the starting window's center, or the middle of the card after a
    death). Real land is preferred over a beach: scanning rings outward,
    first pass wants plains/forest/marsh/desert/snow, second pass takes
    any walkable tile."""
    bx = int(hero.center_x // TILE)
    by = int(hero.center_y // TILE)
    for pref in (LAND, WALKABLE):
        for ring in range(0, 50):
            for dr in range(-ring, ring + 1):
                for dc in (-ring, ring):
                    if _spot(hero, bx + dc, by + dr, pref):
                        return
            for dc in range(-ring + 1, ring):
                for dr in (-ring, ring):
                    if _spot(hero, bx + dc, by + dr, pref):
                        return
    return


def _spot(hero, c, r, kinds):
    if _biome(c, r) not in kinds:
        return False
    hero.set_center(c * TILE + TILE / 2.0, r * TILE + TILE / 2.0)
    return True


# ── Population ──────────────────────────────────────────────────────────────

def _prop_kind(b, n):
    if b == "Forest" and n < 0.30:
        return "TreeTpl"
    if b == "Snow" and n < 0.30:
        return "PineTpl"
    if b == "Desert" and n < 0.20:
        return "CactusTpl"
    if b == "Rock" and n < 0.34:
        return "RockTpl"
    if b == "Marsh" and n < 0.26:
        return "ReedTpl"
    if b in ("Plains", "Shore") and n < 0.10:
        return "FlowerTpl"
    if b in ("Plains", "Forest") and n > 0.90:
        return "BushTpl"
    return ""


def _tkey(c, r):
    return "%d,%d" % (c, r)


def _tiles(key):
    parts = key.split(",")
    return int(parts[0]), int(parts[1])


def _away(hero, c, r, px):
    return (abs(c * TILE + TILE / 2.0 - hero.center_x) > px
            and abs(r * TILE + TILE / 2.0 - hero.center_y) > px)


def _refill_scan(hero):
    """Queue every not-yet-visited tile within SCAN_R, nearest-first. Called
    on start and whenever the terrain window recenters, so population costs
    stay proportional to ground actually walked over."""
    global scan_q
    hx = int(hero.center_x // TILE)
    hy = int(hero.center_y // TILE)
    queue = []
    for r in range(hy - SCAN_R, hy + SCAN_R + 1):
        for c in range(hx - SCAN_R, hx + SCAN_R + 1):
            key = _tkey(c, r)
            if key in scan_seen:
                continue
            scan_seen.add(key)
            dc = c - hx
            dr = r - hy
            queue.append((dc * dc + dr * dr, c, r))
    queue.sort(reverse=True)
    for _, c, r in queue:
        scan_q.append((c, r))
    _prune_seen(hero)


def _prune_seen(hero):
    hx = int(hero.center_x // TILE)
    hy = int(hero.center_y // TILE)
    if len(scan_seen) < 5000:
        return
    for key in list(scan_seen):
        c, r = _tiles(key)
        if abs(c - hx) > SCAN_R + 8 or abs(r - hy) > SCAN_R + 8:
            scan_seen.discard(key)


def _cull(hero):
    """Drop everything that has fallen out of its window. Cheap — it walks
    the live objects, not the terrain."""
    hx = int(hero.center_x // TILE)
    hy = int(hero.center_y // TILE)
    live = (("props", CULL_R), ("crystals_at", CRYSTAL_R),
            ("slimes", SLIME_R), ("chests", CHEST_R), ("shrines", SHRINE_R))
    for slot, radius in live:
        book = game.get(slot, {})
        for key in list(book.keys()):
            c, r = _tiles(key)
            if abs(c - hx) > radius or abs(r - hy) > radius:
                obj = world.find(book[key])
                if obj is not None:
                    destroy(obj)
                del book[key]


def _scan_slice(hero):
    """Visit a budget of queued tiles and populate whatever each holds:
    decorative props, a crystal den, or a slime's territory."""
    global scan_q
    if not scan_q:
        return
    hx = int(hero.center_x // TILE)
    hy = int(hero.center_y // TILE)
    props = game.get("props", {})
    cr = game.get("crystals_at", {})
    slimes = game.get("slimes", {})
    chests = game.get("chests", {})
    shrines = game.get("shrines", {})
    n = min(SCAN_BUDGET, len(scan_q))
    for _ in range(n):
        c, r = scan_q.pop()
        dc = abs(c - hx)
        dr = abs(r - hy)
        if dc > SCAN_R or dr > SCAN_R:
            continue
        b = _biome(c, r)
        if b not in WALKABLE:
            continue
        key = _tkey(c, r)

        if key not in props and dc <= PROP_R and dr <= PROP_R:
            np = math.noise(c * 3.1, r * 3.1, SEED, 555)
            kind = _prop_kind(b, np)
            if kind and _away(hero, c, r, 44.0):
                obj = spawn(kind, c * TILE + 6, r * TILE + 4)
                if obj is not None:
                    props[key] = obj.name

        if key not in cr and dc <= CRYSTAL_R and dr <= CRYSTAL_R:
            nc = math.noise(c * 5.3, r * 5.3, SEED, 777)
            if nc < 0.05 and _away(hero, c, r, 60.0):
                obj = spawn("CrystalTpl", c * TILE + 9, r * TILE + 8)
                if obj is not None:
                    cr[key] = obj.name

        if (key not in slimes and dc <= SLIME_R and dr <= SLIME_R
                and len(slimes) < MAX_SLIMES):
            ns = math.noise(c * 4.7, r * 4.7, SEED, 999)
            if (ns < 0.06 and b in ("Plains", "Forest", "Marsh", "Shore")
                    and _away(hero, c, r, 190.0)):
                # A variant by a second noise field: most are commons, the
                # odd brute or sprinter keeps a fight from being routine.
                nv = math.noise(c * 9.1 + 7.0, r * 9.1, SEED, 4321)
                tpl = "SlimeTpl"
                if nv < 0.30:
                    tpl = "BruteTpl"
                elif nv > 0.74:
                    tpl = "SprinterTpl"
                obj = spawn(tpl, c * TILE + 5, r * TILE + 5)
                if obj is not None:
                    slimes[key] = obj.name

        if key not in chests and dc <= CHEST_R and dr <= CHEST_R:
            nch = math.noise(c * 6.1 + 3.0, r * 6.1, SEED, 2468)
            if nch < 0.012 and _away(hero, c, r, 60.0):
                obj = spawn("ChestTpl", c * TILE + 8, r * TILE + 7)
                if obj is not None:
                    chests[key] = obj.name

        if key not in shrines and dc <= SHRINE_R and dr <= SHRINE_R:
            nsh = math.noise(c * 8.7 + 11.0, r * 8.7, SEED, 1357)
            if nsh < 0.005 and _away(hero, c, r, 60.0):
                obj = spawn("ShrineTpl", c * TILE + 8, r * TILE + 6)
                if obj is not None:
                    shrines[key] = obj.name


def _collect_crystals(hero):
    cr = game.get("crystals_at", {})
    for key in list(cr.keys()):
        obj = world.find(cr[key])
        if obj is None:
            del cr[key]
            continue
        dx = obj.center_x - hero.center_x
        dy = obj.center_y - hero.center_y
        if math.sqrt(dx * dx + dy * dy) < MAX_PICKUP:
            destroy(obj)
            del cr[key]
            game.increment("crystals")
            game.set("xp", game.get("xp", 0) + 6)
            game.set("toast", "+1 crystal   the wilds hum")
            game.set("toast_t", 1.2)


# ── Loot, progression & deeds ───────────────────────────────────────────────

def _kill_safe(o):
    def _f():
        destroy(o)
    return _f


def _burst_at(x, y, col, n, reach):
    for i in range(n):
        ang = 6.2831853 * i / n
        p = world.create_part(x, y, 5, 5, name="Spark", color=col,
                              shape="circle", collidable=False, z_index=30)
        if p is None:
            continue
        tween(p, "x", x + math.cos(ang) * reach, 0.32, "ease_out")
        tween(p, "y", y + math.sin(ang) * reach, 0.32, "ease_out")
        tween(p, "width", 1.0, 0.32, "ease_out")
        tween(p, "height", 1.0, 0.32, "ease_out")
        after(0.32, _kill_safe(p))


def _near(hero, obj, radius):
    dx = obj.center_x - hero.center_x
    dy = obj.center_y - hero.center_y
    return math.sqrt(dx * dx + dy * dy) < radius


def _collect_chests(hero):
    """Treasure caches — walk onto one and it pops for crystals, XP and a heal."""
    book = game.get("chests", {})
    for key in list(book.keys()):
        obj = world.find(book[key])
        if obj is None:
            del book[key]
            continue
        if _near(hero, obj, CHEST_PICK):
            _burst_at(obj.center_x, obj.center_y, (255, 220, 120), 10, 30.0)
            game.set("crystals", game.get("crystals", 0) + 3)
            game.set("xp", game.get("xp", 0) + 20)
            game.set("hp", min(game.get("max_hp", 100), game.get("hp", 100) + 15))
            game.set("toast", "a cache!  +3 crystals")
            game.set("toast_t", 1.7)
            destroy(obj)
            del book[key]


def _collect_shrines(hero):
    """Wayside shrines — a full mend and a chunk of XP the first time you reach one."""
    book = game.get("shrines", {})
    for key in list(book.keys()):
        obj = world.find(book[key])
        if obj is None:
            del book[key]
            continue
        if _near(hero, obj, SHRINE_PICK):
            game.set("hp", game.get("max_hp", 100))
            game.set("xp", game.get("xp", 0) + 30)
            game.set("toast", "the shrine mends you")
            game.set("toast_t", 1.9)
            _burst_at(obj.center_x, obj.center_y, (180, 232, 255), 14, 34.0)
            destroy(obj)
            del book[key]


def _level_check():
    """Spend XP on levels: each one is more max HP, a sharper blade and a
    slightly quicker step. Runs every frame so any XP source feeds it."""
    lvl = game.get("level", 1)
    xp = game.get("xp", 0)
    gained = 0
    while gained < 40:
        need = 20 + (lvl - 1) * 18
        if xp < need:
            break
        xp -= need
        lvl += 1
        gained += 1
        game.set("level", lvl)
        game.set("max_hp", game.get("max_hp", 100) + 12)
        game.set("atk_dmg", game.get("atk_dmg", 14) + 3)
        game.set("move_speed", game.get("move_speed", 190.0) + 4.0)
        game.set("hp", game.get("max_hp", 100))
        game.set("toast", "level %d - stronger already" % lvl)
        game.set("toast_t", 1.8)
        world.flash((255, 240, 150), 0.3, 150)
    game.set("xp", xp)


def _quest_have(kind):
    if kind == "slay":
        return game.get("kills", 0) - game.get("qbk", 0)
    if kind == "gather":
        return game.get("crystals", 0) - game.get("qbc", 0)
    if kind == "level":
        return game.get("level", 1) - game.get("qbl", 0)
    return game.get("bosses", 0) - game.get("qbb", 0)


def _quest_rebase():
    game.set("qbk", game.get("kills", 0))
    game.set("qbc", game.get("crystals", 0))
    game.set("qbl", game.get("level", 1))
    game.set("qbb", game.get("bosses", 0))


def _quest():
    """The deed chain: complete the current one for crystals + a mend, then
    the next becomes the goal."""
    qi = game.get("quest_i", 0)
    if qi >= len(QUESTS):
        return
    kind, need, label = QUESTS[qi]
    if _quest_have(kind) >= need:
        game.set("quest_i", qi + 1)
        game.set("crystals", game.get("crystals", 0) + 2)
        game.set("hp", min(game.get("max_hp", 100), game.get("hp", 100) + 12))
        game.set("toast", "deed done: " + label)
        game.set("toast_t", 2.1)
        _quest_rebase()


def _quest_line():
    qi = game.get("quest_i", 0)
    if qi >= len(QUESTS):
        return "all deeds done - roam free"
    kind, need, label = QUESTS[qi]
    have = _quest_have(kind)
    if have > need:
        have = need
    if have < 0:
        have = 0
    return "deed: %s  (%d/%d)" % (label, have, need)


def _discover(hero):
    """Note every biome you set foot in; each new one is a little XP."""
    b = _biome(int(hero.center_x // TILE), int(hero.center_y // TILE))
    seen = game.get("seen_biomes", {})
    if b not in seen:
        seen[b] = 1
        game.set("xp", game.get("xp", 0) + 8)
        game.set("toast", "discovered: " + b)
        game.set("toast_t", 1.5)


def _boss_check(hero):
    """Once enough slimes are down and no king walks, raise one on land."""
    if game.get("boss") or game.get("boss_spawned", False):
        return
    if game.get("kills", 0) < BOSS_KILLS:
        return
    bc = int(hero.center_x // TILE)
    br = int(hero.center_y // TILE)
    for off in (7, -7, 0, 5, -5, 10):
        c = bc + off
        r = br
        if _biome(c, r) in WALKABLE:
            game.set("boss_spawned", True)
            b = spawn("BossTpl", c * TILE + 9, r * TILE + 8)
            if b is not None:
                game.set("boss", b.name)
            game.set("toast", "the Slime King rises")
            game.set("toast_t", 2.6)
            return


def on_boss_died(x, y):
    game.set("boss", None)
    game.set("boss_hp", 0)
    game.set("crystals", game.get("crystals", 0) + 8)
    game.set("xp", game.get("xp", 0) + 120)
    _burst_at(x, y, (150, 220, 160), 16, 48.0)
    world.flash((255, 255, 255), 0.5, 210)
    game.set("toast", "the Slime King falls - the wilds remember")
    game.set("toast_t", 2.6)


def on_boss_summon(x, y):
    slimes = game.get("slimes", {})
    if len(slimes) >= MAX_SLIMES + 4:
        return
    c = int(x // TILE)
    r = int(y // TILE)
    for off in (2, -2):
        key = _tkey(c + off, r)
        if key in slimes:
            continue
        obj = spawn("SlimeTpl", (c + off) * TILE + 5, r * TILE + 5)
        if obj is not None:
            slimes[key] = obj.name


# ── HUD ─────────────────────────────────────────────────────────────────────

def _sync_ui():
    hp = game.get("hp", 100)
    mx = game.get("max_hp", 100)

    bar = world.find("HpBar")
    if bar is not None:
        bar.max_value = mx
        bar.value = hp

    xb = world.find("XpBar")
    if xb is not None:
        xb.max_value = 20 + (game.get("level", 1) - 1) * 18
        xb.value = game.get("xp", 0)
    lv = world.find("LevelLbl")
    if lv is not None:
        lv.text = "LV %d" % game.get("level", 1)

    bb = world.find("BossBar")
    if bb is not None:
        live = game.get("boss") is not None
        bb.visible = live
        if live:
            bb.max_value = max(1, game.get("boss_max", 1))
            bb.value = game.get("boss_hp", 0)
    bn = world.find("BossName")
    if bn is not None:
        bn.visible = game.get("boss") is not None

    ql = world.find("QuestLbl")
    if ql is not None:
        ql.text = _quest_line()

    hero = world.find("Hero")
    if hero is not None:
        b = _biome(int(hero.center_x // TILE), int(hero.center_y // TILE))
        lb = world.find("BiomeLbl")
        if lb is not None:
            lb.text = b
        cb = world.find("CoordLbl")
        if cb is not None:
            cb.text = "x %d   y %d" % (int(hero.center_x), int(hero.center_y))

    cr = world.find("CrystalLbl")
    if cr is not None:
        cr.text = "crystals  %d" % game.get("crystals", 0)
    kl = world.find("KillLbl")
    if kl is not None:
        kl.text = "slimes  %d" % game.get("kills", 0)
    sn = world.find("SeenLbl")
    if sn is not None:
        sn.text = "biomes %d/7" % len(game.get("seen_biomes", {}))

    pn = world.find("PendingLbl")
    if pn is not None:
        left = game.get("pending_tiles", 0)
        pn.text = "chiseling terrain... %d" % left if left else ""

    toast = world.find("Toast")
    if toast is not None:
        t = game.get("toast_t", 0.0)
        toast.visible = t > 0.0
        if t > 0.0:
            toast.text = game.get("toast", "")

    hint = world.find("HintLbl")
    if hint is not None:
        hint.visible = game.get("intro_t", 0.0) > 0.0


def _respawn():
    hero = world.find("Hero")
    if hero is None:
        return
    _place_on_land(hero)
    hero.visible = True
    game.set("hp", game.get("max_hp", 100))
    game.set("dead", False)
    game.set("toast", "the wilds give you another breath")
    game.set("toast_t", 1.6)
    panel = world.find("DeadPanel")
    if panel is not None:
        panel.visible = False


def on_keydown(key):
    if key == "r" and game.get("dead", False):
        _respawn()


def on_update(dt):
    toast_t = game.get("toast_t", 0.0)
    if toast_t > 0.0:
        game.set("toast_t", max(0.0, toast_t - dt))
    intro = game.get("intro_t", 0.0)
    if intro > 0.0:
        game.set("intro_t", max(0.0, intro - dt))

    dead = game.get("dead", False)
    panel = world.find("DeadPanel")
    if panel is not None:
        panel.visible = dead
    if dead:
        if panel is not None:
            stats = world.find("DeadStats")
            if stats is not None:
                stats.text = "crystals  %d      slimes  %d" % (
                    game.get("crystals", 0), game.get("kills", 0))
        _sync_ui()
        return

    hero = world.find("Hero")
    if hero is None or terrain is None:
        return

    # 1) Recenter the sliding window whenever Hero's tile crosses a chunk
    # boundary (stream() reports it), 2) chisel a slice of any missing
    # terrain per frame so movement never hitches.
    if terrain.stream(hero.center_x, hero.center_y):
        _queue_missing(hero)
        _refill_scan(hero)

    _pump()
    _cull(hero)

    # Population rides the same budget idea as the terrain: only fully
    # generated ground is ever scanned, a slice at a time.
    if game.get("pending_tiles", 0) == 0:
        _scan_slice(hero)

    _collect_crystals(hero)
    _collect_chests(hero)
    _collect_shrines(hero)
    _discover(hero)
    _boss_check(hero)
    _level_check()
    _quest()
    _sync_ui()
'''

MANAGER_SCRIPT = (MANAGER_SCRIPT
                  .replace("__SEED__", str(SEED))
                  .replace("__TILE__", str(TILE))
                  .replace("__GROW__", str(GROW))
                  .replace("__PUMP__", str(PUMP)))


# ─────────────────────────────────────────────────────────────────────────────
# Object helpers (same shape the other build_*.py use)
# ─────────────────────────────────────────────────────────────────────────────

def add_part(world, name, x, y, w, h, color, *, shape="rectangle",
             collidable=True, physics=False, z=0, y_sorted=False, script=None,
             visible=True):
    p = Part(name=name, x=x, y=y, width=w, height=h)
    p.color = color
    p.shape = shape
    p.collidable = collidable
    p.physics_enabled = physics
    p.z_index = z
    p.y_sorted = y_sorted
    p.visible = visible
    if script:
        p.script = script
    world.objects.append(p)
    return p


def _clip(name, path, fw, fh, cols, rows, idx, fps=8.0, loop=True):
    """Build one AnimationClip from a grid of frames."""
    from animation import SpriteSheet, AnimationClip
    sheet = SpriteSheet(path, frame_w=fw, frame_h=fh, cols=cols, rows=rows)
    sheet.load()
    return AnimationClip(name, sheet, frame_indices=list(idx), fps=fps, loop=loop)


def add_sprite(world, name, x, y, w, h, image, *, clips=(), play=None,
               collidable=True, physics=False, z=0, y_sorted=False,
               script=None, visible=True, color=(240, 240, 240)):
    """A Sprite built from one baked PNG or a sheet of clips.

    `clips` is an iterable of AnimationClip (see _clip); pass the first name
    as `play` to choose the starting animation. Sprites with no clips draw
    their single image (props, the slash flash)."""
    s = Sprite(name=name, x=x, y=y, width=w, height=h)
    s.color = color
    s.collidable = collidable
    s.physics_enabled = physics
    s.z_index = z
    s.y_sorted = y_sorted
    s.visible = visible
    if image:
        s.image_path = image
        s.load_image(image)
    for clip in clips:
        s.animator.add_clip(clip)
    if play:
        s.animator.play(play)
    if script:
        s.script = script
    world.objects.append(s)
    return s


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


def add_panel(world, name, x, y, w, h, *, bg=(20, 24, 20), alpha=200,
              border=(72, 92, 70), visible=True):
    pn = UIPanel(name=name, x=x, y=y, width=w, height=h)
    pn.bg_color = bg
    pn.alpha = alpha
    pn.border_color = border
    pn.border_width = 2
    pn.clip_children = False
    pn.visible = visible
    world.objects.append(pn)
    return pn


def add_bar(world, name, x, y, w, h, *, color=(206, 84, 84),
            low=(214, 72, 72), mid=(224, 186, 78), visible=True):
    b = UIBar(name=name, x=x, y=y, width=w, height=h)
    b.color = color
    b.low_color = low
    b.mid_color = mid
    b.show_text = True
    b.value = 100.0
    b.max_value = 100.0
    b.visible = visible
    world.objects.append(b)
    return b


# ─────────────────────────────────────────────────────────────────────────────
# Sprite art — hand-drawn in code, baked to PNGs at build time
#
# The engine draws Sprites from a sheet and animate clips, so the actors are
# authored here as pixel canvases rather than flat shapes. Everything is
# deterministic, so the same sheet is regenerated byte-for-byte.
# ─────────────────────────────────────────────────────────────────────────────

HERO_FW, HERO_FH = 22, 30      # one hero frame
SLIME_FW, SLIME_FH = 26, 20
CRYSTAL_FW, CRYSTAL_FH = 16, 18

HERO_SHEET     = os.path.join(SPRITE_DIR, "hero.png")
SLIME_SHEET    = os.path.join(SPRITE_DIR, "slime.png")
CRYSTAL_SHEET  = os.path.join(SPRITE_DIR, "crystal.png")
SLASH_IMG      = os.path.join(SPRITE_DIR, "slash.png")

PROP_ART = {
    "TreeTpl":   ("tree.png", 40, 44),
    "PineTpl":   ("pine.png", 34, 46),
    "CactusTpl": ("cactus.png", 18, 34),
    "RockTpl":   ("rock.png", 30, 24),
    "ReedTpl":   ("reed.png", 12, 26),
    "FlowerTpl": ("flower.png", 12, 12),
    "BushTpl":   ("bush.png", 24, 18),
}
PROP_IMG = {k: os.path.join(SPRITE_DIR, v[0]) for k, v in PROP_ART.items()}

CHEST_W, CHEST_H = 24, 20
SHRINE_W, SHRINE_H = 20, 30
CHEST_IMG = os.path.join(SPRITE_DIR, "chest.png")
SHRINE_IMG = os.path.join(SPRITE_DIR, "shrine.png")


def _canvas(w, h):
    import pygame
    return pygame.Surface((w, h), pygame.SRCALPHA)


def _disc(f, cx, cy, r, col, edge=None):
    import pygame
    pygame.draw.circle(f, col, (cx, cy), r)
    if edge:
        pygame.draw.circle(f, edge, (cx, cy), r, 1)


def _draw_hero_frame(f, dirn, col):
    """One 22x30 hero frame. dirn is "down" / "up" / "side" (side faces +x;
    the runner mirrors it for the other direction). `col` is the walk cycle
    step 0..3 — legs and arms swing out of phase."""
    import pygame
    skin = (242, 206, 158)
    hair, hair_l = (74, 50, 38), (98, 70, 52)
    tunic, tunic_d, tunic_l = (74, 132, 206), (52, 102, 172), (104, 166, 232)
    belt, boot, edge = (58, 42, 32), (66, 48, 36), (26, 20, 22)

    pygame.draw.ellipse(f, (22, 26, 32), (4, 27, 14, 4))     # ground shadow
    swing = (0, 1, 0, -1)[col]

    if dirn == "side":
        pygame.draw.rect(f, boot, (6, 25 + swing, 4, 4))
        pygame.draw.rect(f, boot, (11, 25 - swing, 4, 4))
        pygame.draw.rect(f, skin, (13, 16 + swing, 3, 7))     # swinging arm
        pygame.draw.rect(f, tunic, (6, 13, 10, 12))
        pygame.draw.rect(f, tunic_d, (6, 13, 10, 3))
        pygame.draw.rect(f, belt, (6, 21, 10, 2))
        _disc(f, 11, 7, 5, skin, edge)
        pygame.draw.rect(f, hair, (6, 3, 11, 4))
        _disc(f, 11, 5, 5, hair, edge)
        f.set_at((13, 7), edge)                               # one eye
    else:
        pygame.draw.rect(f, boot, (7, 24 + swing, 4, 4))
        pygame.draw.rect(f, boot, (11, 24 - swing, 4, 4))
        pygame.draw.rect(f, tunic_d, (4, 14 + swing, 3, 8))   # arms
        pygame.draw.rect(f, tunic_d, (15, 14 - swing, 3, 8))
        pygame.draw.rect(f, tunic, (6, 13, 10, 12))
        pygame.draw.rect(f, tunic_d, (6, 13, 10, 3))
        pygame.draw.rect(f, tunic_l, (7, 16, 2, 6))
        pygame.draw.rect(f, belt, (6, 21, 10, 2))
        _disc(f, 11, 7, 5, skin, edge)
        pygame.draw.rect(f, hair if dirn == "up" else hair_l, (6, 3, 11, 4))
        _disc(f, 11, 5, 5, hair, edge)
        if dirn == "down":
            f.set_at((9, 7), edge)
            f.set_at((13, 7), edge)


def _draw_slime_frame(f, idx, flash=False):
    """One 26x20 slime frame; idx 0..3 is a squash/stretch hop cycle."""
    import pygame
    base = (255, 255, 255) if flash else (108, 202, 122)
    light = (255, 255, 255) if flash else (162, 232, 174)
    edge = (255, 255, 255) if flash else (28, 66, 44)
    w, h, top = [(22, 14, 4), (24, 11, 7), (20, 15, 3), (23, 12, 6)][idx]
    x = (26 - w) // 2
    pygame.draw.ellipse(f, edge, (x, top + 4, w, h))
    pygame.draw.ellipse(f, base, (x + 1, top + 4, w - 1, h - 1))
    pygame.draw.ellipse(f, light, (x + 3, top + 5, w // 2, max(2, h // 2)))
    if not flash:
        pygame.draw.circle(f, edge, (x + w // 2 - 4, top + 7), 2)
        pygame.draw.circle(f, edge, (x + w // 2 + 4, top + 7), 2)


def _draw_crystal_frame(f, idx):
    import pygame
    edge, body, glow = (40, 120, 150), (128, 224, 250), (232, 252, 255)
    pts = [(8, 0), (15, 9), (8, 18), (1, 9)]
    pygame.draw.polygon(f, edge, pts)
    pygame.draw.polygon(f, body, [(8, 2), (13, 9), (8, 16), (3, 9)])
    sy = (3, 6, 9, 6)[idx]
    pygame.draw.polygon(f, glow, [(8, sy - 2), (11, sy), (8, sy + 2), (5, sy)])


def _draw_prop(f, name):
    import pygame
    if name == "TreeTpl":
        pygame.draw.rect(f, (84, 58, 40), (18, 30, 5, 14))
        for cx, cy, r, c in ((20, 18, 13, (34, 118, 56)),
                             (12, 22, 10, (48, 144, 68)),
                             (29, 22, 10, (48, 144, 68)),
                             (20, 13, 9, (60, 162, 80))):
            _disc(f, cx, cy, r, c, (24, 74, 40))
    elif name == "PineTpl":
        pygame.draw.rect(f, (84, 58, 40), (15, 37, 5, 9))
        for apex, yb, halfw, c in ((4, 20, 12, (30, 96, 52)),
                                   (16, 31, 14, (38, 116, 60)),
                                   (27, 39, 12, (46, 136, 70))):
            pygame.draw.polygon(f, c, [(17, apex), (17 - halfw, yb), (17 + halfw, yb)])
            pygame.draw.polygon(f, (22, 70, 40),
                                [(17, apex), (17 - halfw, yb), (17 + halfw, yb)], 1)
    elif name == "CactusTpl":
        pygame.draw.rect(f, (86, 156, 84), (7, 5, 5, 27))
        pygame.draw.rect(f, (74, 140, 74), (2, 12, 4, 8))
        pygame.draw.rect(f, (74, 140, 74), (13, 9, 4, 10))
        pygame.draw.rect(f, (110, 186, 104), (8, 6, 2, 24))
        pygame.draw.rect(f, (46, 96, 50), (7, 5, 5, 27), 1)
    elif name == "RockTpl":
        pts = [(2, 22), (0, 13), (8, 4), (20, 3), (29, 11), (28, 22)]
        pygame.draw.polygon(f, (124, 120, 126), pts)
        pygame.draw.polygon(f, (92, 88, 96), pts, 2)
        pygame.draw.polygon(f, (152, 150, 158), [(8, 7), (18, 6), (12, 13)])
    elif name == "ReedTpl":
        for x, h, c in ((2, 18, (120, 156, 88)), (5, 26, (138, 176, 100)),
                        (9, 20, (120, 156, 88))):
            pygame.draw.line(f, c, (x, 26), (x, 26 - h), 1)
            pygame.draw.polygon(f, (168, 176, 96), [(x - 1, 26 - h), (x + 1, 26 - h), (x, 26 - h - 4)])
    elif name == "FlowerTpl":
        pygame.draw.line(f, (76, 140, 72), (6, 11), (6, 6), 1)
        for a in range(5):
            import math as _m
            px = 6 + int(_m.cos(a * 1.2566) * 3)
            py = 5 + int(_m.sin(a * 1.2566) * 3)
            _disc(f, px, py, 2, (238, 150, 210))
        _disc(f, 6, 5, 2, (250, 226, 120))
    elif name == "BushTpl":
        for cx, cy, r, c in ((7, 11, 6, (60, 128, 66)), (17, 11, 6, (60, 128, 66)),
                             (12, 8, 7, (76, 156, 82))):
            _disc(f, cx, cy, r, c, (34, 82, 44))


def _draw_chest(f):
    """A little locked chest: wooden box, iron bands, a gold clasp."""
    import pygame
    body = (120, 82, 46)
    body_d = (92, 60, 32)
    iron = (70, 66, 78)
    gold = (238, 200, 96)
    pygame.draw.rect(f, body_d, (1, 8, 22, 11))
    pygame.draw.rect(f, body, (2, 9, 20, 9))
    pygame.draw.ellipse(f, body, (1, 2, 22, 14))
    pygame.draw.ellipse(f, body_d, (1, 2, 22, 14), 1)
    pygame.draw.rect(f, iron, (10, 2, 4, 18))
    pygame.draw.rect(f, iron, (1, 8, 22, 3))
    pygame.draw.rect(f, gold, (9, 9, 6, 4))
    f.set_at((11, 11), (60, 44, 20))


def _draw_shrine(f):
    """A small rune-stone shrine on a plinth."""
    import pygame
    stone = (150, 150, 162)
    stone_d = (108, 108, 122)
    glow = (150, 226, 255)
    pygame.draw.rect(f, stone_d, (3, 24, 14, 5))
    pygame.draw.polygon(f, stone, [(6, 4), (14, 4), (17, 24), (3, 24)])
    pygame.draw.polygon(f, stone_d, [(6, 4), (14, 4), (17, 24), (3, 24)], 1)
    for y in (9, 15):
        pygame.draw.line(f, glow, (7, y), (13, y), 1)
    _disc(f, 10, 5, 2, glow)


def _draw_slash(f, w=40, h=40):
    """A crescent slash flash; the runner rotates it to the swing angle."""
    import pygame
    cx = cy = w // 2
    for i, r in enumerate((10, 13, 16)):
        a = max(60, 190 - i * 55)
        rect = pygame.Rect(cx - r, cy - r, r * 2, r * 2)
        arc = pygame.Surface((w, h), pygame.SRCALPHA)
        pygame.draw.arc(arc, (255, 252, 224, a), rect, -1.15, 1.15, 4)
        f.blit(arc, (0, 0))


def build_sprites():
    """Write every sheet and image the game needs, one per artist pass."""
    import pygame
    os.makedirs(SPRITE_DIR, exist_ok=True)

    sheet = _canvas(HERO_FW * 4, HERO_FH * 3)
    for row, dirn in enumerate(("down", "up", "side")):
        for col in range(4):
            f = _canvas(HERO_FW, HERO_FH)
            _draw_hero_frame(f, dirn, col)
            sheet.blit(f, (col * HERO_FW, row * HERO_FH))
    pygame.image.save(sheet, HERO_SHEET)

    sheet = _canvas(SLIME_FW * 5, SLIME_FH)
    for i in range(4):
        f = _canvas(SLIME_FW, SLIME_FH)
        _draw_slime_frame(f, i)
        sheet.blit(f, (i * SLIME_FW, 0))
    f = _canvas(SLIME_FW, SLIME_FH)
    _draw_slime_frame(f, 0, flash=True)
    sheet.blit(f, (4 * SLIME_FW, 0))
    pygame.image.save(sheet, SLIME_SHEET)

    sheet = _canvas(CRYSTAL_FW * 4, CRYSTAL_FH)
    for i in range(4):
        f = _canvas(CRYSTAL_FW, CRYSTAL_FH)
        _draw_crystal_frame(f, i)
        sheet.blit(f, (i * CRYSTAL_FW, 0))
    pygame.image.save(sheet, CRYSTAL_SHEET)

    f = _canvas(40, 40)
    _draw_slash(f)
    pygame.image.save(f, SLASH_IMG)

    for name, (fname, w, h) in PROP_ART.items():
        f = _canvas(w, h)
        _draw_prop(f, name)
        pygame.image.save(f, os.path.join(SPRITE_DIR, fname))

    f = _canvas(CHEST_W, CHEST_H)
    _draw_chest(f)
    pygame.image.save(f, CHEST_IMG)

    f = _canvas(SHRINE_W, SHRINE_H)
    _draw_shrine(f)
    pygame.image.save(f, SHRINE_IMG)

    return True


# ─────────────────────────────────────────────────────────────────────────────
# Tileset — one flat 32px tile per biome, written to assets/tilesets
# ─────────────────────────────────────────────────────────────────────────────

def build_tileset(path):
    """Render the biome tileset PNG (8 tiles of TILE px, 4 per row) that
    the streaming Terrain tilemap slices. Each tile is a flat biome
    colour with a few deterministic speckles so large fields don't look
    like a single solid blob."""
    _os = os.environ
    _os.setdefault("SDL_VIDEODRIVER", "dummy")
    _os.setdefault("SDL_AUDIODRIVER", "dummy")

    import pygame

    os.makedirs(os.path.dirname(path), exist_ok=True)
    owns = not pygame.get_init()
    if owns:
        pygame.init()
    try:
        cols = 4
        rows = 2
        sheet = pygame.Surface((cols * TILE, rows * TILE))
        for tid in range(8):
            base = TILE_COLORS[tid]
            darker = tuple(max(0, c - 26) for c in base)
            lighter = tuple(min(255, c + 22) for c in base)
            cell = pygame.Surface((TILE, TILE))
            cell.fill(base)
            seed = 1729 + tid * 131
            for i in range(26):
                seed = (seed * 1103515245 + 12345) & 0x7FFFFFFF
                x = seed % TILE
                seed = (seed * 1103515245 + 12345) & 0x7FFFFFFF
                y = seed % TILE
                pygame.draw.rect(cell, darker if i % 3 else lighter, (x, y, 3, 3))
            # Bottom lip reads as a subtle tile edge and gives the ground
            # some direction.
            pygame.draw.line(cell, darker, (0, TILE - 2), (TILE - 1, TILE - 2), 2)
            sheet.blit(cell, ((tid % cols) * TILE, (tid // cols) * TILE))
        pygame.image.save(sheet, path)
        return True
    finally:
        if owns:
            pygame.quit()


# ─────────────────────────────────────────────────────────────────────────────
# World
# ─────────────────────────────────────────────────────────────────────────────

def build_world():
    world = World()
    world.gravity = 0.0    # top-down

    cam = world.objects[0]
    cam.follow_target = "Hero"
    cam.follow_speed = 10.0     # tight, smooth lerp follow (no deadzone
    cam.deadzone_w = 0          # stick-slip -> no camera micro-jitter)
    cam.deadzone_h = 0
    cam.bounds_enabled = False
    cam.zoom = 1.0

    # ── The streaming terrain window ───────────────────────────────────────
    tm = Tilemap(name="Terrain", x=0, y=0,
                 columns=WIN_COLS, rows=WIN_ROWS, tile_size=TILE)
    tm.tileset_path = TILESET_PATH
    tm.streaming = True
    tm.chunk_size = CHUNK
    tm.stream_radius = STREAM_RADIUS
    tm.tile_collision = True
    tm.collidable = False
    tm.z_index = -10
    world.objects.append(tm)

    # ── Hero ───────────────────────────────────────────────────────────────
    hx = HERO_START_TILE[0] * TILE + TILE / 2.0
    hy = HERO_START_TILE[1] * TILE + TILE / 2.0
    hero_clips = [
        _clip("walk_down", HERO_SHEET, HERO_FW, HERO_FH, 4, 3, (0, 1, 2, 3), 9.0),
        _clip("walk_up",   HERO_SHEET, HERO_FW, HERO_FH, 4, 3, (4, 5, 6, 7), 9.0),
        _clip("walk_side", HERO_SHEET, HERO_FW, HERO_FH, 4, 3, (8, 9, 10, 11), 9.0),
    ]
    add_sprite(world, "Hero", hx - HERO_FW / 2.0, hy - HERO_FH / 2.0,
               HERO_FW, HERO_FH, HERO_SHEET, clips=hero_clips,
               play="walk_down", collidable=True, physics=False, z=10,
               y_sorted=True, script=HERO_SCRIPT)
    # A little shadow so the foot-sort is easy to read.
    add_part(world, "HeroShadow", hx - 16, hy + 8, 32, 12, (26, 34, 26),
             shape="circle", collidable=False, z=-9)

    # ── Population templates (hidden; spawn() clones these) ────────────────
    for tname, (fname, tw, th) in PROP_ART.items():
        add_sprite(world, tname, 0, 0, tw, th, PROP_IMG[tname],
                   collidable=False, z=10, y_sorted=True, visible=False)
    crystal_clips = [
        _clip("shimmer", CRYSTAL_SHEET, CRYSTAL_FW, CRYSTAL_FH, 4, 1,
              (0, 1, 2, 3), 6.0),
    ]
    add_sprite(world, "CrystalTpl", 0, 0, CRYSTAL_FW, CRYSTAL_FH, CRYSTAL_SHEET,
               clips=crystal_clips, play="shimmer", collidable=False, z=12,
               y_sorted=True, visible=False)
    slime_clips = [
        _clip("hop", SLIME_SHEET, SLIME_FW, SLIME_FH, 5, 1, (0, 1, 2, 3), 8.0),
        _clip("hurt", SLIME_SHEET, SLIME_FW, SLIME_FH, 5, 1, (4,), 8.0,
              loop=False),
    ]
    add_sprite(world, "SlimeTpl", 0, 0, SLIME_FW, SLIME_FH, SLIME_SHEET,
               clips=slime_clips, play="hop", collidable=True, physics=False,
               z=10, y_sorted=True, visible=False,
               script=_slime_script(26, 76.0, 32.0, 215.0, 13, 250.0, 10,
                                    "SlimeTpl"))
    # Variants — same sheet, different size and baked stats.
    add_sprite(world, "BruteTpl", 0, 0, 38, 28, SLIME_SHEET,
               clips=slime_clips, play="hop", collidable=True, physics=False,
               z=10, y_sorted=True, visible=False,
               script=_slime_script(64, 58.0, 24.0, 235.0, 18, 150.0, 26,
                                    "BruteTpl"))
    add_sprite(world, "SprinterTpl", 0, 0, 20, 15, SLIME_SHEET,
               clips=slime_clips, play="hop", collidable=True, physics=False,
               z=10, y_sorted=True, visible=False,
               script=_slime_script(14, 122.0, 48.0, 240.0, 8, 340.0, 14,
                                    "SprinterTpl"))
    # The Slime King — big, slow, telegraphed slam, calls in friends.
    add_sprite(world, "BossTpl", 0, 0, 72, 56, SLIME_SHEET,
               clips=slime_clips, play="hop", collidable=True, physics=False,
               z=9, y_sorted=True, visible=False, script=BOSS_SCRIPT)

    # ── Exploration templates (hidden; spawned rarely, collected by the manager)
    add_sprite(world, "ChestTpl", 0, 0, CHEST_W, CHEST_H, CHEST_IMG,
               collidable=False, z=10, y_sorted=True, visible=False)
    add_sprite(world, "ShrineTpl", 0, 0, SHRINE_W, SHRINE_H, SHRINE_IMG,
               collidable=False, z=10, y_sorted=True, visible=False)

    # ── Feedback templates (hidden; spawned per hit) ───────────────────────
    add_sprite(world, "SlashTpl", 0, 0, 40, 40, SLASH_IMG, collidable=False,
               z=11, visible=False)
    add_label(world, "FloatTpl", 0, 0, 60, 20, "", size=16,
              color=(255, 236, 150), align="center", visible=False)

    # ── HUD ────────────────────────────────────────────────────────────────
    add_panel(world, "HudPanel", 10, 10, 320, 118, bg=(18, 26, 20), alpha=196)
    add_label(world, "HpLabel", 22, 14, 60, 18, "HP", size=14,
              color=(224, 236, 220))
    add_bar(world, "HpBar", 22, 32, 186, 16)
    add_bar(world, "XpBar", 22, 56, 186, 10, color=(120, 170, 240),
            low=(120, 170, 240), mid=(150, 200, 255))
    add_label(world, "LevelLbl", 214, 52, 100, 18, "LV 1", size=15,
              color=(196, 214, 255), align="right")
    add_label(world, "BiomeLbl", 22, 74, 200, 22, "Plains", size=18,
              color=(255, 240, 190))
    add_label(world, "PendingLbl", 22, 98, 300, 16, "", size=11,
              color=(150, 168, 148))
    add_label(world, "CoordLbl", 236, 14, 86, 16, "", size=12,
              color=(186, 200, 184), align="right")
    add_label(world, "CrystalLbl", 236, 34, 86, 16, "crystals  0", size=12,
              color=(150, 226, 255), align="right")
    add_label(world, "KillLbl", 236, 52, 86, 16, "slimes  0", size=12,
              color=(190, 236, 176), align="right")
    add_label(world, "SeenLbl", 236, 70, 86, 16, "biomes 1/7", size=12,
              color=(214, 200, 246), align="right")

    add_label(world, "QuestLbl", 12, 134, 460, 20, "", size=14,
              color=(255, 230, 168))

    # Boss health — only shown while the Slime King lives.
    add_bar(world, "BossBar", 360, 16, 300, 16, color=(150, 92, 196),
            low=(150, 92, 196), mid=(178, 128, 226), visible=False)
    add_label(world, "BossName", 360, 36, 300, 20, "THE SLIME KING", size=15,
              color=(226, 190, 255), align="center", visible=False)

    add_label(world, "Toast", 200, 104, 620, 26, "", size=18,
              color=(255, 244, 200), align="center")

    add_panel(world, "HintPanel", 140, 566, 740, 40, bg=(16, 22, 18),
              alpha=180, border=(60, 78, 62))
    add_label(world, "HintLbl", 150, 574, 720, 24,
              "WASD move   space swings   shift rolls   slay the wilds   take the deeds   beware the King",
              size=13, color=(206, 222, 200), align="center")

    # ── Death card ─────────────────────────────────────────────────────────
    add_panel(world, "DeadPanel", 190, 190, 640, 230, bg=(20, 14, 16),
              alpha=238, border=(96, 60, 60), visible=False)
    add_label(world, "DeadTitle", 190, 216, 640, 52, "THE WILDS TAKE YOU",
              size=38, color=(255, 132, 132), align="center", visible=False)
    add_label(world, "DeadStats", 190, 286, 640, 30, "", size=20,
              color=(226, 220, 206), align="center", visible=False)
    add_label(world, "DeadHint", 190, 348, 640, 26, "R to rise again",
              size=17, color=(206, 190, 190), align="center", visible=False)

    # ── Terrain director ───────────────────────────────────────────────────
    mgr = world.add_world_script(name="GameManager")
    mgr.script = MANAGER_SCRIPT

    return world


def render_thumbnail(world, path, frames=160):
    _os = os.environ
    _os.setdefault("SDL_VIDEODRIVER", "dummy")
    _os.setdefault("SDL_AUDIODRIVER", "dummy")

    import pygame
    pygame.init()
    from game_config import GAME_WIDTH as _GW, GAME_HEIGHT as _GH
    pygame.display.set_mode((_GW, _GH))   # headless video mode for convert_alpha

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
    # Let the intro hint fade so the shot shows the plain world.
    _bt._engine_game.set("intro_t", 0.0)
    _step(30)

    renderer = Renderer()
    if cam is not None:
        renderer.cam_x, renderer.cam_y, renderer.zoom = cam.update(
            1 / 60, world, GAME_WIDTH, GAME_HEIGHT)

    try:
        surface = pygame.Surface((GAME_WIDTH, GAME_HEIGHT))
        surface.fill((30, 42, 34))
        renderer.draw_objects(surface, pygame.Rect(0, 0, GAME_WIDTH, GAME_HEIGHT),
                              world, None, dt=1 / 60)
        pygame.image.save(surface, path)
    finally:
        for name in ("_engine_physics", "_engine_tweens", "_engine_timers",
                     "_engine_save", "_engine_game", "_engine_world",
                     "_engine_scripts", "_engine_time"):
            setattr(_bt, name, None)
    return True


# The artwork objects worth reusing elsewhere: scene object name -> the name
# they take on in the global Prefab Browser (F9).
PREFAB_EXPORTS = [
    ("Hero",        "Wildlands Hero"),
    ("SlimeTpl",    "Wildlands Slime"),
    ("BruteTpl",    "Wildlands Slime Brute"),
    ("SprinterTpl", "Wildlands Slime Sprinter"),
    ("BossTpl",     "Wildlands Slime King"),
    ("CrystalTpl",  "Wildlands Crystal"),
    ("ChestTpl",    "Wildlands Chest"),
    ("ShrineTpl",   "Wildlands Shrine"),
    ("SlashTpl",    "Wildlands Slash"),
    ("TreeTpl",     "Wildlands Tree"),
    ("PineTpl",     "Wildlands Pine"),
    ("CactusTpl",   "Wildlands Cactus"),
    ("RockTpl",     "Wildlands Rock"),
    ("ReedTpl",     "Wildlands Reed"),
    ("FlowerTpl",   "Wildlands Flower"),
    ("BushTpl",     "Wildlands Bush"),
]


def save_prefabs(world, prefabs_dir=None):
    """Export the Wildlands art objects (hero, enemy, pickup, slash, props)
    into the prefab library (prefabs/*.prefab.json) so they can be dragged
    out of the Prefab Browser (F9) into any scene. The in-scene templates are
    hidden; each is exported visible so a placed copy shows."""
    from prefab_manager import PrefabManager
    pm = PrefabManager(prefabs_dir)
    by_name = {o.name: o for o in world.objects}
    saved = []
    for obj_name, prefab_name in PREFAB_EXPORTS:
        obj = by_name.get(obj_name)
        if obj is None:
            continue
        was_visible = getattr(obj, "visible", True)
        obj.visible = True
        try:
            pm.save_prefab(prefab_name, world, obj)
            saved.append(prefab_name)
        finally:
            obj.visible = was_visible
    return saved


def main():
    os.makedirs("projects", exist_ok=True)
    # Sprites load their PNGs the moment they're built, and convert_alpha()
    # needs a (headless) display — set one up before build_world runs.
    os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
    os.environ.setdefault("SDL_AUDIODRIVER", "dummy")
    import pygame
    if not pygame.get_init():
        pygame.init()
    pygame.display.set_mode((1, 1))
    world = build_world()
    try:
        build_sprites()
        print(f"  sprites -> {SPRITE_DIR}")
    except Exception as e:
        print(f"  (sprites skipped: {e})")
    try:
        build_tileset(TILESET_PATH)
        print(f"  tileset -> {TILESET_PATH}")
    except Exception as e:
        print(f"  (tileset skipped: {e})")
    world.save(OUT_PATH)
    print(f"Saved project -> {OUT_PATH}")
    print(f"  {len(world.objects)} objects, "
          f"{len(world.world_scripts)} world script(s)")
    try:
        names = save_prefabs(world)
        print(f"  prefabs -> prefabs/  ({len(names)} saved)")
    except Exception as e:
        print(f"  (prefabs skipped: {e})")
    try:
        render_thumbnail(world, os.path.join("projects", PROJECT_NAME + ".png"))
        print(f"  thumbnail -> projects/{PROJECT_NAME}.png")
    except Exception as e:
        print(f"  (thumbnail skipped: {e})")
    print(f"Play it:  python launcher.py   (click the {PROJECT_NAME} card)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
