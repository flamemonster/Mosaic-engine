"""
build_fractured.py — Builds "Fractured - The Last Hour", an open-world 2D
action RPG where time itself is the weapon, as a ready-to-play engine project.

Run:   python build_fractured.py
Play:  python launcher.py   (click the "Fractured - The Last Hour" card)

This file builds STAGES 1-2 of the game:

  STAGE 1 (Core Prototype)
    * free-roam movement + camera + collisions
    * one small test region ("Verdant Expanse: Outskirts")
    * the "Thornling" enemy, instanced three times
    * responsive melee combat: 3-hit combo, crits, knockback, damage numbers
    * player health + stamina, dodge-roll with i-frames, sprint
    * XP / leveling with a level-up reward loop (+attribute points)
    * title + defeat overlays, persistent best-level via save

  STAGE 2 (Temporal Powers / the signature mechanic)
    * the Chronology resource (energy bar, regenerates, scales with Chronology)
    * SEVEN time-manipulation powers, each on a number key (1-7):
        1 Rewind          - snap back ~1.5s along your recorded timeline
        2 Time Freeze     - freeze every ordinary enemy in place (bosses resist)
        3 Phase Dash      - a long, invulnerable dash that phases hazards
        4 Age Decay       - accelerate time in a cone: enemies rot for damage
        5 Time Echo       - a ghost replays your recent path and strikes
        6 Temporal Rift   - open a short-lived portal and step through it
        7 Timeline Shift  - swap the area between its present and past forms
    * an ability bar HUD with live cooldowns + a Chronology gauge
    * per-enemy time-scales driven by the powers above

Everything is DATA-DRIVEN: WEAPONS / ENEMY_TYPES / ATTRIBUTES /
TEMPORAL_ABILITIES / ABILITIES / REGIONS tables at the top. Future stages add
rows, not new systems.

Engine rules respected (see SCRIPTING_GUIDE.md / engine_api.py):
  * scripts may only assign the SELF_WRITABLE attributes on `self`
  * custom state lives in module-level globals (declared `global`) or game.*
  * event handlers receive EXACTLY the args the emitter passes
"""

import os

from world import World
from objects import Part
from ui_objects import UILabel, UIPanel, UIBar
from components import ColliderComponent, TagComponent

PROJECT_NAME = "Fractured - The Last Hour"
OUT_PATH = os.path.join("projects", PROJECT_NAME + ".json")

MAP_W, MAP_H = 2200, 1600        # Stage 1 region: "Verdant Expanse"
CAM_ZOOM = 1.0
DMG_SLOTS = 10
PROJ_SLOTS = 12                  # pooled projectiles for the ranged weapons


# ─────────────────────────────────────────────────────────────────────────────
# DATA TABLES  (the whole game is described here — §16 data-driven design)
# ─────────────────────────────────────────────────────────────────────────────

# Weapon roster (§5): melee blades use swing arcs; bow/staff fire projectiles.
# Each weapon has a 3-step light combo AND a signature "weapon art"
# (right mouse / K). Switch between them with Q / E.
WEAPON_ORDER = ("sword", "heavy", "dagger", "spear", "bow", "staff")
WEAPONS = {
    "sword":  {"label": "Tempered Sword", "kind": "melee",
               "reach": 76.0, "arc": 0.40, "combo": (8, 9, 15),
               "cd": (0.24, 0.24, 0.40), "cost": 12.0,
               "art": "spin", "art_cost": 24.0, "art_cd": 2.4},
    "heavy":  {"label": "Graveblade", "kind": "melee",
               "reach": 94.0, "arc": 0.55, "combo": (18, 22, 34),
               "cd": (0.46, 0.46, 0.64), "cost": 18.0,
               "art": "slam", "art_cost": 32.0, "art_cd": 4.0},
    "dagger": {"label": "Whisper", "kind": "melee",
               "reach": 58.0, "arc": 0.34, "combo": (5, 5, 11),
               "cd": (0.14, 0.14, 0.24), "cost": 7.0,
               "art": "lunge", "art_cost": 18.0, "art_cd": 2.0},
    "spear":  {"label": "Hourpiercer", "kind": "melee",
               "reach": 112.0, "arc": 0.20, "combo": (11, 13, 22),
               "cd": (0.30, 0.30, 0.46), "cost": 14.0,
               "art": "charge", "art_cost": 26.0, "art_cd": 3.0},
    "bow":    {"label": "Longbow", "kind": "ranged",
               "reach": 520.0, "arc": 0.10, "combo": (13, 13, 18),
               "cd": (0.34, 0.34, 0.50), "cost": 10.0, "proj_speed": 760.0,
               "art": "multishot", "art_cost": 24.0, "art_cd": 3.0},
    "staff":  {"label": "Chronostaff", "kind": "ranged", "magic": True,
               "reach": 420.0, "arc": 0.30, "combo": (16, 16, 24),
               "cd": (0.42, 0.42, 0.62), "cost": 12.0, "proj_speed": 560.0,
               "art": "burst", "art_cost": 34.0, "art_cd": 4.0},
}

# Enemy kinds. Stage 1 ships ONE enemy ("thornling") — a forest beast.
# Kind rows for soldiers / guardians / chrono-hunters arrive with their regions.
set_flags = {"boss": False}      # keeps the schema explicit for Stage 4 bosses
ENEMY_TYPES = {
    "thornling": {"hp": 46, "dmg": 9, "speed": 96.0, "xp": 20, "gold": 0,
                  "aggro": 340.0, "atk_range": 50.0, "windup": 0.45,
                  "atk_cd": 1.10, "color": (122, 150, 92), "w": 30.0, "h": 32.0,
                  "boss": False},
}

# Character attributes (§6). Stage 1 awards points; allocation UI is Stage 3.
ATTRIBUTES = {
    "power":      "physical attack damage",
    "vitality":   "max health and survivability",
    "agility":    "movement, attack speed, evasion",
    "arcana":     "magical damage and special ability power",
    "chronology": "time manipulation + temporal energy capacity",
}

# The signature mechanic (§4) — 7 abilities, unlocked across the campaign.
# STAGE 2 makes all seven castable; later stages deepen them (echo combat,
# rift persistence, structural ageing).
TEMPORAL_ABILITIES = {
    "rewind":         "Rewind your recent position/velocity to escape or recover.",
    "time_freeze":    "Freeze ordinary enemies, hazards or mechanisms. Bosses resist.",
    "temporal_dash":  "A rapid dash that phases through selected hazards.",
    "age_decay":      "Accelerate time: collapse fragile structures, rust machines.",
    "time_echo":      "Spawn a duplicate that repeats your last actions.",
    "temporal_rift":  "Open a short-lived portal between two nearby points.",
    "timeline_shift": "Swap a location between its past and present versions.",
}

# Ability loadout: key -> power, energy cost, cooldown. Injected into the
# player (to cast) and the manager (for the HUD). Order == number keys.
ABILITIES = (
    {"name": "rewind",         "key": "1", "cost": 35.0, "cd": 8.0,  "label": "Rewind"},
    {"name": "time_freeze",    "key": "2", "cost": 45.0, "cd": 12.0, "label": "Freeze"},
    {"name": "temporal_dash",  "key": "3", "cost": 20.0, "cd": 4.0,  "label": "Phase Dash"},
    {"name": "age_decay",      "key": "4", "cost": 30.0, "cd": 7.0,  "label": "Age Decay"},
    {"name": "time_echo",      "key": "5", "cost": 40.0, "cd": 10.0, "label": "Echo"},
    {"name": "temporal_rift",  "key": "6", "cost": 25.0, "cd": 6.0,  "label": "Rift"},
    {"name": "timeline_shift", "key": "7", "cost": 50.0, "cd": 15.0, "label": "Shift"},
)

# Chronology: the temporal energy resource (regenerates; capacity grows with
# the Chronology attribute in later stages).
CHRONO_BASE = 100.0
CHRONO_REGEN = 9.0

# Attribute names shown in the character screen (Stage 1: stored, not spendable)
ATTRIBUTE_ORDER = ("power", "vitality", "agility", "arcana", "chronology")

# World regions (§3). Only the first is built in Stage 1.
REGIONS = (
    "Verdant Expanse", "Ashen Capital", "Frozen Meridian",
    "Drowned Kingdom", "Clockwork Wastes", "The Final Hour",
)


# ─────────────────────────────────────────────────────────────────────────────
# PLAYER — movement, combat, and the seven temporal powers
# ─────────────────────────────────────────────────────────────────────────────

PLAYER_SCRIPT = r'''
SPEED = 205.0
SPRINT = 320.0

WEAPONS = __WEAPONS__
WEAPON_ORDER = __WEAPON_ORDER__
PROJ_SLOTS = __PROJ_SLOTS__

COMBO_RESET = 0.55
ART_NAMES = {"spin": "Whirl", "slam": "Slam", "lunge": "Lunge",
             "charge": "Charge", "multishot": "Volley", "burst": "Burst"}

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

# ── temporal powers ──────────────────────────────────────────────────────────
ABIL = __ABILITIES__
DASH_SPEED = 820.0
DASH_TIME = 0.30
DASH_IFRAME = 0.42
RIFT_DIST = 340.0
ECHO_DUR = 6.0
ECHO_DELAY = 54          # frames the ghost trails behind (~0.9s at 60fps)
ECHO_ATK = 0.55
AGE_RANGE = 240.0
AGE_ARC = -0.15
AGE_DPS = 15.0
AGE_DUR = 4.0
HIST_CAP = 300           # ~5s of recorded timeline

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
r_prev = False
k_prev = False
hist = []
dash_t = 0.0
echo_t = 0.0
echo_cd = 0.0
rift_t = 0.0
art_cd = 0.0
shot_uid = 0


def _weapon():
    return WEAPONS.get(game.get("weapon", "sword"), WEAPONS["sword"])


def _cycle(direction):
    global combo_idx
    try:
        idx = WEAPON_ORDER.index(game.get("weapon", "sword"))
    except ValueError:
        idx = 0
    idx = (idx + direction) % len(WEAPON_ORDER)
    game.set("weapon", WEAPON_ORDER[idx])
    combo_idx = 0
    emit("show_toast", _weapon()["label"], (230, 220, 170), 1.0)


def _free_slot():
    i = 0
    while i < PROJ_SLOTS:
        if game.get("proj%d_life" % i, 0.0) <= 0.0:
            return i
        i += 1
    return -1


def _fire(w, dmg, spread):
    global shot_uid
    slot = _free_slot()
    if slot < 0:
        return
    shot_uid = shot_uid + 1
    ang = math.atan2(fy, fx) + spread
    ux = math.cos(ang)
    uy = math.sin(ang)
    cx = self.x + self.width * 0.5
    cy = self.y + self.height * 0.5
    spd = w.get("proj_speed", 700.0)
    game.set("proj%d_life" % slot, 1.1)
    game.set("proj%d_x" % slot, cx)
    game.set("proj%d_y" % slot, cy)
    game.set("proj%d_vx" % slot, ux * spd)
    game.set("proj%d_vy" % slot, uy * spd)
    game.set("proj%d_dmg" % slot, int(dmg))
    game.set("proj%d_pid" % slot, shot_uid)


def _do_art(w):
    global dash_t, iframe, combo_idx
    art = w.get("art", "")
    cx = self.x + self.width * 0.5
    cy = self.y + self.height * 0.5
    pw = int(game.get("power", 0))
    fin = w["combo"][len(w["combo"]) - 1]
    if art == "spin":
        emit("attack", cx, cy, fx, fy, w["reach"] * 1.15, -1.0, fin + pw, 2)
    elif art == "slam":
        emit("attack", cx, cy, fx, fy, w["reach"] * 1.05, -1.0, fin + pw, 2)
        world.camera.shake(intensity=7, duration=0.22)
    elif art == "lunge":
        dash_t = DASH_TIME * 0.6
        iframe = max(iframe, 0.30)
        emit("attack", cx, cy, fx, fy, w["reach"] * 1.1, w["arc"] * 0.9,
             fin + pw, 2)
    elif art == "charge":
        dash_t = DASH_TIME * 0.9
        iframe = max(iframe, 0.34)
        emit("attack", cx, cy, fx, fy, w["reach"] * 1.4, w["arc"] * 0.8,
             fin + pw, 2)
    elif art == "multishot":
        md = w["combo"][1] + pw + int(game.get("magic", 0))
        _fire(w, md, 0.17)
        _fire(w, md, 0.0)
        _fire(w, md, -0.17)
    elif art == "burst":
        md = fin + pw * 2 + int(game.get("magic", 0))
        emit("attack", cx, cy, 1.0, 0.0, w["reach"] * 0.55, -1.0, md, 2)
        world.camera.shake(intensity=5, duration=0.2)
    combo_idx = 0
    emit("show_toast", ART_NAMES.get(art, "Art"), (255, 230, 180), 0.9)


def on_start():
    global iframe, dodge_timer, dodge_cd, combo_idx, atk_timer, m_prev, j_prev
    global dash_t, echo_t, echo_cd, rift_t, hist, r_prev, k_prev, art_cd, shot_uid
    iframe = 0.0
    dodge_timer = 0.0
    dodge_cd = 0.0
    combo_idx = 0
    atk_timer = 0.0
    m_prev = False
    j_prev = False
    r_prev = False
    k_prev = False
    dash_t = 0.0
    echo_t = 0.0
    echo_cd = 0.0
    rift_t = 0.0
    art_cd = 0.0
    shot_uid = 0
    hist = []
    game.set("timeline", 0)


def _aim_mouse():
    global fx, fy
    dx = input.mouse_world_x - (self.x + self.width * 0.5)
    dy = input.mouse_world_y - (self.y + self.height * 0.5)
    d = math.sqrt(dx * dx + dy * dy)
    if d > 0.001:
        fx = dx / d
        fy = dy / d


def _record():
    global hist
    hist.append((self.x, self.y))
    if len(hist) > HIST_CAP:
        del hist[0]


# ── the temporal powers ──────────────────────────────────────────────────────

def _do_rewind():
    global iframe
    n = len(hist)
    if n < 6:
        return
    back = n - 1 - min(90, n - 1)
    tx, ty = hist[back]
    self.x = tx
    self.y = ty
    self.velocity_x = 0.0
    self.velocity_y = 0.0
    iframe = 0.85
    emit("show_toast", "Rewind", (150, 210, 255), 1.2)


def _do_freeze():
    emit("time_freeze", 2.2, 0.0)
    emit("show_toast", "Time Freezes", (150, 210, 255), 1.4)


def _do_dash():
    global dash_t, iframe
    dash_t = DASH_TIME
    iframe = max(iframe, DASH_IFRAME)
    emit("show_toast", "Phase Dash", (170, 230, 255), 1.0)


def _do_age():
    cx = self.x + self.width * 0.5
    cy = self.y + self.height * 0.5
    emit("enemy_age", cx, cy, fx, fy, AGE_RANGE, AGE_ARC, AGE_DPS, AGE_DUR)
    emit("show_toast", "Age Decay", (196, 150, 220), 1.4)


def _do_echo():
    global echo_t, echo_cd
    echo_t = ECHO_DUR
    echo_cd = 0.0
    emit("show_toast", "Time Echo", (170, 230, 255), 1.4)


def _do_rift():
    global rift_t
    cx = self.x + self.width * 0.5
    cy = self.y + self.height * 0.5
    ex = cx + fx * RIFT_DIST
    ey = cy + fy * RIFT_DIST
    ex = max(70.0, min(__MAPW__ - 70.0, ex))
    ey = max(70.0, min(__MAPH__ - 70.0, ey))
    e1 = world.find("RiftEntry")
    e2 = world.find("RiftExit")
    if e1 is not None:
        e1.x = cx - 15.0
        e1.y = cy - 23.0
        e1.visible = True
    if e2 is not None:
        e2.x = ex - 15.0
        e2.y = ey - 23.0
        e2.visible = True
    self.x = ex - self.width * 0.5
    self.y = ey - self.height * 0.5
    self.velocity_x = 0.0
    self.velocity_y = 0.0
    rift_t = 0.45
    emit("show_toast", "Temporal Rift", (180, 140, 255), 1.2)


def _do_shift():
    tl = 1 - int(game.get("timeline", 0))
    game.set("timeline", tl)
    emit("show_toast", "Timeline: %s" % ("the past" if tl else "the present"),
         (200, 180, 255), 1.6)


def _execute(name):
    if name == "rewind":
        _do_rewind()
    elif name == "time_freeze":
        _do_freeze()
    elif name == "temporal_dash":
        _do_dash()
    elif name == "age_decay":
        _do_age()
    elif name == "time_echo":
        _do_echo()
    elif name == "temporal_rift":
        _do_rift()
    elif name == "timeline_shift":
        _do_shift()


def _try_cast(i):
    a = ABIL[i]
    if game.get("state", "play") != "play" or game.get("title_up", False):
        return
    if game.get("cd%d" % i, 0.0) > 0.0:
        return
    if game.get("chrono", 0.0) < a["cost"]:
        emit("show_toast", "Not enough Chronology", (220, 140, 140), 1.0)
        return
    game.set("chrono", game.get("chrono", 0.0) - a["cost"])
    game.set("cd%d" % i, a["cd"])
    _execute(a["name"])


def _poll_powers():
    i = 0
    while i < len(ABIL):
        if input.pressed(ABIL[i]["key"]):
            _try_cast(i)
        i += 1


def _update_echo(dt):
    global echo_t, echo_cd
    g = world.find("EchoGhost")
    if echo_t <= 0.0:
        if g is not None:
            g.visible = False
        return
    echo_t = echo_t - dt
    ex = self.x + self.width * 0.5
    ey = self.y + self.height * 0.5
    if g is not None and len(hist) > 2:
        idx = len(hist) - 1 - ECHO_DELAY
        if idx < 0:
            idx = 0
        gx, gy = hist[idx]
        g.x = gx
        g.y = gy
        g.visible = True
        ex = gx + self.width * 0.5
        ey = gy + self.height * 0.5
    echo_cd = echo_cd - dt
    if echo_cd <= 0.0:
        echo_cd = ECHO_ATK
        w = _weapon()
        edmg = max(1, w["combo"][0] // 2 + int(game.get("power", 0)) // 2)
        emit("attack", ex, ey, fx, fy, w["reach"], w["arc"], edmg, 0)


def _update_rift(dt):
    global rift_t
    if rift_t <= 0.0:
        return
    rift_t = rift_t - dt
    if rift_t <= 0.0:
        for nm in ("RiftEntry", "RiftExit"):
            o = world.find(nm)
            if o is not None:
                o.visible = False


def on_update(dt):
    global atk_timer, combo_idx, combo_reset, atk_locked, dodge_timer, dodge_cd
    global iframe, stam_delay, fx, fy, kb, kbx, kby, m_prev, j_prev, dash_t
    global r_prev, k_prev, art_cd

    atk_timer = max(0.0, atk_timer - dt)
    dodge_cd = max(0.0, dodge_cd - dt)
    iframe = max(0.0, iframe - dt)
    kb = max(0.0, kb - dt)
    combo_reset = max(0.0, combo_reset - dt)
    atk_locked = max(0.0, atk_locked - dt)
    art_cd = max(0.0, art_cd - dt)
    if combo_reset <= 0.0 and atk_timer <= 0.0:
        combo_idx = 0

    frozen = (game.get("state", "play") != "play"
              or game.get("title_up", False))

    _aim_mouse()
    if not frozen:
        _record()
        _poll_powers()
        if input.pressed("q"):
            _cycle(-1)
        if input.pressed("e"):
            _cycle(1)

    mvx = 0.0
    mvy = 0.0
    if not frozen and dodge_timer <= 0.0 and dash_t <= 0.0:
        if input.key("a") or input.key("left"):
            mvx -= 1.0
        if input.key("d") or input.key("right"):
            mvx += 1.0
        if input.key("w") or input.key("up"):
            mvy -= 1.0
        if input.key("s") or input.key("down"):
            mvy += 1.0
    ml = math.sqrt(mvx * mvx + mvy * mvy)

    stam = game.get("stamina", STAM_MAX)

    if (not frozen and dodge_timer <= 0.0 and dash_t <= 0.0
            and dodge_cd <= 0.0 and stam >= DODGE_COST
            and input.pressed("space")):
        dodge_timer = DODGE_TIME
        dodge_cd = DODGE_CD
        iframe = max(iframe, DODGE_IFRAME)
        stam -= DODGE_COST
        stam_delay = STAM_DELAY
        if ml > 0.0:
            fx = mvx / ml
            fy = mvy / ml
        emit("player_dodge", self.x + self.width * 0.5,
             self.y + self.height * 0.5)

    if dash_t > 0.0:
        dash_t = max(0.0, dash_t - dt)
        self.velocity_x = fx * DASH_SPEED
        self.velocity_y = fy * DASH_SPEED
    elif dodge_timer > 0.0:
        dodge_timer = max(0.0, dodge_timer - dt)
        self.velocity_x = fx * DODGE_SPEED
        self.velocity_y = fy * DODGE_SPEED
    else:
        target = SPEED
        sprinting = not frozen and ml > 0.0 and input.key("shift") and stam > 1.0
        if sprinting:
            target = SPRINT
            stam = stam - SPRINT_DRAIN * dt
            stam_delay = STAM_DELAY
        if ml > 0.0:
            a = min(1.0, 12.0 * dt)
            self.velocity_x += (mvx / ml * target - self.velocity_x) * a
            self.velocity_y += (mvy / ml * target - self.velocity_y) * a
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

    m_down = input.mouse_button(1)
    j_down = input.key("j")
    pressed = (m_down and not m_prev) or (j_down and not j_prev)
    m_prev = m_down
    j_prev = j_down

    if (not frozen and pressed and dodge_timer <= 0.0 and dash_t <= 0.0
            and atk_locked <= 0.0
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

    _update_echo(dt)

    if rift_t > 0.0:
        _update_rift(dt)

    if iframe > 0.0:
        self.visible = (time.frame // 3) % 2 == 0
    else:
        self.visible = True


def on_player_damaged(amount, sx, sy):
    global iframe, kb, kbx, kby
    if game.get("state", "play") != "play" or game.get("title_up", False):
        return
    if iframe > 0.0:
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
'''

PLAYER_SCRIPT = PLAYER_SCRIPT.replace("__ABILITIES__", repr(ABILITIES))
PLAYER_SCRIPT = PLAYER_SCRIPT.replace("__MAPW__", str(MAP_W))
PLAYER_SCRIPT = PLAYER_SCRIPT.replace("__MAPH__", str(MAP_H))


# ─────────────────────────────────────────────────────────────────────────────
# ENEMY — ONE script, data-driven by a "kind" prop
#   modes: idle -> chase -> wind (telegraph) -> strike -> recover  (+ dead)
#   Stage 2: each enemy carries its own TIME-SCALE, so Time Freeze / slow can
#   stretch or halt it, and Age Decay rots it for sustained damage.
# ─────────────────────────────────────────────────────────────────────────────

ENEMY_SCRIPT = r'''
TYPES = __TYPES__
RESPAWN = 14.0

kind = "thornling"
tier = 1
hp = 40
maxhp = 40
dmg = 8
speed = 96.0
xp = 18
aggro = 340.0
atk_range = 48.0
windup = 0.45
atk_cd = 1.1
shade = (120, 150, 90)
home_x = 0.0
home_y = 0.0
mode = "idle"
timer = 0.0
wind = 0.0
hurt_t = 0.0
dead = False
resp = 0.0
bar = ""
tscale = 1.0
tscale_t = 0.0
age_dps = 0.0
age_t = 0.0
age_tick = 0.0
age_acc = 0.0
is_boss = False


def _apply():
    global hp, maxhp, dmg, speed, xp, aggro, atk_range, windup, atk_cd, shade
    d = TYPES.get(kind, TYPES["thornling"])
    s = 0.75 + 0.25 * tier
    maxhp = int(d["hp"] * s)
    hp = maxhp
    dmg = int(d["dmg"] * s)
    speed = d["speed"]
    xp = int(d["xp"] * tier)
    aggro = d["aggro"]
    atk_range = d["atk_range"]
    windup = d["windup"]
    atk_cd = d["atk_cd"]
    shade = d["color"]
    self.width = d["w"]
    self.height = d["h"]


def on_start():
    global kind, tier, home_x, home_y, mode, timer, wind, hurt_t, dead, resp, bar
    global tscale, tscale_t, age_dps, age_t, age_tick, age_acc
    kind = self.props.get("kind", "thornling")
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
    tscale = 1.0
    tscale_t = 0.0
    age_dps = 0.0
    age_t = 0.0
    age_tick = 0.0
    age_acc = 0.0
    self.color = shade


def _respawn():
    global hp, mode, timer, hurt_t, dead, resp, tscale, tscale_t, age_t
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
    tscale = 1.0
    tscale_t = 0.0
    age_t = 0.0
    b = world.find(bar)
    if b is not None:
        b.visible = True


def on_time_freeze(dur, scale):
    global tscale, tscale_t
    if dead:
        return
    d = TYPES.get(kind, {})
    if bool(d.get("boss", False)) or bool(self.props.get("boss", False)):
        scale = 0.5 if scale < 0.5 else scale
        dur = dur * 0.5
    tscale = scale
    tscale_t = dur


def on_enemy_age(cx, cy, fx, fy, reach, arc, dps, dur):
    global age_dps, age_t, hurt_t
    if dead or hp <= 0:
        return
    scx = self.x + self.width * 0.5
    scy = self.y + self.height * 0.5
    dx = scx - cx
    dy = scy - cy
    d = math.sqrt(dx * dx + dy * dy)
    if d > reach:
        return
    if d > 1.0 and (dx / d) * fx + (dy / d) * fy < arc:
        return
    age_dps = dps
    age_t = dur
    hurt_t = max(hurt_t, 0.1)


def on_update(dt):
    global mode, timer, wind, hurt_t, dead, resp
    global tscale, tscale_t, age_t, age_tick, age_acc, hp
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

    # Temporal state decays in REAL time, so a freeze cannot freeze itself.
    if tscale_t > 0.0:
        tscale_t = tscale_t - dt
        if tscale_t <= 0.0:
            tscale = 1.0

    # Accelerated ageing: damages over real time, ignoring slow/freeze.
    if age_t > 0.0:
        age_t = age_t - dt
        hp = hp - age_dps * dt
        age_acc = age_acc + age_dps * dt
        age_tick = age_tick + dt
        hurt_t = max(hurt_t, 0.06)
        if age_tick >= 0.5:
            age_tick = 0.0
            emit("enemy_damaged", self.x + self.width * 0.5,
                 self.y + self.height * 0.5, int(max(1.0, age_acc)), False)
            age_acc = 0.0
        if hp <= 0.0:
            _die()
            return

    if b is not None:
        b.value = float(max(0.0, hp))
        b.max_value = float(maxhp)

    # Everything else runs on TEMPORAL time (0 while frozen).
    edt = dt * tscale
    if edt <= 0.0:
        self.velocity_x = 0.0
        self.velocity_y = 0.0
        self.color = (150, 210, 255)
        return

    hurt_t = max(0.0, hurt_t - edt)
    timer = timer - edt

    p = world.find("Player")
    if p is None:
        return
    cx = self.x + self.width * 0.5
    cy = self.y + self.height * 0.5
    dx = (p.x + p.width * 0.5) - cx
    dy = (p.y + p.height * 0.5) - cy
    d = math.sqrt(dx * dx + dy * dy)
    if d < 0.001:
        d = 0.001
    ux = dx / d
    uy = dy / d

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
        wind = wind - edt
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
        self.color = shade


def _die():
    global dead, resp, hp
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
         self.y + self.height * 0.5, xp, kind)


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

ENEMY_SCRIPT = ENEMY_SCRIPT.replace("__TYPES__", repr(ENEMY_TYPES))


# ─────────────────────────────────────────────────────────────────────────────
# TIMELINE OBJECT — flips between present / past with the Timeline Shift power
#   role "present": solid barrier that exists only in the present
#   role "past":    bloom that exists only in the past
# ─────────────────────────────────────────────────────────────────────────────

TIMELINE_SCRIPT = r'''
role = "present"


def on_start():
    global role
    role = self.props.get("role", "present")
    _apply()


def _apply():
    t = int(game.get("timeline", 0))
    if role == "present":
        if t == 0:
            self.visible = True
            self.collidable = True
            self.color = (128, 124, 116)
        else:
            self.visible = False
            self.collidable = False
    else:
        if t == 1:
            self.visible = True
            self.collidable = False
            self.color = (150, 200, 120)
        else:
            self.visible = False
            self.collidable = False


def on_update(dt):
    _apply()
'''


# ─────────────────────────────────────────────────────────────────────────────
# MANAGER (world script) — state, HUD, XP/leveling, Chronology, damage numbers
# ─────────────────────────────────────────────────────────────────────────────

MANAGER_SCRIPT = r'''
XP_BASE = 55
MAX_LEVEL = 20
DMG_SLOTS = {dmg_slots}
CHRONO_BASE = {chrono_base}
CHRONO_REGEN = {chrono_regen}
ABIL = __ABILITIES__


def on_start():
    game.set("state", "play")
    game.set("title_up", True)
    game.set("hp", 120)
    game.set("max_hp", 120)
    game.set("stamina", 100.0)
    game.set("level", 1)
    game.set("xp", 0)
    game.set("xp_next", XP_BASE)
    game.set("power", 0)
    game.set("kills", 0)
    game.set("attr_points", 0)
    game.set("chronology", 0)
    game.set("chrono_max", CHRONO_BASE)
    game.set("chrono", CHRONO_BASE)
    game.set("timeline", 0)
    game.set("toast", "")
    game.set("toast_life", 0.0)
    game.set("dmg_next", 0)
    for i in range(len(ABIL)):
        game.set("cd%d" % i, 0.0)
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


def _hide_overlays():
    for n in ("TitlePanel", "TitleTitle", "TitleSub", "TitleHint",
              "TitleRecord", "DeadPanel", "DeadTitle", "DeadStats", "DeadHint"):
        _show(n, False)


def _show_title():
    _hide_overlays()
    for n in ("TitlePanel", "TitleTitle", "TitleSub", "TitleHint",
              "TitleRecord"):
        _show(n, True)
    best = save.get("fractured_best_level", 1)
    if best > 1:
        _label("TitleRecord", "Best level reached: %d" % best,
               (185, 195, 220), 18, "center")
    else:
        _label("TitleRecord",
               "Time broke. You are the only one who remembers it breaking.",
               (185, 195, 220), 16, "center")


def _dismiss_title():
    game.set("title_up", False)
    _hide_overlays()


def _toast(msg, color=(255, 235, 170), life=2.2):
    game.set("toast", msg)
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


def _sync_abilities():
    ready = game.get("chrono", 0.0)
    i = 0
    while i < len(ABIL):
        a = ABIL[i]
        cd = game.get("cd%d" % i, 0.0)
        lbl = world.find("Abl%d" % i)
        if lbl is not None:
            if cd > 0.0:
                lbl.text = "%s  %.1f" % (a["label"], cd)
                lbl.text_color = (128, 138, 156)
            else:
                lbl.text = "%s  [%s]" % (a["label"], a["key"])
                if ready >= a["cost"]:
                    lbl.text_color = (176, 236, 255)
                else:
                    lbl.text_color = (176, 128, 128)
        bar = world.find("ACd%d" % i)
        if bar is not None:
            bar.max_value = float(a["cd"])
            bar.value = float(max(0.0, a["cd"] - cd))
        i += 1


def _sync_hud():
    b = world.find("HPBar")
    if b is not None:
        b.value = float(game.get("hp", 120))
        b.max_value = float(game.get("max_hp", 120))
    b = world.find("StamBar")
    if b is not None:
        b.value = float(game.get("stamina", 100.0))
        b.max_value = 100.0
    b = world.find("XPBar")
    if b is not None:
        b.value = float(game.get("xp", 0))
        b.max_value = float(max(1, game.get("xp_next", XP_BASE)))
    b = world.find("ChronoBar")
    if b is not None:
        b.value = float(game.get("chrono", 0.0))
        b.max_value = float(max(1.0, game.get("chrono_max", CHRONO_BASE)))
    _label("LevelLabel", "LV %d     %d / %d XP     %d kills     %d AP"
           % (game.get("level", 1), game.get("xp", 0),
              game.get("xp_next", XP_BASE), game.get("kills", 0),
              game.get("attr_points", 0)), (240, 232, 200), 15)
    _sync_abilities()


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
    mx = game.get("max_hp", 120) + 16
    game.set("max_hp", mx)
    game.set("hp", mx)
    game.set("attr_points", game.get("attr_points", 0) + 3)
    save.set("fractured_best_level", max(save.get("fractured_best_level", 1), lv))
    _toast("LEVEL %d!   +2 Power, +16 Vitality, +3 attribute points" % lv,
           (255, 240, 130), 2.6)
    _sync_hud()


def on_update(dt):
    tl = game.get("toast_life", 0.0)
    if tl > 0.0:
        tl = tl - dt
        game.set("toast_life", tl)
        _show("Toast", tl > 0.0)

    # Chronology regenerates and cooldowns tick even behind the title card.
    cmax = CHRONO_BASE + game.get("chronology", 0) * 10.0
    game.set("chrono_max", cmax)
    ch = game.get("chrono", cmax) + CHRONO_REGEN * dt
    if ch > cmax:
        ch = cmax
    game.set("chrono", ch)
    i = 0
    while i < len(ABIL):
        c = game.get("cd%d" % i, 0.0)
        if c > 0.0:
            c = c - dt
            if c < 0.0:
                c = 0.0
            game.set("cd%d" % i, c)
        i += 1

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
    if game.get("state", "play") != "play" and key == "r":
        world.restart()


def on_show_toast(msg, color, life):
    _toast(msg, color, life)


def on_enemy_damaged(x, y, amount, crit):
    _popup(x, y, amount, (255, 170, 90) if crit else (255, 235, 175))


def on_enemy_died(x, y, xp, kind):
    game.set("xp", game.get("xp", 0) + int(xp))
    game.set("kills", game.get("kills", 0) + 1)
    _toast("+%d XP" % int(xp), (255, 235, 170), 1.4)
    _level_check()
    _sync_hud()


def on_player_hp_changed(hp):
    if hp <= 0 and game.get("state", "play") == "play":
        _defeat()


def _defeat():
    game.set("state", "dead")
    p = world.find("Player")
    if p is not None:
        p.visible = False
    _label("DeadTitle", "THE HOUR ENDS", (255, 130, 130), 38, "center",
           visible=True)
    _label("DeadStats", "You fell at level %d after %d kills."
           % (game.get("level", 1), game.get("kills", 0)),
           (215, 205, 205), 20, "center", visible=True)
    _label("DeadHint", "R to rewind to the start of this hour", (215, 185, 185),
           17, "center", visible=True)
    _show("DeadPanel", True)
'''

MANAGER_SCRIPT = (MANAGER_SCRIPT
                  .replace("{dmg_slots}", str(DMG_SLOTS))
                  .replace("{chrono_base}", str(CHRONO_BASE))
                  .replace("{chrono_regen}", str(CHRONO_REGEN))
                  .replace("__ABILITIES__", repr(ABILITIES)))

DMG_NUM_SCRIPT = r'''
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
    (520, 1120), (1680, 1180), (760, 1300), (1440, 1300), (300, 380),
    (1900, 380), (1100, 1420),
]

RUINS = [
    (700, 560), (1500, 560), (1100, 900),
]

TREES = [
    (200, 820), (300, 1000), (180, 1240), (2020, 820), (1920, 1000),
    (2040, 1240), (900, 220), (1300, 220), (1100, 1500),
]

ENEMIES = [
    ("ThornlingA", 760, 900, "thornling", 1),
    ("ThornlingB", 1420, 950, "thornling", 1),
    ("ThornlingC", 1100, 1180, "thornling", 2),
]

# Timeline objects: the "present" gate seals the ruin court; the "past" blooms
# only exist when the Timeline Shift power is active.
TIMELINE_OBJS = [
    ("PastGate",  980, 640, 260, 28, "present"),
    ("PastBloom1", 420, 700, 52, 52, "past"),
    ("PastBloom2", 1780, 700, 52, 52, "past"),
    ("PastBloom3", 1100, 1330, 52, 52, "past"),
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


def add_panel(world, name, x, y, w, h, *, bg=(20, 20, 30), alpha=196,
              visible=True):
    pn = UIPanel(name=name, x=x, y=y, width=w, height=h)
    pn.bg_color = bg
    pn.alpha = alpha
    pn.visible = visible
    world.objects.append(pn)
    return pn


def add_bar(world, name, x, y, w, h, *, color=(196, 62, 62),
            low=(196, 62, 62), mid=(216, 168, 44), show_text=False,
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
    add_part(world, "GroundBase", 0, 0, MAP_W, MAP_H, (54, 82, 56),
             collidable=False, z=-100)
    add_part(world, "Clearing", 650, 700, 900, 620, (60, 92, 60),
             collidable=False, z=-99)
    add_part(world, "RuinCourt", 900, 780, 400, 300, (96, 92, 84),
             collidable=False, z=-98)

    for i, (x, y, w, h) in enumerate([
            (0, 0, MAP_W, 40), (0, MAP_H - 40, MAP_W, 40),
            (0, 0, 40, MAP_H), (MAP_W - 40, 0, 40, MAP_H)], start=1):
        add_part(world, "Wall%d" % i, x, y, w, h, (44, 40, 50), z=1)

    for i, (x, y) in enumerate(ROCKS, start=1):
        add_part(world, "Rock%d" % i, x, y, 44, 38, (122, 120, 114),
                 shape="hexagon", z=4)

    for i, (x, y) in enumerate(RUINS, start=1):
        add_part(world, "Pillar%d" % i, x, y, 42, 78, (128, 124, 116), z=3)

    for i, (x, y) in enumerate(TREES, start=1):
        add_part(world, "Tree%d" % i, x, y, 62, 76, (38, 92, 52),
                 shape="circle", collidable=False, z=7)
        add_part(world, "Trunk%d" % i, x + 25, y + 52, 12, 24, (76, 54, 36),
                 z=6)

    add_part(world, "RuinArch", 1050, 300, 180, 40, (128, 124, 116), z=4)
    arch = add_label(world, "ArchLabel", 1050, 270, 180, 26,
                     "Broken Gateway", size=14, color=(210, 216, 235),
                     align="center")
    world.attach_ui(arch.name, "RuinArch", anchor="above", offset_y=-6)

    # ── Timeline objects (present gate / past blooms) ───────────────────────
    for name, x, y, w, h, role in TIMELINE_OBJS:
        col = (128, 124, 116) if role == "present" else (150, 200, 120)
        shp = "rectangle" if role == "present" else "circle"
        add_part(world, name, x, y, w, h, col, shape=shp, z=(3 if role == "present" else 5),
                 collidable=(role == "present"), script=TIMELINE_SCRIPT,
                 tags=("timeline",), props={"role": role})

    add_part(world, "Player", 1100, 1000, 30, 38, (245, 222, 140),
             physics=True, z=5, script=PLAYER_SCRIPT, tags=("player",))

    # ── Power visuals (kept hidden until their power fires) ─────────────────
    add_part(world, "EchoGhost", 0, 0, 30, 38, (150, 190, 255),
             collidable=False, z=4, visible=False)
    add_part(world, "RiftEntry", 0, 0, 30, 46, (180, 140, 255),
             shape="circle", collidable=False, z=6, visible=False)
    add_part(world, "RiftExit", 0, 0, 30, 46, (210, 170, 255),
             shape="circle", collidable=False, z=6, visible=False)

    for name, x, y, kind, tier in ENEMIES:
        col = ENEMY_TYPES[kind]["color"]
        add_part(world, name, x, y, ENEMY_TYPES[kind]["w"],
                 ENEMY_TYPES[kind]["h"], col, physics=True, z=5,
                 script=ENEMY_SCRIPT, tags=("enemy",),
                 props={"kind": kind, "tier": int(tier), "bar": "EBar_" + name})
        add_bar(world, "EBar_" + name, 0, 0, 36, 6, color=(210, 60, 60),
                show_text=False)
        world.attach_ui("EBar_" + name, name, anchor="above", offset_y=-10)

    mgr = world.add_world_script(name="GameManager")
    mgr.script = MANAGER_SCRIPT

    _build_hud(world)
    return world


def _build_hud(world):
    add_panel(world, "HudPanel", 10, 8, 360, 116, bg=(18, 20, 26), alpha=196)
    add_bar(world, "HPBar", 22, 18, 336, 20, color=(196, 62, 62))
    add_bar(world, "StamBar", 22, 42, 336, 12, color=(90, 200, 150),
            low=(90, 200, 150), mid=(90, 200, 150), show_text=False)
    add_bar(world, "XPBar", 22, 58, 336, 8, color=(230, 200, 90),
            low=(230, 200, 90), mid=(230, 200, 90), show_text=False)
    add_bar(world, "ChronoBar", 22, 70, 336, 10, color=(110, 200, 240),
            low=(110, 200, 240), mid=(110, 200, 240), show_text=False)
    add_label(world, "LevelLabel", 22, 84, 344, 22, "LV 1", size=15,
              color=(240, 232, 200))

    add_label(world, "TitleWord", 700, 12, 320, 30, "Verdant Expanse",
              size=22, color=(210, 226, 200), align="center")

    add_label(world, "HintLabel", 10, 606, 1000, 20,
              "WASD move   Shift sprint   Space dodge   LMB / J attack"
              "                   1-7 temporal powers",
              size=14, color=(200, 206, 220))

    add_label(world, "Toast", 160, 500, 700, 30, "", size=22,
              color=(255, 235, 170), align="center", visible=False)

    add_panel(world, "TitlePanel", 160, 110, 700, 380, bg=(14, 16, 26),
              alpha=242)
    add_label(world, "TitleTitle", 160, 140, 700, 60,
              "FRACTURED - THE LAST HOUR", size=30,
              color=(150, 210, 255), align="center")
    add_label(world, "TitleSub", 160, 214, 700, 170,
              "Time has broken here before. It will break again.\n"
              "Every hour this world ends, and every hour it forgets.\n\n"
              "You are the one who remembers.\n\n"
              "Weave the seven temporal powers to survive the hour.",
              size=18, color=(222, 226, 240), align="center")
    add_label(world, "TitleRecord", 160, 392, 700, 26, "", size=16,
              color=(185, 195, 220), align="center")
    add_label(world, "TitleHint", 160, 436, 700, 26,
              "click, or press a key, to begin", size=16,
              color=(180, 188, 205), align="center")

    add_panel(world, "DeadPanel", 200, 180, 620, 250, bg=(24, 14, 18),
              alpha=242, visible=False)
    add_label(world, "DeadTitle", 200, 200, 620, 40, "", size=38,
              color=(255, 130, 130), align="center", visible=False)
    add_label(world, "DeadStats", 200, 254, 620, 40, "", size=20,
              color=(215, 205, 205), align="center", visible=False)
    add_label(world, "DeadHint", 200, 388, 620, 26, "", size=16,
              color=(215, 185, 185), align="center", visible=False)

    # ── temporal power bar ──────────────────────────────────────────────────
    add_panel(world, "PowerBar", 140, 534, 740, 62, bg=(16, 22, 30), alpha=186)
    SLOT_W = 96
    SLOT_GAP = 8
    for i, a in enumerate(ABILITIES):
        x = 150 + i * (SLOT_W + SLOT_GAP)
        add_panel(world, "ASlot%d" % i, x, 540, SLOT_W, 50, bg=(26, 32, 42),
                  alpha=210)
        add_label(world, "Abl%d" % i, x, 546, SLOT_W, 22,
                  "%s  [%s]" % (a["label"], a["key"]), size=13,
                  color=(176, 236, 255), align="center")
        add_bar(world, "ACd%d" % i, x + 6, 574, SLOT_W - 12, 6,
                color=(120, 180, 255), show_text=False)

    for i in range(DMG_SLOTS):
        lb = add_label(world, "Dmg%d" % i, 0, 0, 60, 26, "", size=18,
                       color=(255, 255, 255), align="center")
        lb.script = DMG_NUM_SCRIPTS[i]


def render_thumbnail(path):
    os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
    os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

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

    world = build_world()

    physics = PhysicsEngine(); physics.start()
    physics.gravity = getattr(world, "gravity", 0.0)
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

    _step(30)
    _bt._engine_game.set("title_up", False)
    for nm in ("TitlePanel", "TitleTitle", "TitleSub", "TitleRecord",
               "TitleHint"):
        o = next((x for x in world.objects if x.name == nm), None)
        if o is not None:
            o.visible = False
    _step(40)

    cam = next((o for o in world.objects if o.object_type == "Camera"), None)
    renderer = Renderer()
    if cam is not None:
        renderer.cam_x, renderer.cam_y, renderer.zoom = cam.update(
            1 / 60, world, GAME_WIDTH, GAME_HEIGHT)

    try:
        surface = pygame.Surface((GAME_WIDTH, GAME_HEIGHT))
        surface.fill((54, 82, 56))
        renderer.draw_objects(
            surface, pygame.Rect(0, 0, GAME_WIDTH, GAME_HEIGHT), world, None,
            dt=1 / 60)
        pygame.image.save(surface, path)
    finally:
        for name in ("_engine_physics", "_engine_tweens", "_engine_timers",
                     "_engine_save", "_engine_game", "_engine_world",
                     "_engine_scripts", "_engine_time"):
            setattr(_bt, name, None)
    return world


def main():
    world = build_world()
    world.save(OUT_PATH)
    print("Saved project -> %s" % OUT_PATH)
    print("  %d objects, %d world script(s)"
          % (len(world.objects), len(world.world_scripts)))
    thumb = os.path.join("projects", PROJECT_NAME + ".png")
    render_thumbnail(thumb)
    print("  thumbnail -> %s" % thumb)
    print("Play it:  python launcher.py  (click the '%s' card)" % PROJECT_NAME)


if __name__ == "__main__":
    main()
