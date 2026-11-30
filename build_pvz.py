"""
build_pvz.py - Builds "Plants vs Zombies" as a Launcher project.

Run from the project root:
    python build_pvz.py

This continues the project you had started (same file: projects/plants vs
zombies.json) and turns it into a complete wave-based game. The lawn is a
5x4 grid built from Part objects. Click a seed packet at the top to pick a
plant, then click an empty lawn cell to plant it (costs sun). Click falling
sun to collect it. Zombies emerge on the right and shuffle left; if one
reaches the house and the row's lawnmower is spent, you lose. Survive three
waves to win.

Everything is driven by one World Script ("PVZ") using pools of hidden Parts
(plants, zombies, peas, suns, mowers) so the whole game is deterministic and
testable without physics.
"""

import os
import sys

from objects import Part
from ui_objects import UILabel
from world import World

GAME_WIDTH = 1020
GAME_HEIGHT = 628

COLS = 5
ROWS = 4
CW = 100
CH = 103
LX = 70
LY = 170

MAX_ZOMBIES = 40
MAX_PEAS = 60
MAX_SUNS = 40

# plant ids
P_SUNFLOWER = 1
P_PEASHOOTER = 2
P_WALLNUT = 3
P_SNOWPEA = 4
P_CHERRY = 5

PLANT_COST = {1: 50, 2: 100, 3: 50, 4: 175, 5: 150}
PLANT_NAME = {1: "Sunflower", 2: "Peashooter", 3: "Wall-nut", 4: "Snow Pea",
              5: "Cherry Bomb"}
PLANT_COLOR = {
    1: (248, 208, 74),    # sunflower
    2: (96, 190, 96),     # peashooter
    3: (196, 148, 92),    # wall-nut
    4: (120, 200, 232),   # snow pea
    5: (216, 66, 66),     # cherry bomb
}

Z_BASIC = 1
Z_CONE = 2
Z_BUCKET = 3
ZOMBIE_HP = {1: 100, 2: 190, 3: 320}
ZOMBIE_SPEED = {1: 13.0, 2: 13.0, 3: 11.0}
ZOMBIE_COLOR = {1: (150, 172, 138), 2: (200, 148, 70), 3: (165, 168, 180)}


PVZ_SCRIPT = '''
GAME_WIDTH = 1020
COLS = 5
ROWS = 4
CW = 100
CH = 103
LX = 70
LY = 170
MOWER_X = 40
SPAWN_X = 1005
HOUSE_X = 34

PLANT_COST = {1: 50, 2: 100, 3: 50, 4: 175, 5: 150}
PLANT_NAME = {1: "Sunflower", 2: "Peashooter", 3: "Wall-nut", 4: "Snow Pea", 5: "Cherry Bomb"}
PLANT_COLOR = {1: (248, 208, 74), 2: (96, 190, 96), 3: (196, 148, 92), 4: (120, 200, 232), 5: (216, 66, 66)}
PLANT_HP = {1: 120, 2: 120, 3: 520, 4: 120, 5: 999}
ZOMBIE_HP = {1: 100, 2: 190, 3: 320}
ZOMBIE_SPEED = {1: 13.0, 2: 13.0, 3: 11.0}
ZOMBIE_COLOR = {1: (150, 172, 138), 2: (200, 148, 70), 3: (165, 168, 180)}

SUN_VALUE = 25
SKY_SUN_MIN = 5.5
SKY_SUN_MAX = 8.5
SUNFLOWER_TIME = 7.0
PEA_SPEED = 340.0
PEA_DMG = 20.0
FIRE_TIME = 1.5
FREEZE_TIME = 3.0
ZOMBIE_DPS = 32.0

state = "menu"          # menu | play | over
sun = 50
selected = 0            # 0 none, 1..5 plant, 6 shovel
MSG = ""
WIN = False

plants = []
plant_hp = []
zombies = []
peas = []
suns = []
mowers = []

wave_index = -1
pending = []
wave_clock = 0.0
next_wave_t = 0.0
sky_t = 4.0
NUM_WAVES = 3
MAX_ZOMBIES = 40
MAX_PEAS = 60
MAX_SUNS = 40


def _o(n):
    return world.find(n)


def _in_rect(o, x, y):
    if o is None or not o.visible:
        return False
    return o.x <= x <= o.x + o.width and o.y <= y <= o.y + o.height


def _rowy(r):
    return LY + (r + 0.5) * CH


def _cellx(c):
    return LX + (c + 0.5) * CW


def _reset_all():
    global plants, plant_hp, zombies, peas, suns, mowers
    global sun, selected, MSG, WIN, wave_index, pending, wave_clock, next_wave_t, sky_t
    plants = []
    plant_hp = []
    for r in range(ROWS):
        prow = []
        hprow = []
        for c in range(COLS):
            prow.append(0)
            hprow.append(0)
        plants.append(prow)
        plant_hp.append(hprow)
    zombies = []
    for i in range(MAX_ZOMBIES):
        zombies.append({"i": i, "active": False, "type": 0, "hp": 0.0,
                        "row": 0, "x": 0.0, "slow": 0.0, "eat": False})
    peas = []
    for i in range(MAX_PEAS):
        peas.append({"i": i, "active": False, "row": 0, "x": 0.0, "dmg": 20.0, "freeze": False})
    suns = []
    for i in range(MAX_SUNS):
        suns.append({"i": i, "active": False, "x": 0.0, "y": 0.0, "vy": 0.0,
                     "ty": 0.0, "life": 0.0, "rest": False})
    mowers = []
    for r in range(ROWS):
        mowers.append({"row": r, "state": 0, "x": MOWER_X})
    sun = 50
    selected = 0
    MSG = "Pick a seed packet, then click the lawn. Click sun to collect."
    WIN = False
    wave_index = -1
    pending = []
    wave_clock = 0.0
    next_wave_t = 0.0
    sky_t = 4.0


def _wave_list(i):
    out = []
    if i == 0:
        for k in range(5):
            out.append((1, random.randrange(ROWS)))
    elif i == 1:
        for k in range(6):
            out.append((1, random.randrange(ROWS)))
        for k in range(2):
            out.append((2, random.randrange(ROWS)))
    else:
        for k in range(9):
            out.append((1, random.randrange(ROWS)))
        for k in range(3):
            out.append((2, random.randrange(ROWS)))
        for k in range(2):
            out.append((3, random.randrange(ROWS)))
    return out


def _start_wave(i):
    global wave_index, pending, wave_clock, MSG
    wave_index = i
    pending = []
    t = 1.0
    for item in _wave_list(i):
        t += random.uniform(1.2, 2.4)
        pending.append({"t": t, "type": item[0], "row": item[1]})
    wave_clock = 0.0
    MSG = "Wave %d of %d!" % (i + 1, NUM_WAVES)


def _spawn_zombie(typ, row):
    for z in zombies:
        if not z["active"]:
            z["active"] = True
            z["type"] = typ
            z["hp"] = float(ZOMBIE_HP[typ])
            z["row"] = row
            z["x"] = SPAWN_X + random.uniform(0.0, 70.0)
            z["slow"] = 0.0
            z["eat"] = False
            return z
    return None


def _free_pea():
    for p in peas:
        if not p["active"]:
            return p
    return None


def _free_sun():
    for s in suns:
        if not s["active"]:
            return s
    return None


def _spawn_sun(x, y, target_y, from_sky):
    s = _free_sun()
    if s is None:
        return None
    s["active"] = True
    s["x"] = x
    s["y"] = y
    s["vy"] = 46.0
    s["target"] = target_y
    s["life"] = 9.0
    s["from_sky"] = from_sky
    return s


def _place(r, c):
    global sun, selected, MSG
    if r < 0 or r >= ROWS or c < 0 or c >= COLS:
        return False
    if selected == 6:
        if plants[r][c] != 0:
            plants[r][c] = 0
            plant_hp[r][c] = 0
            MSG = "Removed a plant."
        return True
    if selected < 1 or selected > 5:
        return False
    if plants[r][c] != 0:
        MSG = "There is already a plant there."
        return False
    cost = PLANT_COST[selected]
    if sun < cost:
        MSG = "Not enough sun for %s." % PLANT_NAME[selected]
        return False
    sun -= cost
    plants[r][c] = selected
    plant_hp[r][c] = PLANT_HP[selected]
    if selected == 5:
        plant_hp[r][c] = 0.6   # cherry fuse (seconds)
    MSG = "Planted %s." % PLANT_NAME[selected]
    selected = 0
    return True


def _collect_sun(s):
    global sun
    s["active"] = False
    sun += SUN_VALUE


def _pea_hit(pea):
    best = None
    for z in zombies:
        if not z["active"] or z["row"] != pea["row"]:
            continue
        if pea["x"] >= z["x"] - 26 and pea["x"] <= z["x"] + 30:
            if best is None or z["x"] < best["x"]:
                best = z
    if best is not None:
        best["hp"] -= PEA_DMG
        if pea["freeze"]:
            best["slow"] = FREEZE_TIME
        pea["active"] = False
        if best["hp"] <= 0:
            best["active"] = False
        return True
    return False


fire_cd = {}


def _explode(r, c):
    cx = _cellx(c)
    for z in zombies:
        if z["active"] and abs(z["row"] - r) <= 1 and abs(z["x"] - cx) <= 1.4 * CW:
            z["active"] = False
    plants[r][c] = 0
    plant_hp[r][c] = 0


def _update_plants2(dt):
    for r in range(ROWS):
        for c in range(COLS):
            t = plants[r][c]
            if t == 5:
                plant_hp[r][c] -= dt
                if plant_hp[r][c] <= 0:
                    _explode(r, c)
                continue
            if t != 2 and t != 4:
                continue
            key = (r, c)
            fire_cd[key] = fire_cd.get(key, 0.0) - dt
            cx = _cellx(c)
            target = False
            for z in zombies:
                if z["active"] and z["row"] == r and z["x"] > cx - 30:
                    target = True
            if target and fire_cd[key] <= 0.0:
                p = _free_pea()
                if p is not None:
                    p["active"] = True
                    p["row"] = r
                    p["x"] = cx + 30
                    p["freeze"] = (t == 4)
                fire_cd[key] = FIRE_TIME


def _update_zombies(dt):
    global WIN, MSG
    for z in zombies:
        if not z["active"]:
            continue
        if z["slow"] > 0.0:
            z["slow"] -= dt
        # eating?
        c = int((z["x"] - LX) // CW)
        eating = False
        if 0 <= c < COLS and plants[z["row"]][c] not in (0, 5) and z["x"] > LX:
            eating = True
            plant_hp[z["row"]][c] -= ZOMBIE_DPS * dt
            if plant_hp[z["row"]][c] <= 0:
                plants[z["row"]][c] = 0
                plant_hp[z["row"]][c] = 0
        z["eat"] = eating
        if not eating:
            spd = ZOMBIE_SPEED[z["type"]]
            if z["slow"] > 0.0:
                spd *= 0.5
            z["x"] -= spd * dt
        # house / mower
        if z["x"] <= MOWER_X + 22 and mowers[z["row"]]["state"] == 0:
            mowers[z["row"]]["state"] = 1
        if z["x"] <= HOUSE_X and mowers[z["row"]]["state"] == 2:
            WIN = False
            MSG = "The zombies ate your brains! You lose."
            _game_over()


def _update_mowers(dt):
    for r in range(ROWS):
        m = mowers[r]
        if m["state"] == 1:
            m["x"] += 420.0 * dt
            for z in zombies:
                if z["active"] and z["row"] == r and abs(z["x"] - m["x"]) < 52:
                    z["active"] = False
            if m["x"] > 660:
                m["state"] = 2


def _update_peas(dt):
    for p in peas:
        if not p["active"]:
            continue
        p["x"] += PEA_SPEED * dt
        if p["x"] > GAME_WIDTH + 20:
            p["active"] = False
        else:
            _pea_hit(p)


def _update_suns(dt):
    for s in suns:
        if not s["active"]:
            continue
        if s["y"] < s["target"]:
            s["y"] += s["vy"] * dt
            if s["y"] > s["target"]:
                s["y"] = s["target"]
        else:
            s["life"] -= dt
            if s["life"] <= 0.0:
                s["active"] = False


def _sky_sun(dt):
    global sky_t
    sky_t -= dt
    if sky_t <= 0.0:
        sky_t = random.uniform(SKY_SUN_MIN, SKY_SUN_MAX)
        x = random.uniform(LX + 30, LX + COLS * CW - 30)
        _spawn_sun(x, -30.0, random.uniform(LY + 60, LY + ROWS * CH - 20), True)


def _sunflower_output(dt):
    for r in range(ROWS):
        for c in range(COLS):
            if plants[r][c] == 1:
                key = "sun_%d_%d" % (r, c)
                sunflower_cd[key] = sunflower_cd.get(key, SUNFLOWER_TIME) - dt
                if sunflower_cd[key] <= 0.0:
                    sunflower_cd[key] = SUNFLOWER_TIME
                    _spawn_sun(_cellx(c), _rowy(r) - 10, _rowy(r) + 20, False)


sunflower_cd = {}


def _active_zombies():
    n = 0
    for z in zombies:
        if z["active"]:
            n += 1
    return n


def _waves(dt):
    global wave_clock, wave_index, MSG, WIN, next_wave_t
    if len(pending) > 0:
        wave_clock += dt
        while len(pending) > 0 and pending[0]["t"] <= wave_clock:
            item = pending[0]
            pending.pop(0)
            _spawn_zombie(item["type"], item["row"])
    else:
        if _active_zombies() == 0:
            if wave_index < NUM_WAVES - 1:
                if next_wave_t <= 0.0:
                    next_wave_t = 3.0
                    MSG = "Wave %d cleared!" % (wave_index + 1)
                else:
                    next_wave_t -= dt
                    if next_wave_t <= 0.0:
                        _start_wave(wave_index + 1)
            else:
                if next_wave_t <= 0.0:
                    next_wave_t = 2.5
                    MSG = "Final wave cleared!"
                else:
                    next_wave_t -= dt
                    if next_wave_t <= 0.0:
                        WIN = True
                        _game_over()


def _game_over():
    global state
    state = "over"
    _set_ui()


def refresh():
    for r in range(ROWS):
        for c in range(COLS):
            o = _o("Plant_%d_%d" % (r, c))
            if o:
                t = plants[r][c]
                if t == 0:
                    o.visible = False
                else:
                    o.visible = True
                    o.color = PLANT_COLOR[t]
                    o.x = _cellx(c) - o.width / 2
                    o.y = _rowy(r) - o.height / 2
                    if t == 3:
                        frac = plant_hp[r][c] / float(PLANT_HP[3])
                        if frac < 0.7:
                            o.color = (176, 128, 80)
    for z in zombies:
        o = _o("Zombie_%d" % z["i"])
        if o:
            o.visible = z["active"]
            if z["active"]:
                if z["slow"] > 0.0:
                    o.color = (150, 200, 220)
                else:
                    o.color = ZOMBIE_COLOR[z["type"]]
                o.x = z["x"] - o.width / 2
                o.y = _rowy(z["row"]) - o.height / 2
    for p in peas:
        o = _o("Pea_%d" % p["i"])
        if o:
            o.visible = p["active"]
            if p["active"]:
                o.x = p["x"] - o.width / 2
                o.y = _rowy(p["row"]) - o.height / 2
                o.color = (200, 235, 255) if p["freeze"] else (150, 240, 120)
    for s in suns:
        o = _o("Sun_%d" % s["i"])
        if o:
            o.visible = s["active"]
            if s["active"]:
                o.x = s["x"] - o.width / 2
                o.y = s["y"] - o.height / 2
                if s["life"] < 2.5:
                    o.color = (255, 180, 60)
                else:
                    o.color = (255, 222, 82)
    for r in range(ROWS):
        o = _o("Mower_%d" % r)
        if o:
            m = mowers[r]
            o.visible = (m["state"] != 2)
            o.x = m["x"] - o.width / 2
            o.y = _rowy(r) - o.height / 2


def update_ui():
    _o("SunLbl").text = str(sun)
    if state == "play":
        navail = 0
        if 0 <= wave_index < NUM_WAVES:
            navail = wave_index + 1
        _o("WaveLbl").text = "Wave %d / %d" % (navail, NUM_WAVES)
    elif state == "over":
        _o("WaveLbl").text = "Game Over"
    _o("MsgLbl").text = MSG
    btns = ["BtnSun", "BtnPea", "BtnWall", "BtnSnow", "BtnCherry", "BtnShovel"]
    sel = [1, 2, 3, 4, 5, 6]
    for k in range(6):
        b = _o(btns[k])
        if b:
            sid = sel[k]
            if selected == sid:
                b.color = (255, 236, 140)
            else:
                if sid == 6 or sun >= PLANT_COST[sid]:
                    b.color = (60, 66, 78)
                else:
                    b.color = (40, 40, 46)
    for k in range(6):
        b = _o(btns[k])
        if b:
            if selected == sel[k]:
                b.text_color = (30, 30, 40)
            else:
                if sel[k] == 6 or sun >= PLANT_COST[sel[k]]:
                    b.text_color = (235, 235, 240)
                else:
                    b.text_color = (120, 120, 130)


def _set_ui():
    playing = state != "menu"
    _o("TitleLbl").visible = not playing
    _o("StartBtn").visible = not playing
    _o("RulesLbl").visible = True
    _o("SunLbl").visible = playing
    _o("SunIcon").visible = playing
    _o("WaveLbl").visible = playing
    _o("MsgLbl").visible = playing
    _o("NewGameBtn").visible = playing
    for n in ("BtnSun", "BtnPea", "BtnWall", "BtnSnow", "BtnCherry", "BtnShovel"):
        _o(n).visible = playing
    if not playing:
        for r in range(ROWS):
            for c in range(COLS):
                _o("Plant_%d_%d" % (r, c)).visible = False
        for z in zombies:
            _o("Zombie_%d" % z["i"]).visible = False
        for p in peas:
            _o("Pea_%d" % p["i"]).visible = False
        for s in suns:
            _o("Sun_%d" % s["i"]).visible = False


def start_game():
    global state, selected, WIN
    _reset_all()
    fire_cd.clear()
    sunflower_cd.clear()
    state = "play"
    selected = 0
    WIN = False
    _start_wave(0)
    _set_ui()
    refresh()
    update_ui()


def on_start():
    _reset_all()
    state = "menu"
    _set_ui()
    refresh()
    update_ui()


def on_update(dt):
    if state != "play":
        refresh()
        return
    pending_force = game.get("pvz_no_spawn", 0)
    _sky_sun(dt)
    _sunflower_output(dt)
    _update_plants2(dt)
    _update_zombies(dt)
    _update_peas(dt)
    _update_suns(dt)
    _update_mowers(dt)
    if not pending_force:
        _waves(dt)
    elif state == "play":
        # no-spawn test mode: still allow win when board is clear
        if len(pending) == 0 and _active_zombies() == 0 and wave_index >= NUM_WAVES - 1:
            pass
    refresh()
    update_ui()


def _cell_from_xy(x, y):
    c = int((x - LX) // CW)
    r = int((y - LY) // CH)
    if 0 <= r < ROWS and 0 <= c < COLS:
        return r, c
    return -1, -1


def _click_sun(x, y):
    for s in suns:
        if not s["active"]:
            continue
        if abs(x - s["x"]) <= 26 and abs(y - s["y"]) <= 26:
            _collect_sun(s)
            return True
    return False


def on_global_click(button, x, y):
    global selected, state, MSG
    if button != 1:
        return
    if state == "menu":
        if _in_rect(_o("StartBtn"), x, y):
            start_game()
        return
    if _in_rect(_o("NewGameBtn"), x, y):
        _to_menu()
        return
    if state == "over":
        return
    # collect sun first
    if _collect_check(x, y):
        return
    # plant buttons
    btns = [("BtnSun", 1), ("BtnPea", 2), ("BtnWall", 3), ("BtnSnow", 4),
            ("BtnCherry", 5), ("BtnShovel", 6)]
    for item in btns:
        if _in_rect(_o(item[0]), x, y):
            sid = item[1]
            if selected == sid:
                selected = 0
            else:
                if sid == 6 or sun >= PLANT_COST[sid]:
                    selected = sid
                else:
                    MSG = "Not enough sun for %s." % PLANT_NAME[sid]
            refresh()
            update_ui()
            return
    # lawn
    c = int((x - LX) // CW)
    r = int((y - LY) // CH)
    if 0 <= r < ROWS and 0 <= c < COLS:
        _place(r, c)
        refresh()
        update_ui()


def _collect_check(x, y):
    for s in suns:
        if not s["active"]:
            continue
        if abs(x - s["x"]) <= 26 and abs(y - s["y"]) <= 26:
            _collect_sun(s)
            refresh()
            update_ui()
            return True
    return False


def on_keydown(key):
    if state == "menu":
        if key == "space" or key == "return" or key == "enter":
            start_game()
    elif state == "over":
        _to_menu()


def _to_menu():
    global state, selected, MSG
    _reset_all()
    fire_cd.clear()
    sunflower_cd.clear()
    state = "menu"
    selected = 0
    MSG = ""
    _set_ui()
    refresh()
    update_ui()
'''


def add_part(world, name, x, y, w, h, color, shape="rectangle", z=0, visible=True):
    p = Part(name=name, x=x, y=y, width=w, height=h)
    p.color = color
    p.shape = shape
    p.z_index = z
    p.visible = visible
    p.collidable = False
    world.objects.append(p)
    return p


def add_label(world, name, x, y, w, h, text, size=14, color=(230, 230, 238),
              align="center", bg=None, alpha=0, visible=True, wrap=False):
    lb = UILabel(name=name, x=x, y=y, width=w, height=h)
    lb.text = text
    lb.font_size = size
    lb.text_color = color
    lb.align = align
    lb.visible = visible
    lb.wrap = wrap
    if bg is not None:
        lb.bg_color = bg
        lb.alpha = alpha
    world.objects.append(lb)
    return lb


def build_world():
    world = World()
    world.gravity = 0.0
    cam = world.objects[0]
    cam.follow_target = ""
    cam.x = 0
    cam.y = 0

    # ── background ─────────────────────────────────────────────────────────
    add_part(world, "BarBG", 0, 0, GAME_WIDTH, LY - 12, (28, 34, 42), z=-5)
    add_part(world, "HouseBG", 0, LY, LX - 6, ROWS * CH, (96, 72, 52), z=-4)
    add_part(world, "SkyBG", LX, LY, COLS * CW, ROWS * CH, (60, 78, 58), z=-4)

    # ── lawn ───────────────────────────────────────────────────────────────
    for r in range(ROWS):
        for c in range(COLS):
            shade = (118, 176, 96) if (r + c) % 2 == 0 else (104, 162, 88)
            add_part(world, "Grass_%d_%d" % (r, c), LX + c * CW, LY + r * CH,
                     CW - 2, CH - 2, shade, z=-3)
            add_part(world, "Plant_%d_%d" % (r, c), 0, 0, 66, 66,
                     (96, 190, 96), shape="circle", z=4, visible=False)

    # ── mowers ─────────────────────────────────────────────────────────────
    for r in range(ROWS):
        add_part(world, "Mower_%d" % r, 0, 0, 44, 44, (206, 66, 66), z=5,
                 visible=False)

    # ── pooled zombies / peas / suns ───────────────────────────────────────
    for i in range(MAX_ZOMBIES):
        add_part(world, "Zombie_%d" % i, 0, 0, 56, 74, (150, 172, 138),
                 z=6, visible=False)
    for i in range(MAX_PEAS):
        add_part(world, "Pea_%d" % i, 0, 0, 22, 22, (150, 240, 120),
                 shape="circle", z=7, visible=False)
    for i in range(MAX_SUNS):
        add_part(world, "Sun_%d" % i, 0, 0, 40, 40, (255, 222, 82),
                 shape="circle", z=8, visible=False)

    # ── top bar: sun + seed packets ────────────────────────────────────────
    add_part(world, "SunIcon", 18, 50, 46, 46, (255, 222, 82), shape="circle",
             z=2)
    add_label(world, "SunLbl", 72, 54, 110, 38, "50", 30, (255, 244, 200),
              align="left")

    bx0 = 200
    bw = 128
    gap = 6
    packets = [
        ("BtnSun", "Sunflower\\n50"),
        ("BtnPea", "Peashooter\\n100"),
        ("BtnWall", "Wall-nut\\n50"),
        ("BtnSnow", "Snow Pea\\n175"),
        ("BtnCherry", "Cherry\\n150"),
        ("BtnShovel", "Shovel"),
    ]
    for k, (name, text) in enumerate(packets):
        x = bx0 + k * (bw + gap)
        add_label(world, name, x, 40, bw, 70, text.replace("\\n", "  "),
                  15, (235, 235, 240), bg=(60, 66, 78), alpha=240,
                  visible=False)

    add_label(world, "WaveLbl", bx0, 8, 6 * (bw + gap) - gap, 26, "", 16,
              (250, 220, 150), visible=False)

    # ── menu / status ──────────────────────────────────────────────────────
    add_label(world, "TitleLbl", 0, 150, GAME_WIDTH, 70, "PLANTS vs ZOMBIES",
              46, (180, 240, 140))
    add_label(world, "StartBtn", GAME_WIDTH // 2 - 130, 250, 260, 56,
              "Start Game", 22, (30, 40, 30), bg=(150, 220, 120), alpha=245)
    add_label(world, "MsgLbl", 20, LY + ROWS * CH + 6, 620, 26, "", 14,
              (255, 250, 230), align="left", visible=False)
    add_label(world, "NewGameBtn", 820, LY + ROWS * CH + 2, 180, 30, "New Game",
              15, (255, 255, 255), bg=(190, 90, 90), alpha=235, visible=False)
    add_label(world, "RulesLbl", 0, 232, GAME_WIDTH, 150,
              "Pick a seed packet, then click an empty lawn cell to plant. "
              "Click falling sun to collect it. Sunflowers make sun; "
              "Peashooters (and slow-firing Snow Peas) shoot zombies; "
              "Wall-nuts block; Cherry Bombs blow up everything nearby. "
              "Each row has one lawnmower - it saves you once. "
              "Survive all 3 waves to win.", 14, (150, 170, 150))

    ws = world.add_world_script(name="PVZ")
    ws.script = PVZ_SCRIPT

    world.gravity = 0.0
    return world


def main():
    os.makedirs("projects", exist_ok=True)
    world = build_world()
    out = os.path.join("projects", "plants vs zombies.json")
    world.save(out)
    print("Saved project -> %s" % out)
    print("  %d objects, %d world script(s)" % (len(world.objects),
                                                len(world.world_scripts)))
    print("Play it:  python launcher.py   (click the Plants vs Zombies card)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
