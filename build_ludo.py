"""
build_ludo.py - Builds "Ludo" as a Launcher project.

Run from the project root:
    python build_ludo.py

Constructs the classic 15x15 cross board out of Part objects and attaches one
World Script that runs the whole game: local hot-seat multiplayer (2-4 human
players on one screen) and a Solo mode (1 human vs 3 CPU). Roll with the mouse
(click the dice) or the Space/Enter key, then click one of your glowing tokens
to move it. First to bring all four tokens home wins.

Saved to projects/Ludo.json in exactly the format the Studio/Launcher use.
"""

import os
import sys

from objects import Part
from ui_objects import UILabel
from world import World

CELL = 38
BOARD = CELL * 15          # 570
BX = 225                   # board left  (centered in 1020-wide canvas)
BY = 29                    # board top

GAME_WIDTH = 1020
GAME_HEIGHT = 628

# ── 52-cell clockwise ring around the cross (col, row), 0-indexed ───────────
PATH = [
    (1, 6), (2, 6), (3, 6), (4, 6), (5, 6),
    (6, 5), (6, 4), (6, 3), (6, 2), (6, 1), (6, 0),
    (7, 0),
    (8, 0), (8, 1), (8, 2), (8, 3), (8, 4), (8, 5),
    (9, 6), (10, 6), (11, 6), (12, 6), (13, 6), (14, 6),
    (14, 7),
    (14, 8), (13, 8), (12, 8), (11, 8), (10, 8), (9, 8),
    (8, 9), (8, 10), (8, 11), (8, 12), (8, 13), (8, 14),
    (7, 14),
    (6, 14), (6, 13), (6, 12), (6, 11), (6, 10), (6, 9),
    (5, 8), (4, 8), (3, 8), (2, 8), (1, 8), (0, 8),
    (0, 7),
    (0, 6),
]

START_INDEX = [1, 14, 27, 40]

HOME_COL = [
    [(1, 7), (2, 7), (3, 7), (4, 7), (5, 7)],       # player 0 (left arm)
    [(7, 1), (7, 2), (7, 3), (7, 4), (7, 5)],       # player 1 (top arm)
    [(13, 7), (12, 7), (11, 7), (10, 7), (9, 7)],   # player 2 (right arm)
    [(7, 13), (7, 12), (7, 11), (7, 10), (7, 9)],   # player 3 (bottom arm)
]

SAFE_INDEX = [1, 14, 27, 40, 8, 21, 34, 47]

COLORS = [
    (214, 70, 70),     # red
    (78, 190, 96),     # green
    (232, 196, 74),    # yellow
    (74, 132, 226),    # blue
]
NAMES = ["Red", "Green", "Yellow", "Blue"]

# base (yard) origin per player, in cells
BASE_ORIGIN = [(0, 0), (9, 0), (9, 9), (0, 9)]


LUDO_SCRIPT = r'''
CELL = 38.0
BX = 225.0
BY = 29.0
TAU = 6.2831853

PATH = [
 (1,6),(2,6),(3,6),(4,6),(5,6),
 (6,5),(6,4),(6,3),(6,2),(6,1),(6,0),
 (7,0),
 (8,0),(8,1),(8,2),(8,3),(8,4),(8,5),
 (9,6),(10,6),(11,6),(12,6),(13,6),(14,6),
 (14,7),
 (14,8),(13,8),(12,8),(11,8),(10,8),(9,8),
 (8,9),(8,10),(8,11),(8,12),(8,13),(8,14),
 (7,14),
 (6,14),(6,13),(6,12),(6,11),(6,10),(6,9),
 (5,8),(4,8),(3,8),(2,8),(1,8),(0,8),
 (0,7),
 (0,6),
]

START = [1, 14, 27, 40]
HOME = [
 [(1,7),(2,7),(3,7),(4,7),(5,7)],
 [(7,1),(7,2),(7,3),(7,4),(7,5)],
 [(13,7),(12,7),(11,7),(10,7),(9,7)],
 [(7,13),(7,12),(7,11),(7,10),(7,9)],
]
SAFE = [1, 14, 27, 40, 8, 21, 34, 47]
COLORS = [(214,70,70),(78,190,96),(232,196,74),(74,132,226)]
NAMES = ["Red", "Green", "Yellow", "Blue"]
BASE_UNITS = [
 [(2,2),(4,2),(2,4),(4,4)],
 [(11,2),(13,2),(11,4),(13,4)],
 [(11,11),(13,11),(11,13),(13,13)],
 [(2,11),(4,11),(2,13),(4,13)],
]

state = "menu"
num_players = 4
current = 0
dice = 0
rolled = False
six_count = 0
TYPES = [True, True, True, True]
MSG = ""
SCHED_T = 0.0
SCHED_ACTION = ""
PROG = [[-1,-1,-1,-1],[-1,-1,-1,-1],[-1,-1,-1,-1],[-1,-1,-1,-1]]
DICE_ROLL_T = 0.0
DICE_ROLL_NEXT = 0.0
ANIMS = []


def _o(n):
    return world.find(n)

def _tok(p, i):
    return world.find("TK_%d_%d" % (p, i))

def _btn(name):
    return world.find(name)

def _in_rect(o, x, y):
    if o is None or not o.visible:
        return False
    return o.x <= x <= o.x + o.width and o.y <= y <= o.y + o.height


def on_start():
    global state
    state = "menu"
    _reset_progress()
    _set_ui_state()
    refresh_positions()
    update_ui()


def _reset_progress():
    p = 0
    while p < 4:
        i = 0
        while i < 4:
            PROG[p][i] = -1
            i += 1
        p += 1


def _set_ui_state():
    playing = state != "menu"
    _o("TitleLbl").visible = True
    _o("SubtitleLbl").visible = (state == "menu")
    _o("SoloBtn").visible = (state == "menu")
    _o("P2Btn").visible = (state == "menu")
    _o("P3Btn").visible = (state == "menu")
    _o("P4Btn").visible = (state == "menu")
    _o("TurnLbl").visible = playing
    _o("Dice").visible = playing
    _o("DiceLbl").visible = playing
    _o("DiceHint").visible = playing
    _o("MsgLbl").visible = playing
    _o("BoardLbl").visible = playing
    _o("NewGameBtn").visible = playing
    _o("RulesLbl").visible = True


def start_game(mode, n):
    global state, num_players, current, dice, rolled, six_count, MSG
    state = "playing"
    num_players = n
    current = 0
    dice = 0
    rolled = False
    six_count = 0
    _reset_progress()
    if mode == "solo":
        TYPES[0] = True
        TYPES[1] = False
        TYPES[2] = False
        TYPES[3] = False
        MSG = "Solo: you are Red vs 3 CPUs."
    else:
        TYPES[0] = True
        TYPES[1] = True
        TYPES[2] = True
        TYPES[3] = True
        MSG = "Pass the device around - %d players." % n
    _set_ui_state()
    refresh_positions()
    _begin_turn()
    update_ui()


def _begin_turn():
    global rolled, dice, six_count, MSG
    rolled = False
    dice = 0
    six_count = 0
    if TYPES[current]:
        MSG = "%s's turn - roll!" % NAMES[current]
    else:
        MSG = "%s (CPU) is thinking..." % NAMES[current]
        schedule(0.6, "roll")
    update_ui()


def schedule(t, action):
    global SCHED_T, SCHED_ACTION
    SCHED_T = t
    SCHED_ACTION = action


def legal_moves(p, d):
    out = []
    i = 0
    while i < 4:
        pr = PROG[p][i]
        if pr == 57:
            i += 1
            continue
        if pr == -1:
            if d == 6:
                out.append(i)
        else:
            if pr + d <= 57:
                out.append(i)
        i += 1
    return out


def roll():
    global dice, rolled, MSG
    if state != "playing" or rolled:
        return
    if game.has("ludo_force_dice"):
        dice = int(game.get("ludo_force_dice"))
    else:
        dice = random.randint(1, 6)
    rolled = True
    _start_dice_roll()
    legal = legal_moves(current, dice)
    update_highlights()
    update_ui()
    if len(legal) == 0:
        MSG = "%s rolled %d - no moves." % (NAMES[current], dice)
        update_ui()
        schedule(0.7, "pass")
        return
    if TYPES[current]:
        MSG = "%s rolled %d - click a glowing token." % (NAMES[current], dice)
        update_ui()
    else:
        MSG = "%s rolled %d." % (NAMES[current], dice)
        update_ui()
        schedule(0.6, "ai")


def _pass():
    global current, rolled, dice, six_count
    rolled = False
    dice = 0
    six_count = 0
    current = (current + 1) % num_players
    _begin_turn()


def ai_move():
    legal = legal_moves(current, dice)
    if len(legal) == 0:
        _pass()
        return
    best = legal[0]
    best_score = -1.0e9
    n = 0
    while n < len(legal):
        i = legal[n]
        sc = _move_score(current, i, dice)
        if sc > best_score:
            best_score = sc
            best = i
        n += 1
    do_move(best)


def _move_score(p, i, d):
    pr = PROG[p][i]
    sc = random.random() * 4.0
    if pr == -1:
        return 55.0 + sc
    tp = pr + d
    if tp == 57:
        return 900.0 + sc
    if tp >= 52:
        return 160.0 + (tp - 52) * 6.0 + sc
    ring = (START[p] + tp) % 52
    if ring in SAFE:
        sc += 30.0
    op = 0
    while op < 4:
        if op != p:
            j = 0
            while j < 4:
                if 0 <= PROG[op][j] < 52 and (START[op] + PROG[op][j]) % 52 == ring:
                    if ring not in SAFE:
                        sc += 480.0
                j += 1
        op += 1
    return sc + tp * 0.6


def _ring_coords(p, prog):
    c, r = PATH[(START[p] + prog) % 52]
    return c, r


def _capture_at(p, ring_index):
    taken = []
    op = 0
    while op < 4:
        if op != p:
            j = 0
            while j < 4:
                q = PROG[op][j]
                if 0 <= q < 52 and (START[op] + q) % 52 == ring_index:
                    PROG[op][j] = -1
                    taken.append((op, j))
                j += 1
        op += 1
    return taken


def do_move(i):
    global rolled, dice, six_count, MSG, state
    if not rolled:
        return
    p = current
    d = dice
    pr = PROG[p][i]
    if pr == -1:
        PROG[p][i] = 0
    else:
        PROG[p][i] = pr + d
    finished = PROG[p][i] == 57
    captured = []
    if 0 <= PROG[p][i] < 52:
        ring = (START[p] + PROG[p][i]) % 52
        if ring not in SAFE:
            captured = _capture_at(p, ring)
    _animate_move(p, i, pr, PROG[p][i])
    _n = 0
    while _n < len(captured):
        _animate_capture(captured[_n][0], captured[_n][1])
        _n += 1
    refresh_positions()

    extra = False
    if d == 6:
        six_count += 1
        extra = True
    else:
        six_count = 0
    if len(captured) > 0:
        extra = True
    if finished:
        extra = True

    parts = ["%s rolled %d." % (NAMES[p], d)]
    if len(captured) > 0:
        parts.append("Captured %d token(s)!" % len(captured))
    if finished:
        parts.append("A token reached home!")
    MSG = "  ".join(parts)

    if _won(p):
        state = "over"
        MSG = "%s wins the game!" % NAMES[p]
        rolled = False
        dice = 0
        update_highlights()
        update_ui()
        return

    if extra and six_count >= 3:
        MSG += "  Three sixes - turn forfeited."
        extra = False

    rolled = False
    dice = 0
    update_highlights()
    update_ui()

    if extra:
        if not TYPES[current]:
            schedule(0.6, "roll")
    else:
        _advance_turn()


def _advance_turn():
    global current, six_count
    six_count = 0
    current = (current + 1) % num_players
    _begin_turn()


def _won(p):
    i = 0
    while i < 4:
        if PROG[p][i] != 57:
            return False
        i += 1
    return True


def _home_count(p):
    n = 0
    i = 0
    while i < 4:
        if PROG[p][i] == 57:
            n += 1
        i += 1
    return n


def _cell_center(c, r):
    return BX + (c + 0.5) * CELL, BY + (r + 0.5) * CELL


def _finish_pt(p, i):
    off = (i - 1.5) * 0.28
    if p == 0:
        return BX + 7.0 * CELL, BY + (7.5 + off) * CELL
    if p == 1:
        return BX + (7.5 + off) * CELL, BY + 7.0 * CELL
    if p == 2:
        return BX + 8.0 * CELL, BY + (7.5 + off) * CELL
    return BX + (7.5 + off) * CELL, BY + 8.0 * CELL


def _base_pt(p, i):
    u = BASE_UNITS[p][i]
    return BX + u[0] * CELL, BY + u[1] * CELL


def _anim_on():
    return bool(game.get("ludo_anim", 1))


def _start_dice_roll():
    global DICE_ROLL_T, DICE_ROLL_NEXT
    if not _anim_on():
        return
    DICE_ROLL_T = 0.9
    DICE_ROLL_NEXT = 0.0


def _enqueue_anim(name, pts):
    if not _anim_on():
        return
    k = 0
    while k < len(ANIMS):
        if ANIMS[k]["name"] == name:
            ANIMS.pop(k)
        else:
            k += 1
    if len(pts) == 0:
        return
    o = world.find(name)
    if o is None:
        return
    cx = o.x + o.width / 2
    cy = o.y + o.height / 2
    ANIMS.append({"name": name, "from": (cx, cy), "pts": pts, "i": 0, "t": 0.0, "dur": 0.21})


def _animate_move(p, i, old, new):
    pts = []
    if old == -1:
        cc = PATH[(START[p] + 0) % 52]
        pts.append(_cell_center(cc[0], cc[1]))
    else:
        q = old + 1
        while q <= new:
            if q < 52:
                cc = PATH[(START[p] + q) % 52]
                pts.append(_cell_center(cc[0], cc[1]))
            elif q < 57:
                cc = HOME[p][q - 52]
                pts.append(_cell_center(cc[0], cc[1]))
            else:
                pts.append(_finish_pt(p, i))
            q += 1
    _enqueue_anim("TK_%d_%d" % (p, i), pts)


def _animate_capture(op, oj):
    _enqueue_anim("TK_%d_%d" % (op, oj), [_base_pt(op, oj)])


def refresh_positions():
    groups = {}
    skip = {}
    for a in ANIMS:
        skip[a["name"]] = True
    p = 0
    while p < 4:
        i = 0
        while i < 4:
            o = world.find("TK_%d_%d" % (p, i))
            if o:
                if state == "menu":
                    o.visible = False
                else:
                    o.visible = p < num_players
                if o.name in skip:
                    i += 1
                    continue
                pr = PROG[p][i]
                if pr == -1:
                    cx, cy = _base_pt(p, i)
                elif pr < 52:
                    cc = PATH[(START[p] + pr) % 52]
                    cx, cy = _cell_center(cc[0], cc[1])
                elif pr < 57:
                    cc = HOME[p][pr - 52]
                    cx, cy = _cell_center(cc[0], cc[1])
                else:
                    cx, cy = _finish_pt(p, i)
                key = (round(cx), round(cy))
                lst = groups.get(key)
                if lst is None:
                    lst = []
                    groups[key] = lst
                lst.append((o, cx, cy))
            i += 1
        p += 1
    for key in groups:
        lst = groups[key]
        k = 0
        cnt = len(lst)
        while k < cnt:
            o, cx, cy = lst[k]
            ox = 0.0
            oy = 0.0
            if cnt > 1:
                ang = TAU * k / cnt
                ox = math.cos(ang) * o.width * 0.32
                oy = math.sin(ang) * o.height * 0.32
            o.x = cx - o.width / 2 + ox
            o.y = cy - o.height / 2 + oy
            k += 1


def _lighten(c):
    return (min(255, c[0] + 95), min(255, c[1] + 95), min(255, c[2] + 95))


def update_highlights():
    legal = []
    if state == "playing" and rolled:
        legal = legal_moves(current, dice)
    p = 0
    while p < 4:
        i = 0
        while i < 4:
            o = world.find("TK_%d_%d" % (p, i))
            if o:
                if p == current and i in legal:
                    o.color = _lighten(COLORS[p])
                else:
                    o.color = COLORS[p]
            i += 1
        p += 1


def update_ui():
    if state == "playing":
        lbl = " (CPU)" if not TYPES[current] else ""
        _o("TurnLbl").text = "%s%s" % (NAMES[current], lbl)
        if DICE_ROLL_T <= 0.0:
            _o("DiceLbl").text = str(dice) if dice else "-"
        _o("MsgLbl").text = MSG
        _o("BoardLbl").text = "Home  R%d G%d Y%d B%d" % (
            _home_count(0), _home_count(1), _home_count(2), _home_count(3))
    elif state == "over":
        _o("MsgLbl").text = MSG
        _o("TurnLbl").text = "GAME OVER"


def _update_anims(dt):
    global DICE_ROLL_T, DICE_ROLL_NEXT
    if DICE_ROLL_T > 0.0:
        DICE_ROLL_T -= dt
        DICE_ROLL_NEXT -= dt
        if DICE_ROLL_NEXT <= 0.0:
            DICE_ROLL_NEXT = 0.09
            lbl = _o("DiceLbl")
            if lbl:
                lbl.text = str(random.randint(1, 6))
            dd = _o("Dice")
            if dd:
                if int(DICE_ROLL_T * 25) % 2 == 0:
                    dd.color = (214, 214, 226)
                else:
                    dd.color = (245, 245, 245)
        if DICE_ROLL_T <= 0.0:
            lbl = _o("DiceLbl")
            if lbl:
                lbl.text = str(dice) if dice else "-"
            dd = _o("Dice")
            if dd:
                dd.color = (245, 245, 245)
    n = 0
    while n < len(ANIMS):
        a = ANIMS[n]
        a["t"] += dt
        dur = a["dur"]
        if a["t"] >= dur:
            a["t"] -= dur
            a["i"] += 1
        if a["i"] >= len(a["pts"]):
            ANIMS.pop(n)
            continue
        if a["i"] == 0:
            p0 = a["from"]
        else:
            p0 = a["pts"][a["i"] - 1]
        p1 = a["pts"][a["i"]]
        frac = a["t"] / dur
        if frac > 1.0:
            frac = 1.0
        cx = p0[0] + (p1[0] - p0[0]) * frac
        cy = p0[1] + (p1[1] - p0[1]) * frac
        hop = -6.0 * math.sin(math.pi * frac)
        o = world.find(a["name"])
        if o:
            o.x = cx - o.width / 2
            o.y = cy - o.height / 2 + hop
        n += 1


def on_update(dt):
    global SCHED_T, SCHED_ACTION
    if SCHED_T > 0.0:
        SCHED_T -= dt
        if SCHED_T <= 0.0:
            a = SCHED_ACTION
            SCHED_ACTION = ""
            if a == "roll":
                roll()
            elif a == "ai":
                ai_move()
            elif a == "pass":
                _pass()
    _update_anims(dt)
    refresh_positions()


def on_keydown(key):
    if key == "space" or key == "return" or key == "enter" or key == "kp_enter":
        if state == "playing" and TYPES[current] and not rolled:
            roll()
        elif state == "over":
            _to_menu()


def on_global_click(button, x, y):
    global SCHED_T, SCHED_ACTION
    if button != 1:
        return
    if state == "menu":
        if _in_rect(_btn("SoloBtn"), x, y):
            start_game("solo", 4)
        elif _in_rect(_btn("P2Btn"), x, y):
            start_game("multi", 2)
        elif _in_rect(_btn("P3Btn"), x, y):
            start_game("multi", 3)
        elif _in_rect(_btn("P4Btn"), x, y):
            start_game("multi", 4)
        return
    if state == "over":
        if _in_rect(_btn("NewGameBtn"), x, y):
            _to_menu()
        return
    if state == "playing":
        if _in_rect(_btn("NewGameBtn"), x, y):
            _to_menu()
            return
        if not TYPES[current]:
            return
        if not rolled:
            if _in_rect(_btn("Dice"), x, y):
                roll()
            return
        legal = legal_moves(current, dice)
        n = 0
        while n < len(legal):
            i = legal[n]
            o = world.find("TK_%d_%d" % (current, i))
            if o:
                cx = o.x + o.width / 2
                cy = o.y + o.height / 2
                if abs(x - cx) <= o.width / 2 + 8 and abs(y - cy) <= o.height / 2 + 8:
                    do_move(i)
                    return
            n += 1
        if _in_rect(_btn("NewGameBtn"), x, y):
            _to_menu()


def _to_menu():
    global state, MSG, rolled, dice
    state = "menu"
    rolled = False
    dice = 0
    MSG = ""
    _reset_progress()
    update_highlights()
    _set_ui_state()
    refresh_positions()
    update_ui()
'''


# ─────────────────────────────────────────────────────────────────────────────
# Builder helpers
# ─────────────────────────────────────────────────────────────────────────────

def add_part(world, name, x, y, w, h, color, shape="rectangle", z=0, visible=True):
    p = Part(name=name, x=x, y=y, width=w, height=h)
    p.color = color
    p.shape = shape
    p.z_index = z
    p.visible = visible
    p.collidable = False
    world.objects.append(p)
    return p


def build_world():
    world = World()
    world.gravity = 0.0
    cam = world.objects[0]
    cam.follow_target = ""
    cam.x = 0
    cam.y = 0

    # ── backdrop + side panel ──────────────────────────────────────────────
    add_part(world, "BoardBG", BX - 10, BY - 8, BOARD + 20, BOARD + 16,
             (32, 32, 42), z=-4)
    add_part(world, "PanelBG", BX + BOARD, BY, GAME_WIDTH - (BX + BOARD), BOARD,
             (22, 22, 30), z=-4)

    # ── 4 home bases (yards) ───────────────────────────────────────────────
    for p, (oc, or_) in enumerate(BASE_ORIGIN):
        add_part(world, "Base_%d" % p, BX + oc * CELL, BY + or_ * CELL,
                 6 * CELL, 6 * CELL, COLORS[p], z=-2)
        add_part(world, "BaseIn_%d" % p, BX + (oc + 1) * CELL, BY + (or_ + 1) * CELL,
                 4 * CELL, 4 * CELL, (243, 243, 238), z=-1)

    # ── track cells ────────────────────────────────────────────────────────
    for idx, (c, r) in enumerate(PATH):
        if idx in START_INDEX:
            col = COLORS[START_INDEX.index(idx)]
            color = tuple(min(255, int(v * 0.55 + 255 * 0.45)) for v in col)
        elif idx in SAFE_INDEX:
            color = (206, 214, 232)
        else:
            color = (243, 243, 238)
        add_part(world, "Track_%02d" % idx,
                 BX + c * CELL + 1, BY + r * CELL + 1, CELL - 2, CELL - 2,
                 color, z=0)

    # ── home columns ───────────────────────────────────────────────────────
    for p in range(4):
        for k, (c, r) in enumerate(HOME_COL[p]):
            add_part(world, "Home_%d_%d" % (p, k),
                     BX + c * CELL + 1, BY + r * CELL + 1, CELL - 2, CELL - 2,
                     COLORS[p], z=0)

    # ── centre pinwheel ────────────────────────────────────────────────────
    half = 1.5 * CELL
    cxs = BX + 6 * CELL
    cys = BY + 6 * CELL
    add_part(world, "CenterTL", cxs, cys, half, half, COLORS[1], z=1)
    add_part(world, "CenterTR", cxs + half, cys, half, half, COLORS[2], z=1)
    add_part(world, "CenterBL", cxs, cys + half, half, half, COLORS[0], z=1)
    add_part(world, "CenterBR", cxs + half, cys + half, half, half, COLORS[3], z=1)

    # ── tokens (4 per player) ──────────────────────────────────────────────
    tok = CELL * 0.72
    for p in range(4):
        for i in range(4):
            u = [(2, 2), (4, 2), (2, 4), (4, 4)][i]
            oc, or_ = BASE_ORIGIN[p]
            cx = BX + (oc + u[0]) * CELL
            cy = BY + (or_ + u[1]) * CELL
            add_part(world, "TK_%d_%d" % (p, i), cx - tok / 2, cy - tok / 2,
                     tok, tok, COLORS[p], shape="circle", z=12, visible=False)

    # ── dice + right-panel UI ──────────────────────────────────────────────
    px = BX + BOARD
    pw = GAME_WIDTH - px
    add_part(world, "Dice", px + 80, BY + 150, 64, 64, (245, 245, 245), z=6)
    add_part(world, "DiceDot", px + 80, BY + 150, 64, 64, (200, 200, 210), z=5)

    def label(name, x, y, w, h, text, size=14, color=(230, 230, 238),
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

    label("TitleLbl", px + 10, BY + 8, pw - 20, 52, "LUDO", 44, (250, 214, 120))
    label("SubtitleLbl", px + 10, BY + 64, pw - 20, 18, "choose a mode", 13,
          (160, 160, 175))

    menu_y = BY + 96
    label("SoloBtn", px + 16, menu_y, pw - 32, 42, "Solo: You vs 3 CPU",
          17, (255, 255, 255), bg=(72, 132, 210), alpha=235)
    label("P2Btn", px + 16, menu_y + 54, pw - 32, 42, "2 Players",
          17, (255, 255, 255), bg=(78, 172, 96), alpha=235)
    label("P3Btn", px + 16, menu_y + 108, pw - 32, 42, "3 Players",
          17, (255, 255, 255), bg=(200, 150, 60), alpha=235)
    label("P4Btn", px + 16, menu_y + 162, pw - 32, 42, "4 Players",
          17, (255, 255, 255), bg=(190, 90, 90), alpha=235)

    label("TurnLbl", px + 10, BY + 96, pw - 20, 30, "", 22, (250, 240, 210),
          visible=False)
    label("DiceLbl", px + 10, BY + 150, pw - 20, 64, "-", 40, (40, 40, 50),
          visible=False)
    label("DiceHint", px + 10, BY + 222, pw - 20, 18,
          "click dice or press SPACE", 12, (150, 150, 165), visible=False)
    label("MsgLbl", px + 10, BY + 250, pw - 20, 76, "", 15, (235, 235, 240),
          visible=False, wrap=True)
    label("BoardLbl", px + 10, BY + 330, pw - 20, 22, "Home  R0 G0 Y0 B0", 15,
          (210, 210, 220), visible=False)
    label("NewGameBtn", px + 38, BY + 366, pw - 76, 36, "New Game", 15,
          (255, 255, 255), bg=(90, 90, 105), alpha=235, visible=False)
    label("RulesLbl", px + 12, BY + 418, pw - 24, 140,
          "Roll a 6 to move a token out of its yard. Land on an "
          "opponent to send it home. Shaded cells are safe. First to "
          "get all 4 tokens home wins. A 6, a capture, or reaching "
          "home earns another roll.", 12, (150, 150, 168), align="left",
          wrap=True)

    # ── world script ───────────────────────────────────────────────────────
    ws = world.add_world_script(name="Ludo")
    ws.script = LUDO_SCRIPT

    world.gravity = 0.0
    return world


def main():
    os.makedirs("projects", exist_ok=True)
    world = build_world()
    out = os.path.join("projects", "Ludo.json")
    world.save(out)
    print("Saved project -> %s" % out)
    print("  %d objects, %d world script(s)" % (len(world.objects),
                                                len(world.world_scripts)))
    print("Play it:  python launcher.py   (click the Ludo card)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
