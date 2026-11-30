"""
build_echoes.py — Builds "Echoes of the Forgotten World", an open-world 2D
action RPG, as a ready-to-play engine project.

Run:   python build_echoes.py
Play:  python launcher.py   (click the "Echoes of the Forgotten World" card)

This file builds STAGE 1 (Playable Prototype) of the game:
  * free-roam movement + camera + collisions
  * a small test region ("Verdant Hollow")
  * a data-driven enemy system — one reused ENEMY_SCRIPT with two kinds
    (a melee "Husk" and a ranged "Wisp") that share AI, telegraphs, health
    bars, XP/gold drops and respawn
  * responsive melee combat: 3-hit combo, crits, knockback, damage numbers
  * player health, stamina, dodge-roll with i-frames, sprint
  * XP / leveling with a level-up reward loop
  * a chest + an "Echo Shrine" that foreshadows the Echo system (Stage 4)

Everything is DATA-DRIVEN: WEAPONS / ENEMY_TYPES / SKILLS / ECHOES tables at
the top of this file. New enemies or skills (later stages) are added by adding
a row, not by writing a new script.

Engine rules respected (see SCRIPTING_GUIDE.md / engine_api.py):
  * scripts may only assign the SELF_WRITABLE attributes on `self`
  * custom state lives in module-level globals (declared `global`) or game.*
  * no `import` inside scripts (math/random/pygame are already globals)
"""

import os

from world import World
from objects import Part
from ui_objects import UILabel, UIPanel, UIBar
from components import ColliderComponent, TagComponent

PROJECT_NAME = "Echoes of the Forgotten World"
OUT_PATH = os.path.join("projects", PROJECT_NAME + ".json")

MAP_W, MAP_H = 2400, 1800       # Stage 1 region: "Verdant Hollow"
CAM_ZOOM = 1.0
DMG_SLOTS = 10


# ─────────────────────────────────────────────────────────────────────────────
# DATA TABLES  (the whole game is described here — see §19 data-driven design)
# ─────────────────────────────────────────────────────────────────────────────

# Weapons: only the sword is live in Stage 1, but the shape is ready for the
# other six categories (greatsword / dagger / spear / bow / staff / gauntlet).
WEAPONS = {
    "sword": {"damage": 10, "reach": 74.0, "arc": 0.40,
              "combo": (8, 9, 15), "cd": (0.24, 0.24, 0.40)},
}

# Enemy kinds. `ranged` picks the behaviour inside the ONE shared ENEMY_SCRIPT.
ENEMY_TYPES = {
    "husk": {"hp": 44, "dmg": 9, "speed": 92.0, "xp": 18, "gold": 4,
             "ranged": False, "aggro": 330.0, "atk_range": 48.0,
             "windup": 0.45, "atk_cd": 1.10, "proj_speed": 0.0,
             "color": (150, 110, 90), "w": 30.0, "h": 34.0},
    "wisp": {"hp": 28, "dmg": 7, "speed": 74.0, "xp": 22, "gold": 6,
             "ranged": True, "aggro": 430.0, "atk_range": 300.0,
             "windup": 0.60, "atk_cd": 1.55, "proj_speed": 300.0,
             "color": (120, 170, 220), "w": 26.0, "h": 26.0},
}

# Skill branches (Stage 2). Present so the data model is real from day one.
SKILLS = {
    "flame":  ["flame_bolt", "blazing_dash", "inferno_ring", "meteor_fall", "phoenix_rebirth"],
    "frost":  ["frost_shard", "frozen_ground", "glacial_step", "ice_prison", "absolute_zero"],
    "shadow": ["shadow_step", "night_slash", "shadow_clone", "dark_chains", "eclipse"],
    "storm":  ["lightning_spear", "chain_lightning", "thunder_step", "storm_field", "tempest"],
    "guard":  ["iron_skin", "earthquake", "aegis", "counterstrike", "last_stand"],
}

# Echoes (Stage 4) — the game's defining mechanic. Data rows are real; the
# equip/mastery logic arrives in Stage 4.
ECHOES = {
    "ashen_wyrm":     {"name": "Ashen Wyrm",     "boon": "fire damage, flame dash"},
    "hollow_stalker": {"name": "Hollow Stalker", "boon": "stealth, shadow teleport"},
    "titan":          {"name": "Titan",          "boon": "knockback resist, heavy attacks"},
    "storm_herald":   {"name": "Storm Herald",   "boon": "lightning, combo rewards"},
    "ancient_guard":  {"name": "Ancient Guardian", "boon": "barrier after parry"},
}


# ─────────────────────────────────────────────────────────────────────────────
# PLAYER
# ─────────────────────────────────────────────────────────────────────────────

PLAYER_SCRIPT = r'''
SPEED = 220.0
SPRINT = 330.0

COMBO_DMG = (8, 9, 15)
COMBO_CD = (0.24, 0.24, 0.40)
COMBO_RESET = 0.50
ATK_REACH = 74.0
ATK_ARC = 0.40
ATK_COST = 12.0

DODGE_SPEED = 640.0
DODGE_TIME = 0.20
DODGE_CD = 0.45
DODGE_COST = 25.0
DODGE_IFRAME = 0.26
HURT_IFRAME = 0.55

STAM_MAX = 100.0
STAM_REGEN = 26.0
STAM_DELAY = 0.35
SPRINT_DRAIN = 20.0

atk_timer = 0.0
combo_idx = 0
combo_reset = 0.0
atk_locked = 0.0
dodge_timer = 0.0
dodge_cd = 0.0
iframe = 0.0
stam_delay = 0.0
fx = 1.0
fy = 0.0
kb = 0.0
kbx = 0.0
kby = 0.0
m_prev = False
j_prev = False


def on_start():
    global atk_timer, combo_idx, combo_reset, atk_locked, dodge_timer, dodge_cd
    global iframe, stam_delay, fx, fy, kb, kbx, kby, m_prev, j_prev
    atk_timer = 0.0
    combo_idx = 0
    combo_reset = 0.0
    atk_locked = 0.0
    dodge_timer = 0.0
    dodge_cd = 0.0
    iframe = 0.0
    stam_delay = 0.0
    fx = 1.0
    fy = 0.0
    kb = 0.0
    kbx = 0.0
    kby = 0.0
    m_prev = False
    j_prev = False
    if not game.has("hp"):
        game.set("hp", 100)
    if not game.has("max_hp"):
        game.set("max_hp", 100)
    if not game.has("stamina"):
        game.set("stamina", STAM_MAX)


def _aim_mouse():
    global fx, fy
    dx = input.mouse_world_x - (self.x + self.width * 0.5)
    dy = input.mouse_world_y - (self.y + self.height * 0.5)
    d = math.sqrt(dx * dx + dy * dy)
    if d > 0.001:
        fx = dx / d
        fy = dy / d


def on_update(dt):
    global atk_timer, combo_idx, combo_reset, atk_locked, dodge_timer, dodge_cd
    global iframe, stam_delay, fx, fy, kb, kbx, kby, m_prev, j_prev

    atk_timer = max(0.0, atk_timer - dt)
    dodge_cd = max(0.0, dodge_cd - dt)
    iframe = max(0.0, iframe - dt)
    kb = max(0.0, kb - dt)
    combo_reset = max(0.0, combo_reset - dt)
    atk_locked = max(0.0, atk_locked - dt)
    if combo_reset <= 0.0 and atk_timer <= 0.0:
        combo_idx = 0

    frozen = (game.get("state", "play") != "play"
              or game.get("title_up", False)
              or game.get("dialogue", 0) > 0)

    _aim_mouse()

    mvx = 0.0
    mvy = 0.0
    if not frozen and dodge_timer <= 0.0:
        if input.key("a") or input.key("left"):
            mvx -= 1.0
        if input.key("d") or input.key("right"):
            mvx += 1.0
        if input.key("w") or input.key("up"):
            mvy -= 1.0
        if input.key("s") or input.key("down"):
            mvy += 1.0
    ml = math.sqrt(mvx * mvx + mvy * mvy)
    if ml > 0.0:
        mvx /= ml
        mvy /= ml

    stam = game.get("stamina", STAM_MAX)

    # ── dodge roll (i-frames) ────────────────────────────────────────────────
    if (not frozen and dodge_timer <= 0.0 and dodge_cd <= 0.0
            and stam >= DODGE_COST and input.pressed("space")):
        dodge_timer = DODGE_TIME
        dodge_cd = DODGE_CD
        iframe = max(iframe, DODGE_IFRAME)
        stam -= DODGE_COST
        stam_delay = STAM_DELAY
        if ml > 0.0:
            fx = mvx
            fy = mvy
        emit("player_dodge", self.x + self.width * 0.5,
             self.y + self.height * 0.5)

    if dodge_timer > 0.0:
        dodge_timer = max(0.0, dodge_timer - dt)
        self.velocity_x = fx * DODGE_SPEED
        self.velocity_y = fy * DODGE_SPEED
    else:
        target = SPEED
        sprinting = (not frozen and ml > 0.0 and input.key("shift")
                     and stam > 1.0)
        if sprinting:
            target = SPRINT
            stam -= SPRINT_DRAIN * dt
            stam_delay = STAM_DELAY
        if ml > 0.0:
            a = min(1.0, 12.0 * dt)
            self.velocity_x += (mvx * target - self.velocity_x) * a
            self.velocity_y += (mvy * target - self.velocity_y) * a
        else:
            f = min(1.0, 14.0 * dt)
            self.velocity_x -= self.velocity_x * f
            self.velocity_y -= self.velocity_y * f

    if kb > 0.0:
        k = kb / 0.30
        self.velocity_x += kbx * 380.0 * k * dt * 3.0
        self.velocity_y += kby * 380.0 * k * dt * 3.0

    stam_delay = max(0.0, stam_delay - dt)
    if stam_delay <= 0.0:
        stam = min(STAM_MAX, stam + STAM_REGEN * dt)
    game.set("stamina", max(0.0, min(STAM_MAX, stam)))

    # ── melee attack (edge-triggered) ────────────────────────────────────────
    m_down = input.mouse_button(1)
    j_down = input.key("j")
    pressed = (m_down and not m_prev) or (j_down and not j_prev)
    m_prev = m_down
    j_prev = j_down

    if (not frozen and pressed and dodge_timer <= 0.0 and atk_locked <= 0.0
            and game.get("stamina", STAM_MAX) >= ATK_COST):
        i = combo_idx
        if i >= len(COMBO_DMG):
            i = 0
        atk_timer = COMBO_CD[i]
        atk_locked = COMBO_CD[i] * 0.72
        combo_reset = COMBO_RESET
        combo_idx = (i + 1) % len(COMBO_DMG)
        dmg = COMBO_DMG[i] + int(game.get("power", 0))
        game.set("stamina", max(0.0, game.get("stamina", STAM_MAX) - ATK_COST))
        stam_delay = STAM_DELAY
        emit("attack", self.x + self.width * 0.5, self.y + self.height * 0.5,
             fx, fy, ATK_REACH, ATK_ARC, dmg, i)
        emit("player_swing", self.x + self.width * 0.5,
             self.y + self.height * 0.5, fx, fy, i)

    # i-frame flicker (Parts have no alpha, so flicker visibility)
    if iframe > 0.0:
        self.visible = (time.frame // 3) % 2 == 0
    else:
        self.visible = True


def on_player_damaged(amount, sx, sy):
    global iframe, kb, kbx, kby
    if game.get("state", "play") != "play" or game.get("title_up", False):
        return
    if iframe > 0.0:
        emit("player_evade", self.x + self.width * 0.5,
             self.y + self.height * 0.5)
        return
    hp = game.get("hp", 100) - int(amount)
    if hp < 0:
        hp = 0
    game.set("hp", hp)
    iframe = HURT_IFRAME
    kb = 0.30
    dx = (self.x + self.width * 0.5) - sx
    dy = (self.y + self.height * 0.5) - sy
    d = math.sqrt(dx * dx + dy * dy)
    if d < 0.001:
        dx = -fx
        dy = -fy
        d = 1.0
    kbx = dx / d
    kby = dy / d
    world.camera.shake(intensity=6, duration=0.18)
    emit("player_hp_changed", hp)
    emit("player_battered", self.x + self.width * 0.5,
         self.y + self.height * 0.5)
'''


# ─────────────────────────────────────────────────────────────────────────────
# PROJECTILE (ranged enemies) — created from code, no scene template
# ─────────────────────────────────────────────────────────────────────────────

PROJECTILE_SCRIPT = r'''
DMG = 7
LIFE = 2.4
life = 0.0
hx = 0.0
hy = 0.0


def on_start():
    global life, hx, hy
    life = LIFE
    hx = self.x + self.width * 0.5
    hy = self.y + self.height * 0.5
    self.collidable = False


def on_update(dt):
    global life
    life = life - dt
    if life <= 0.0:
        destroy(self)
        return
    p = world.find("Player")
    if p is None:
        return
    dx = (p.x + p.width * 0.5) - (self.x + self.width * 0.5)
    dy = (p.y + p.height * 0.5) - (self.y + self.height * 0.5)
    if dx * dx + dy * dy < 20.0 * 20.0:
        emit("player_damaged", DMG, self.x + self.width * 0.5,
             self.y + self.height * 0.5)
        destroy(self)
'''


# ─────────────────────────────────────────────────────────────────────────────
# ENEMY — ONE script, data-driven by a "kind" prop. Melee + ranged branches.
#   modes: idle -> chase -> wind (telegraph) -> strike -> recover  (+ dead)
# ─────────────────────────────────────────────────────────────────────────────

ENEMY_SCRIPT = r'''
TYPES = __TYPES__
PROJ = __PROJ__
RESPAWN = 14.0

kind = "husk"
tier = 1
hp = 40
maxhp = 40
dmg = 8
speed = 90.0
xp = 18
gold = 4
ranged = False
aggro = 330.0
atk_range = 48.0
windup = 0.45
atk_cd = 1.1
proj_speed = 0.0
col = (150, 110, 90)
home_x = 0.0
home_y = 0.0
mode = "idle"
timer = 0.0
wind = 0.0
hurt_t = 0.0
dead = False
resp = 0.0
bar = ""
t = 0.0

anim = 0.0
trx = 0.0
tryy = 0.0
anim_dur = 1.0
_ax = 0
_ay = 0
_aox = 0
_aoy = 0
_aw = 0
_ah = 0
_alive = False


def _apply():
    global hp, maxhp, dmg, speed, xp, gold, ranged, aggro, atk_range
    global windup, atk_cd, proj_speed, col
    d = TYPES.get(kind, TYPES["husk"])
    s = 0.75 + 0.25 * tier
    maxhp = int(d["hp"] * s)
    hp = maxhp
    dmg = int(d["dmg"] * s)
    speed = d["speed"]
    xp = int(d["xp"] * tier)
    gold = int(d["gold"] * tier)
    ranged = d["ranged"]
    aggro = d["aggro"]
    atk_range = d["atk_range"]
    windup = d["windup"]
    atk_cd = d["atk_cd"]
    proj_speed = d["proj_speed"]
    col = d["color"]
    self.width = d["w"]
    self.height = d["h"]


def on_start():
    global kind, tier, home_x, home_y, mode, timer, wind, hurt_t, dead, resp
    global bar, t
    kind = self.props.get("kind", "husk")
    tier = int(self.props.get("tier", 1))
    home_x = self.x
    home_y = self.y
    bar = self.props.get("bar", "")
    _apply()
    mode = "idle"
    timer = 0.0
    wind = 0.0
    hurt_t = 0.0
    dead = False
    resp = 0.0
    t = random.random() * 5.0
    self.color = col


def _respawn():
    global hp, mode, timer, hurt_t, dead, resp
    _apply()
    self.x = home_x
    self.y = home_y
    self.velocity_x = 0.0
    self.velocity_y = 0.0
    self.visible = True
    self.collidable = True
    self.physics_enabled = True
    mode = "idle"
    timer = 0.0
    hurt_t = 0.0
    dead = False
    b = world.find(bar)
    if b is not None:
        b.visible = True


def _fire(ux, uy):
    world.create_part(self.x + self.width * 0.5 - 6.0,
                      self.y + self.height * 0.5 - 6.0, 12, 12,
                      name="EchoShot", color=(150, 200, 245), shape="circle",
                      collidable=False, physics_enabled=True,
                      velocity_x=ux * proj_speed, velocity_y=uy * proj_speed,
                      script=PROJ)


def on_update(dt):
    global mode, timer, wind, hurt_t, dead, resp, t
    b = world.find(bar)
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
    hurt_t = max(0.0, hurt_t - dt)
    timer = timer - dt
    if b is not None:
        b.value = float(max(0, hp))
        b.max_value = float(maxhp)

    p = world.find("Player")
    if p is None:
        return
    cx = self.x + self.width * 0.5
    cy = self.y + self.height * 0.5
    px = p.x + p.width * 0.5
    py = p.y + p.height * 0.5
    dx = px - cx
    dy = py - cy
    d = math.sqrt(dx * dx + dy * dy)
    if d < 0.001:
        d = 0.001
    ux = dx / d
    uy = dy / d

    if ranged:
        if mode == "idle":
            self.velocity_x = 0.0
            self.velocity_y = 0.0
            if d < aggro:
                mode = "chase"
        elif mode == "chase":
            if d > aggro * 1.4:
                mode = "idle"
            elif d > atk_range:
                self.velocity_x = ux * speed
                self.velocity_y = uy * speed
            else:
                self.velocity_x = 0.0
                self.velocity_y = 0.0
                if timer <= 0.0:
                    mode = "wind"
                    wind = windup
        elif mode == "wind":
            self.velocity_x = 0.0
            self.velocity_y = 0.0
            wind = wind - dt
            if wind <= 0.0:
                _fire(ux, uy)
                mode = "recover"
                timer = atk_cd
        elif mode == "recover":
            self.velocity_x = 0.0
            self.velocity_y = 0.0
            if timer <= 0.0:
                mode = "chase"
    else:
        if mode == "idle":
            if d < aggro:
                mode = "chase"
            else:
                self.velocity_x = 0.0
                self.velocity_y = 0.0
        elif mode == "chase":
            if d > aggro * 1.5:
                mode = "idle"
            elif d > atk_range:
                self.velocity_x = ux * speed
                self.velocity_y = uy * speed
            else:
                self.velocity_x = 0.0
                self.velocity_y = 0.0
                if timer <= 0.0:
                    mode = "wind"
                    wind = windup
        elif mode == "wind":
            self.velocity_x = 0.0
            self.velocity_y = 0.0
            wind = wind - dt
            if wind <= 0.0:
                mode = "strike"
                timer = 0.22
                self.velocity_x = ux * speed * 2.6
                self.velocity_y = uy * speed * 2.6
        elif mode == "strike":
            if d < atk_range + 18.0:
                emit("player_damaged", dmg, cx, cy)
                mode = "recover"
                timer = atk_cd
            elif timer <= 0.0:
                mode = "recover"
                timer = atk_cd * 0.6
        elif mode == "recover":
            self.velocity_x = 0.0
            self.velocity_y = 0.0
            if timer <= 0.0:
                mode = "chase"

    if mode == "wind":
        self.color = (255, 220, 120)
    elif hurt_t > 0.0:
        self.color = (255, 150, 150)
    else:
        self.color = col


def _die():
    global dead, resp, hp, mode
    hp = 0
    dead = True
    resp = RESPAWN
    self.visible = False
    self.collidable = False
    self.physics_enabled = False
    self.velocity_x = 0.0
    self.velocity_y = 0.0
    b = world.find(bar)
    if b is not None:
        b.visible = False
    emit("enemy_died", self.x + self.width * 0.5,
         self.y + self.height * 0.5, xp, gold, kind)


def on_attack(cx, cy, fx, fy, reach, arc, dmg_in, combo):
    global hp, hurt_t, dead, mode, timer
    if dead or hp <= 0:
        return
    if game.get("state", "play") != "play":
        return
    scx = self.x + self.width * 0.5
    scy = self.y + self.height * 0.5
    dx = scx - cx
    dy = scy - cy
    d = math.sqrt(dx * dx + dy * dy)
    if d > reach + self.width * 0.5 + 6.0:
        return
    if d > 1.0 and (dx / d) * fx + (dy / d) * fy < arc:
        return
    crit = random.random() < 0.12
    amt = int(dmg_in) + (3 if crit else 0)
    hp = hp - amt
    hurt_t = 0.16
    kx = dx / d if d > 1.0 else 0.0
    ky = dy / d if d > 1.0 else 1.0
    kb = 150.0 if combo < 2 else 270.0
    self.velocity_x += kx * kb
    self.velocity_y += ky * kb
    emit("enemy_damaged", scx, scy, amt, crit)
    if hp <= 0:
        _die()
    elif mode in ("wind", "strike"):
        mode = "recover"
        timer = 0.30
'''


# ─────────────────────────────────────────────────────────────────────────────
# INTERACTABLES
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
    self.color = (176, 128, 58)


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
         self.props.get("amount", 25))
'''


SHRINE_SCRIPT = r'''
used = False
glow = 0.0
base = (0, 0, 0)


def on_start():
    global used, base
    used = False
    base = self.color


def on_update(dt):
    global glow
    glow = glow + dt
    if used:
        self.color = (150, 235, 210)
        return
    f = 0.5 + 0.5 * math.sin(glow * 2.0)
    self.color = (int(base[0] + 40 * f), int(base[1] + 20 * f),
                  int(base[2] + 60 * f))


def on_interact_request(px, py):
    global used
    if used:
        return
    dx = self.x - px
    dy = self.y - py
    if dx * dx + dy * dy > 120.0 * 120.0:
        return
    used = True
    emit("shrine_used", "The Echo stirs — a fragment of the old world answers you.")
'''


# ─────────────────────────────────────────────────────────────────────────────
# MANAGER (world script) — state, HUD, XP/leveling, damage numbers, win/lose
# ─────────────────────────────────────────────────────────────────────────────

MANAGER_SCRIPT = r'''
XP_BASE = 50
MAX_LEVEL = 20
DMG_SLOTS = {dmg_slots}

INTERACT_KEYS = {interact_keys}


def on_start():
    game.set("state", "play")
    game.set("title_up", True)
    game.set("hp", 100)
    game.set("max_hp", 100)
    game.set("stamina", 100.0)
    game.set("level", 1)
    game.set("xp", 0)
    game.set("xp_next", XP_BASE)
    game.set("power", 0)
    game.set("gold", 0)
    game.set("kills", 0)
    game.set("toast", "")
    game.set("toast_life", 0.0)
    for i in range(DMG_SLOTS):
        game.set("dmg%d_life" % i, 0.0)
    _hide_overlays()
    _sync_hud()
    _show_title()


def _label(name, text, color=(255, 255, 255), size=18, align="left",
           visible=None):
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


def _dismiss_title():
    game.set("title_up", False)
    _hide_overlays()


def _toast(msg, color=(255, 235, 170), life=2.2):
    game.set("toast", msg)
    game.set("toast_col", color)
    game.set("toast_life", life)
    _label("Toast", msg, color, 22, "center", visible=True)


def _popup(wx, wy, amount, color):
    slot = game.get("dmg_next", 0)
    game.set("dmg_next", (slot + 1) % DMG_SLOTS)
    cam = world.camera
    z = cam.zoom
    if z <= 0.0:
        z = 1.0
    game.set("dmg%d_life" % slot, 0.8)
    game.set("dmg%d_x" % slot, (wx - cam.x) * z - 20.0)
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
    b = world.find("StamBar")
    if b is not None:
        b.value = float(game.get("stamina", 100.0))
        b.max_value = 100.0
    b = world.find("XPBar")
    if b is not None:
        b.value = float(game.get("xp", 0))
        b.max_value = float(max(1, game.get("xp_next", XP_BASE)))
    _label("LevelLabel", "LV %d    %d / %d XP    %d kills"
           % (game.get("level", 1), game.get("xp", 0),
              game.get("xp_next", XP_BASE), game.get("kills", 0)),
           (240, 232, 200), 17)
    _label("GoldLabel", "%d gold" % game.get("gold", 0), (255, 214, 130), 16)


def _level_check():
    lv = game.get("level", 1)
    if lv >= MAX_LEVEL:
        return
    xp = game.get("xp", 0)
    need = game.get("xp_next", XP_BASE)
    if xp < need:
        return
    game.set("xp", xp - need)
    lv = lv + 1
    game.set("level", lv)
    game.set("xp_next", int(need * 1.35) + 15)
    game.set("power", game.get("power", 0) + 2)
    mx = game.get("max_hp", 100) + 14
    game.set("max_hp", mx)
    game.set("hp", mx)
    save.set("echoes_best_level", max(save.get("echoes_best_level", 1), lv))
    _toast("LEVEL %d!   +2 power, +14 max HP" % lv, (255, 240, 130), 2.6)
    _sync_hud()


def on_update(dt):
    tl = game.get("toast_life", 0.0)
    if tl > 0.0:
        tl = tl - dt
        game.set("toast_life", tl)
        _show("Toast", tl > 0.0)

    if game.get("title_up", False):
        if (input.key("left") or input.key("right") or input.key("up")
                or input.key("down") or input.pressed("space")
                or input.mouse_button(1)):
            _dismiss_title()
        return

    if game.get("state", "play") != "play":
        return
    _sync_hud()


def on_global_click(button, x, y):
    if button != 1:
        return
    if game.get("title_up", False):
        _dismiss_title()


def on_keydown(key):
    if game.get("title_up", False):
        _dismiss_title()
        return
    if game.get("state", "play") != "play":
        if key == "r":
            world.restart()
        return
    if key in INTERACT_KEYS:
        p = world.find("Player")
        if p is not None:
            emit("interact_request", p.x + p.width * 0.5,
                 p.y + p.height * 0.5)
        else:
            emit("interact_request", 0.0, 0.0)


def on_enemy_damaged(x, y, amount, crit):
    _popup(x, y, amount, (255, 170, 90) if crit else (255, 235, 175))


def on_enemy_died(x, y, xp, gold, kind):
    game.set("xp", game.get("xp", 0) + int(xp))
    game.set("gold", game.get("gold", 0) + int(gold))
    game.set("kills", game.get("kills", 0) + 1)
    _toast("+%d XP   +%dg" % (int(xp), int(gold)), (255, 230, 150), 1.1)
    _level_check()
    _sync_hud()


def on_player_hp_changed(hp):
    _sync_hud()
    if hp <= 0 and game.get("state", "play") == "play":
        _defeat()


def on_chest_opened(kind, amount):
    amount = int(amount)
    if kind == "gold":
        game.set("gold", game.get("gold", 0) + amount)
        _toast("+%d gold" % amount, (255, 230, 150), 1.6)
    else:
        mx = game.get("max_hp", 100)
        game.set("hp", mx)
        game.set("max_hp", mx + 10)
        game.set("hp", mx + 10)
        _toast("Ancient tonic:  +10 max HP, healed", (170, 255, 200), 2.0)
    _sync_hud()


def on_shrine_used(msg):
    mx = game.get("max_hp", 100) + 5
    game.set("max_hp", mx)
    game.set("hp", mx)
    _toast(msg, (180, 235, 255), 4.0)
    _sync_hud()


def _defeat():
    game.set("state", "dead")
    p = world.find("Player")
    if p is not None:
        p.visible = False
    _label("DeadTitle", "THE ECHO FADES", (255, 130, 130), 38, "center",
           visible=True)
    _label("DeadStats", "You fell at level %d after %d kills."
           % (game.get("level", 1), game.get("kills", 0)),
           (215, 205, 205), 20, "center", visible=True)
    _label("DeadHint", "R to rise again", (215, 185, 185), 17, "center",
           visible=True)
    _show("DeadPanel", True)


def _hide_overlays():
    for n in ("TitlePanel", "TitleTitle", "TitleSub", "TitleHint",
              "TitleRecord", "DeadPanel", "DeadTitle", "DeadStats", "DeadHint"):
        _show(n, False)


def _show_title():
    _hide_overlays()
    for n in ("TitlePanel", "TitleTitle", "TitleSub", "TitleHint"):
        _show(n, True)
    best = save.get("echoes_best_level", 1)
    if best > 1:
        _label("TitleRecord", "Best level reached: %d" % best,
               (185, 195, 220), 18, "center", visible=True)
    else:
        _label("TitleRecord",
               "The world shattered. Something in you remembers it whole.",
               (185, 195, 220), 17, "center", visible=True)
'''

MANAGER_SCRIPT = MANAGER_SCRIPT.replace("{dmg_slots}", str(DMG_SLOTS))
MANAGER_SCRIPT = MANAGER_SCRIPT.replace("{interact_keys}", repr(("e", "return")))
ENEMY_SCRIPT = ENEMY_SCRIPT.replace("__TYPES__", repr(ENEMY_TYPES))
ENEMY_SCRIPT = ENEMY_SCRIPT.replace("__PROJ__", repr(PROJECTILE_SCRIPT))

DMG_NUM_SCRIPT = r'''
SLOT = {slot}
DUR = 0.8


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
    self.y = game.get("dmg{slot}_y", 0.0) - 44.0 * t - 8.0 * t * t
    self.text = game.get("dmg{slot}_txt", "")
    self.text_color = game.get("dmg{slot}_col", (255, 255, 255))
    self.visible = True
'''
DMG_NUM_SCRIPTS = [DMG_NUM_SCRIPT.replace("{slot}", str(i))
                   for i in range(DMG_SLOTS)]


# ─────────────────────────────────────────────────────────────────────────────
# LAYOUT
# ─────────────────────────────────────────────────────────────────────────────

ROCKS = [
    (620, 1210), (1820, 1210), (500, 700), (1920, 700), (760, 1460),
    (1660, 1460), (1200, 1560), (300, 300), (2100, 300), (300, 1500),
    (2100, 1500),
]

PILLARS = [
    (1000, 460), (1400, 460), (900, 640), (1500, 640), (1080, 800),
    (1320, 800),
]

TREES = [
    (180, 900), (260, 1150), (180, 1400), (2220, 900), (2140, 1150),
    (2220, 1400), (900, 120), (1500, 120),
]

ENEMIES = [
    ("HuskA", 700, 900, "husk", 1),
    ("HuskB", 980, 520, "husk", 1),
    ("HuskC", 1440, 520, "husk", 2),
    ("HuskD", 1720, 900, "husk", 2),
    ("HuskE", 1040, 1280, "husk", 2),
    ("HuskF", 1400, 1300, "husk", 3),
    ("WispA", 430, 620, "wisp", 1),
    ("WispB", 1970, 560, "wisp", 2),
    ("WispC", 1200, 260, "wisp", 2),
]

CHESTS = [
    ("Chest1", 400, 1520, "gold", 45),
    ("Chest2", 2010, 1500, "heal", 1),
]

SHRINES = [("EchoShrine", 1200, 400)]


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
        setattr(tag, "tag" if i == 0 else "tag%d" % (i + 1), t)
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
              border=(78, 74, 104), visible=True):
    pn = UIPanel(name=name, x=x, y=y, width=w, height=h)
    pn.bg_color = bg
    pn.alpha = alpha
    pn.border_color = border
    pn.border_width = 2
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
    cam.deadzone_w = 80
    cam.deadzone_h = 80
    cam.bounds_enabled = True
    cam.bounds_x = 0.0
    cam.bounds_y = 0.0
    cam.bounds_w = float(MAP_W)
    cam.bounds_h = float(MAP_H)
    cam.zoom = CAM_ZOOM

    # ── Terrain ─────────────────────────────────────────────────────────────
    add_part(world, "GroundBase", 0, 0, MAP_W, MAP_H, (58, 86, 60),
             collidable=False, z=-100)
    add_part(world, "Grove", 120, 120, 900, 700, (48, 78, 52),
             collidable=False, z=-99)
    add_part(world, "RuinCourt", 860, 380, 680, 500, (74, 78, 74),
             collidable=False, z=-98)

    for i, (x, y, w, h) in enumerate([
            (0, 0, MAP_W, 40), (0, MAP_H - 40, MAP_W, 40),
            (0, 0, 40, MAP_H), (MAP_W - 40, 0, 40, MAP_H)], start=1):
        add_part(world, "Wall%d" % i, x, y, w, h, (46, 42, 54), z=1)

    for i, (x, y) in enumerate(ROCKS, start=1):
        add_part(world, f"Rock{i}", x, y, 46, 40, (120, 118, 112),
                 shape="hexagon", z=4)

    for i, (x, y) in enumerate(PILLARS, start=1):
        add_part(world, "Pillar%d" % i, x, y, 44, 74, (122, 118, 110), z=3)

    for i, (x, y) in enumerate(TREES, start=1):
        add_part(world, "Tree%d" % i, x, y, 60, 74, (40, 96, 54),
                 shape="circle", collidable=False, z=7)
        add_part(world, "Trunk%d" % i, x + 24, y + 50, 12, 24, (78, 56, 38),
                 z=6)

    # ── Landmark ────────────────────────────────────────────────────────────
    add_part(world, "RuinArch", 1120, 360, 160, 40, (120, 118, 110), z=4)
    arch_lbl = add_label(world, "ArchLabel", 1120, 330, 160, 26,
                         "Ruined Archway", size=14, color=(210, 216, 235),
                         align="center")
    world.attach_ui(arch_lbl.name, "RuinArch", anchor="above", offset_y=-6)

    # ── Shrines ─────────────────────────────────────────────────────────────
    for name, x, y in SHRINES:
        glow = add_part(world, name + "Glow", x - 26, y - 26, 92, 92,
                        (70, 60, 120), shape="circle", collidable=False, z=3)
        glow.color = (60, 52, 96)
        add_part(world, name, x, y, 40, 56, (120, 90, 200), z=6,
                 collidable=False, script=SHRINE_SCRIPT)
        gl = add_label(world, name + "Lbl", x - 50, y - 40, 140, 26,
                       "Echo Shrine", size=15, color=(190, 220, 255),
                       align="center")
        world.attach_ui(gl.name, name, anchor="above", offset_y=-6)

    # ── Chests ──────────────────────────────────────────────────────────────
    for name, x, y, kind, amount in CHESTS:
        add_part(world, name, x, y, 42, 34, (176, 128, 58), z=4,
                 script=CHEST_SCRIPT, props={"loot": kind, "amount": amount})
        mk = add_label(world, "Mark_" + name, x - 20, y - 44, 80, 22, "?",
                       size=20, color=(255, 226, 120), align="center")
        world.attach_ui(mk.name, name, anchor="above", offset_y=-4)

    # ── Player ──────────────────────────────────────────────────────────────
    add_part(world, "Player", 1200, 1000, 30, 38, (245, 222, 140),
             physics=True, z=5, script=PLAYER_SCRIPT, tags=("player",))

    # ── Enemies (+ a floating health bar each) ──────────────────────────────
    for name, x, y, kind, tier in ENEMIES:
        col = ENEMY_TYPES[kind]["color"]
        shp = "circle" if kind == "wisp" else "rectangle"
        add_part(world, name, x, y, ENEMY_TYPES[kind]["w"], ENEMY_TYPES[kind]["h"],
                 col, shape=shp, physics=True, z=5, script=ENEMY_SCRIPT,
                 tags=("enemy",),
                 props={"kind": kind, "tier": int(tier), "bar": "EBar_" + name})
        add_bar(world, "EBar_" + name, 0, 0, 36, 6, color=(210, 60, 60),
                low=(210, 60, 60), mid=(220, 180, 40), show_text=False,
                visible=True)
        world.attach_ui("EBar_" + name, name, anchor="above", offset_y=-10)

    # ── World script ────────────────────────────────────────────────────────
    mgr = world.add_world_script(name="GameManager")
    mgr.script = MANAGER_SCRIPT

    _build_hud(world)
    return world


def _build_hud(world):
    add_panel(world, "HudPanel", 10, 8, 330, 122, bg=(18, 20, 26), alpha=196)
    add_bar(world, "HPBar", 22, 18, 306, 20, color=(196, 62, 62),
            low=(226, 54, 54), mid=(216, 168, 44))
    add_bar(world, "StamBar", 22, 42, 306, 12, color=(90, 200, 150),
            low=(90, 200, 150), mid=(90, 200, 150), show_text=False)
    add_bar(world, "XPBar", 22, 58, 306, 8, color=(230, 200, 90),
            low=(230, 200, 90), mid=(230, 200, 90), show_text=False)
    add_label(world, "LevelLabel", 22, 70, 320, 22, "LV 1", size=17,
              color=(240, 232, 200))
    add_label(world, "GoldLabel", 22, 96, 320, 22, "0 gold", size=16,
              color=(255, 214, 130))

    add_label(world, "TitleWord", 350, 12, 320, 30,
              "Verdant Hollow", size=22, color=(210, 226, 200), align="center")

    add_label(world, "HintLabel", 10, 604, 1000, 20,
              "WASD move   Shift sprint   Space dodge   LMB / J attack   "
              "E interact", size=15, color=(200, 206, 220))

    add_label(world, "Toast", 160, 540, 700, 30, "", size=22,
              color=(255, 235, 170), align="center", visible=False)

    # Title overlay
    add_panel(world, "TitlePanel", 160, 120, 700, 360, bg=(14, 16, 26),
              alpha=242)
    add_label(world, "TitleTitle", 160, 150, 700, 60,
              "ECHOES OF THE FORGOTTEN WORLD", size=34,
              color=(150, 210, 255), align="center")
    add_label(world, "TitleSub", 160, 232, 700, 150,
              "The world shattered when the old civilisation reached for the\n"
              "source of all magic. You wake with an Echo in your blood —\n"
              "a power that remembers what was lost.\n\n"
              "Verdant Hollow is the first place it answers you.",
              size=18, color=(222, 226, 240), align="center")
    add_label(world, "TitleRecord", 160, 400, 700, 26, "", size=17,
              color=(185, 195, 220), align="center")
    add_label(world, "TitleHint", 160, 436, 700, 26,
              "click, or press a key, to begin", size=16,
              color=(180, 188, 205), align="center")

    # Defeat overlay
    add_panel(world, "DeadPanel", 200, 180, 620, 250, bg=(24, 14, 18),
              alpha=242, visible=False)
    add_label(world, "DeadTitle", 200, 200, 620, 60, "", size=38,
              color=(255, 130, 130), align="center", visible=False)
    add_label(world, "DeadStats", 200, 270, 620, 60, "", size=20,
              color=(215, 205, 205), align="center", visible=False)
    add_label(world, "DeadHint", 200, 350, 620, 26, "", size=17,
              color=(215, 185, 185), align="center", visible=False)

    # Damage numbers
    for i in range(DMG_SLOTS):
        lb = add_label(world, "Dmg%d" % i, 0, 0, 120, 26, "", size=19,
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
    tt = TimeTracker()

    logs = []
    scripts = ScriptRunner(lambda *a, **k: logs.append(a))
    _bt._engine_physics = physics
    _bt._engine_tweens = tweens
    _bt._engine_timers = timers
    _bt._engine_save = None
    _bt._engine_game = GameState()
    _bt._engine_world = world
    _bt._engine_scripts = scripts
    _bt._engine_time = tt

    scripts.start(world)

    def _step(n):
        for _ in range(n):
            s = tt.tick(1 / 60)
            scripts.update(1 / 60)
            tweens.update(s)
            timers.update(s)
            physics.update(world, s, scripts)

    _step(frames)
    _bt._engine_game.set("title_up", False)
    for nm in ("TitlePanel", "TitleTitle", "TitleSub", "TitleRecord",
               "TitleHint"):
        o = next((x for x in world.objects if x.name == nm), None)
        if o is not None:
            o.visible = False
    _step(20)

    cam = next((o for o in world.objects if o.object_type == "Camera"), None)
    renderer = Renderer()
    if cam is not None:
        renderer.cam_x, renderer.cam_y, renderer.zoom = cam.update(
            1 / 60, world, GAME_WIDTH, GAME_HEIGHT)

    try:
        surface = pygame.Surface((GAME_WIDTH, GAME_HEIGHT))
        surface.fill((58, 86, 60))
        renderer.draw_objects(
            surface, pygame.Rect(0, 0, GAME_WIDTH, GAME_HEIGHT), world, None,
            dt=1 / 60)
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
    print("Saved project ->", OUT_PATH)
    print("  %d objects, %d world script(s)"
          % (len(world.objects), len(world.world_scripts)))
    try:
        render_thumbnail(world, os.path.join("projects", PROJECT_NAME + ".png"))
        print("  thumbnail -> projects/%s.png" % PROJECT_NAME)
    except Exception as e:
        print("  thumbnail skipped:", e)
    print("Play it:  python launcher.py  (click the %r card)" % PROJECT_NAME)


if __name__ == "__main__":
    main()
