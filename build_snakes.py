"""
build_snakes.py - Builds "Snakes and Ladders" as a Launcher project.

Run from the project root:
    python build_snakes.py

Constructs a classic 10x10 board (1..100, boustrophedon, 100 at top-left) out
of Part objects and attaches one World Script that runs the whole game: a Solo
mode (You vs 1 CPU) and a 2-Player hot-seat mode. Roll with the mouse (click
the dice) or the Space/Enter key; the token then hops cell by cell, slides down
snakes and climbs ladders, and must land EXACTLY on 100 to win.

Saved to projects/Snakes and Ladders.json in exactly the format the
Studio/Launcher use.
"""

import os
import sys

from objects import Part
from ui_objects import UILabel
from world import World

CELL = 56
BOARD = CELL * 10         # 560
BX = 24                   # board left
BY = 34                   # board top

PX = 600                  # side panel left
PW = 1020 - PX            # side panel width

GAME_WIDTH = 1020
GAME_HEIGHT = 628

# ── snakes (head -> tail, DOWN) and ladders (foot -> top, UP) ────────────────
SNAKES = {16: 6, 47: 26, 49: 11, 56: 53, 62: 19,
          64: 60, 87: 24, 93: 73, 95: 75, 98: 78}
LADDERS = {1: 38, 4: 14, 9: 31, 21: 42, 28: 84,
           36: 44, 51: 67, 71: 91, 80: 100}

SNAKE_TAILS = set(SNAKES.values())
LADDER_TOPS = set(LADDERS.values())

COLORS = [
    (74, 132, 226),     # player 0 (blue)
    (232, 140, 60),     # player 1 (orange)
]

RULES = ("Roll the dice (click it or press SPACE) and move along 1-100. "
         "Land on a red snake head (S) to slide down; land on a green "
         "ladder foot (L) to climb up. You must land EXACTLY on 100 to "
         "win - a roll that would pass 100 leaves your token where it "
         "is. First token on 100 wins!")


def cell_rc(n):
    """Board cell n -> (col, screen_row). Row 0 is drawn at the bottom so
    cell 1 starts bottom-left and cell 100 ends top-left."""
    r = (n - 1) // 10
    w = (n - 1) % 10
    c = w if r % 2 == 0 else 9 - w
    return c, 9 - r


def cell_color(n, c, r):
    if n in SNAKES:
        return (214, 70, 70)          # snake head
    if n in LADDERS:
        return (66, 160, 90)          # ladder foot
    if n == 100:
        return (250, 214, 120)        # goal
    if n in SNAKE_TAILS:
        return (240, 176, 176)        # snake tail
    if n in LADDER_TOPS:
        return (176, 222, 186)        # ladder top
    if (c + r) % 2 == 0:
        return (238, 238, 232)
    return (214, 220, 232)


SNAKES_SCRIPT = r'''
CELL = 56.0
BX = 24.0
BY = 34.0
TAU = 6.2831853

SNAKES = {16:6, 47:26, 49:11, 56:53, 62:19, 64:60, 87:24, 93:73, 95:75, 98:78}
LADDERS = {1:38, 4:14, 9:31, 21:42, 28:84, 36:44, 51:67, 71:91, 80:100}

state = "menu"
mode = "solo"
TYPES = [True, False]
current = 0
dice = 0
rolled = False
phase = ""
PROG = [0, 0]
MSG = ""
SCHED_T = 0.0
SCHED_ACTION = ""
DICE_ROLL_T = 0.0
DICE_ROLL_NEXT = 0.0
ANIMS = []


def _o(n):
    return world.find(n)

def _pname(i):
    if mode == "solo":
        if i == 0:
            return "You"
        return "CPU"
    return "Player %d" % (i + 1)

def _in_rect(o, x, y):
    if o is None or not o.visible:
        return False
    return o.x <= x <= o.x + o.width and o.y <= y <= o.y + o.height

def _anim_on():
    return int(game.get("snakes_anim", 1)) != 0

def cell_rc(n):
    r = (n - 1) // 10
    w = (n - 1) % 10
    c = w if r % 2 == 0 else 9 - w
    return c, 9 - r

def cell_center(n):
    c, r = cell_rc(n)
    return BX + (c + 0.5) * CELL, BY + (r + 0.5) * CELL

def _pos(prog):
    if prog <= 0:
        return cell_center(1)
    return cell_center(prog)

def schedule(t, action):
    global SCHED_T, SCHED_ACTION
    SCHED_T = t
    SCHED_ACTION = action


def on_start():
    global state, MSG
    state = "menu"
    MSG = ""
    _reset()
    _set_ui_state()
    refresh_positions()
    update_ui()


def _reset():
    global current, dice, rolled, phase, MSG
    global SCHED_T, SCHED_ACTION, DICE_ROLL_T, DICE_ROLL_NEXT
    PROG[0] = 0
    PROG[1] = 0
    current = 0
    dice = 0
    rolled = False
    phase = ""
    MSG = ""
    SCHED_T = 0.0
    SCHED_ACTION = ""
    DICE_ROLL_T = 0.0
    DICE_ROLL_NEXT = 0.0
    del ANIMS[:]


def _set_ui_state():
    playing = state != "menu"
    _o("TitleLbl").visible = True
    _o("SubtitleLbl").visible = (state == "menu")
    _o("SoloBtn").visible = (state == "menu")
    _o("P2Btn").visible = (state == "menu")
    _o("TurnLbl").visible = playing
    _o("Dice").visible = playing
    _o("DiceLbl").visible = playing
    _o("DiceHint").visible = playing
    _o("PosLbl").visible = playing
    _o("MsgLbl").visible = playing
    _o("NewGameBtn").visible = playing
    _o("RulesLbl").visible = True


def start_game(m):
    global state, mode, TYPES
    state = "playing"
    mode = m
    if m == "solo":
        TYPES = [True, False]
    else:
        TYPES = [True, True]
    _reset()
    _set_ui_state()
    refresh_positions()
    _begin_turn()
    update_ui()


def _begin_turn():
    global MSG, phase, rolled, dice
    phase = ""
    rolled = False
    dice = 0
    if TYPES[current]:
        if _pname(current) == "You":
            MSG = "Your turn - click the dice or press SPACE."
        else:
            MSG = "%s's turn - click the dice or press SPACE." % _pname(current)
    else:
        MSG = "%s is thinking..." % _pname(current)
        schedule(0.7, "roll")
    update_ui()


def roll():
    global dice, rolled, phase, MSG, DICE_ROLL_T, DICE_ROLL_NEXT
    if state != "playing" or phase != "":
        return
    if game.has("snakes_force_dice"):
        dice = int(game.get("snakes_force_dice"))
    else:
        dice = random.randint(1, 6)
    rolled = True
    if _anim_on():
        phase = "rolling"
        DICE_ROLL_T = 0.9
        DICE_ROLL_NEXT = 0.0
        lbl = _o("DiceLbl")
        if lbl:
            lbl.text = str(random.randint(1, 6))
        MSG = "%s rolls the dice..." % _pname(current)
        update_ui()
    else:
        lbl = _o("DiceLbl")
        if lbl:
            lbl.text = str(dice)
        do_move()


def do_move():
    global dice, rolled, phase, MSG, state
    if state != "playing" or not rolled:
        return
    p = current
    d = dice
    old = PROG[p]
    target = old + d
    rolled = False
    if target > 100:
        MSG = "Rolled %d - you need exactly %d to finish. Token stays put!" % (
            d, 100 - old)
        phase = "passing"
        update_ui()
        schedule(1.4, "pass")
        return
    pts = []
    n = old + 1
    while n <= target:
        pts.append(cell_center(n))
        n += 1
    _enqueue_anim("Tok_%d" % p, pts, 0.16)
    PROG[p] = target
    final = target
    if target in SNAKES:
        final = SNAKES[target]
    elif target in LADDERS:
        final = LADDERS[target]
    if final != target:
        PROG[p] = final
        dist = abs(final - target)
        dur = 0.1 * dist
        if dur < 0.4:
            dur = 0.4
        if dur > 1.0:
            dur = 1.0
        _enqueue_anim("Tok_%d" % p, [cell_center(final)], dur)
        if final > target:
            MSG = "LADDER! %d climbs up to %d." % (target, final)
        else:
            MSG = "Snake! %d slides down to %d." % (target, final)
    else:
        MSG = "%s rolled %d and reached %d." % (_pname(p), d, target)
    refresh_positions()
    if PROG[p] == 100:
        state = "over"
        phase = ""
        MSG = "Game over - %s landed exactly on 100!" % _pname(p)
        update_ui()
        return
    if _anim_on() and len(ANIMS) > 0:
        phase = "moving"
    else:
        phase = ""
        _finish_turn()
    update_ui()


def _finish_turn():
    global current, phase, rolled, dice
    phase = ""
    rolled = False
    dice = 0
    current = (current + 1) % 2
    _begin_turn()


def _enqueue_anim(name, pts, dur):
    if not _anim_on():
        return
    if len(pts) == 0:
        return
    o = world.find(name)
    if o is None:
        return
    cx = o.x + o.width / 2
    cy = o.y + o.height / 2
    ANIMS.append({"name": name, "from": (cx, cy), "pts": pts,
                  "i": 0, "t": 0.0, "dur": dur})


def refresh_positions():
    groups = {}
    skip = {}
    for a in ANIMS:
        skip[a["name"]] = True
    p = 0
    while p < 2:
        o = world.find("Tok_%d" % p)
        if o:
            o.visible = (state != "menu")
            if o.name not in skip:
                cx, cy = _pos(PROG[p])
                key = (round(cx), round(cy))
                lst = groups.get(key)
                if lst is None:
                    lst = []
                    groups[key] = lst
                lst.append((o, cx, cy))
        p += 1
    for key in groups:
        lst = groups[key]
        k = 0
        cnt = len(lst)
        while k < cnt:
            o, cx, cy = lst[k]
            ox = 0.0
            if cnt > 1:
                ox = 10.0 if k == 0 else -10.0
            o.x = cx - o.width / 2 + ox
            o.y = cy - o.height / 2
            k += 1


def update_ui():
    pos = "%s: %d    %s: %d" % (_pname(0), PROG[0], _pname(1), PROG[1])
    if state == "playing":
        _o("TurnLbl").text = _pname(current)
        if phase != "rolling":
            _o("DiceLbl").text = str(dice) if dice else "-"
        _o("MsgLbl").text = MSG
        _o("PosLbl").text = pos
    elif state == "over":
        _o("TurnLbl").text = "GAME OVER"
        _o("MsgLbl").text = MSG
        _o("PosLbl").text = pos
    else:
        _o("MsgLbl").text = ""


def _update_anims(dt):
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
    global SCHED_T, SCHED_ACTION, phase, DICE_ROLL_T, DICE_ROLL_NEXT
    if SCHED_T > 0.0:
        SCHED_T -= dt
        if SCHED_T <= 0.0:
            a = SCHED_ACTION
            SCHED_ACTION = ""
            if a == "roll":
                roll()
            elif a == "pass":
                _finish_turn()
    if phase == "rolling" and DICE_ROLL_T > 0.0:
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
                lbl.text = str(dice)
            dd = _o("Dice")
            if dd:
                dd.color = (245, 245, 245)
            phase = ""
            do_move()
    _update_anims(dt)
    if phase == "moving" and len(ANIMS) == 0:
        phase = ""
        _finish_turn()
    refresh_positions()


def on_keydown(key):
    if key == "space" or key == "return" or key == "enter" or key == "kp_enter":
        if state == "playing" and TYPES[current] and phase == "":
            roll()
        elif state == "over":
            _to_menu()


def on_global_click(button, x, y):
    if button != 1:
        return
    if state == "menu":
        if _in_rect(_o("SoloBtn"), x, y):
            start_game("solo")
        elif _in_rect(_o("P2Btn"), x, y):
            start_game("multi")
        return
    if _in_rect(_o("NewGameBtn"), x, y):
        _to_menu()
        return
    if state != "playing":
        return
    if not TYPES[current]:
        return
    if phase == "" and not rolled:
        if _in_rect(_o("Dice"), x, y):
            roll()


def _to_menu():
    global state, MSG
    state = "menu"
    MSG = ""
    _reset()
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
    add_part(world, "PanelBG", PX, 0, PW, GAME_HEIGHT, (22, 22, 30), z=-4)

    # ── 100 board cells + number labels + S/L markers ──────────────────────
    for n in range(1, 101):
        c, r = cell_rc(n)
        x0 = BX + c * CELL
        y0 = BY + r * CELL
        add_part(world, "Cell_%03d" % n, x0 + 1, y0 + 1, CELL - 2, CELL - 2,
                 cell_color(n, c, r), z=0)
        if n in SNAKES or n in LADDERS or n == 100:
            num_col = (255, 255, 255) if n != 100 else (70, 50, 10)
        else:
            num_col = (70, 70, 80)
        lb = UILabel(name="Num_%03d" % n, x=x0 + 3, y=y0 + 2, width=34, height=13)
        lb.text = str(n)
        lb.font_size = 10
        lb.text_color = num_col
        lb.align = "left"
        lb.bg_color = (0, 0, 0)
        lb.alpha = 0
        world.objects.append(lb)
        if n in SNAKES:
            mk = UILabel(name="Mark_%03d" % n, x=x0 + 16, y=y0 + 18,
                         width=24, height=24)
            mk.text = "S"
            mk.font_size = 15
            mk.text_color = (255, 255, 255)
            mk.align = "center"
            mk.bg_color = (0, 0, 0)
            mk.alpha = 0
            world.objects.append(mk)
        elif n in LADDERS:
            mk = UILabel(name="Mark_%03d" % n, x=x0 + 16, y=y0 + 18,
                         width=24, height=24)
            mk.text = "L"
            mk.font_size = 15
            mk.text_color = (255, 255, 255)
            mk.align = "center"
            mk.bg_color = (0, 0, 0)
            mk.alpha = 0
            world.objects.append(mk)

    # ── tokens (both start on cell 1) ──────────────────────────────────────
    tok = CELL * 0.6
    sx = BX + 0.5 * CELL
    sy = BY + 9.5 * CELL
    for p in range(2):
        add_part(world, "Tok_%d" % p, sx - tok / 2, sy - tok / 2,
                 tok, tok, COLORS[p], shape="circle", z=12, visible=False)

    # ── dice + right-panel UI ──────────────────────────────────────────────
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
        else:
            lb.bg_color = (0, 0, 0)
            lb.alpha = 0
        world.objects.append(lb)
        return lb

    add_part(world, "Dice", PX + 24, 142, 72, 72, (245, 245, 245), z=6,
             visible=False)

    label("TitleLbl", PX + 10, 8, PW - 20, 48, "SNAKES & LADDERS", 30,
          (150, 226, 140))
    label("SubtitleLbl", PX + 10, 60, PW - 20, 18, "choose a mode", 13,
          (160, 160, 175))
    label("SoloBtn", PX + 16, 96, PW - 32, 44, "Solo: You vs 1 CPU",
          17, (255, 255, 255), bg=(72, 132, 210), alpha=235)
    label("P2Btn", PX + 16, 150, PW - 32, 44, "2 Players (hot-seat)",
          17, (255, 255, 255), bg=(78, 172, 96), alpha=235)

    label("TurnLbl", PX + 10, 96, PW - 20, 30, "", 22, (250, 240, 210),
          visible=False)
    label("DiceLbl", PX + 24, 142, 72, 72, "-", 40, (40, 40, 50),
          visible=False)
    label("DiceHint", PX + 110, 148, PW - 134, 60,
          "click the dice or press SPACE to roll", 13, (150, 150, 165),
          align="left", wrap=True, visible=False)
    label("PosLbl", PX + 10, 228, PW - 20, 22, "", 15, (210, 210, 220),
          visible=False)
    label("MsgLbl", PX + 10, 256, PW - 20, 72, "", 15, (235, 235, 240),
          align="left", wrap=True, visible=False)
    label("NewGameBtn", PX + 10, 336, PW - 20, 36, "New Game", 15,
          (255, 255, 255), bg=(90, 90, 105), alpha=235, visible=False)
    label("RulesLbl", PX + 12, 386, PW - 24, 220, RULES, 12, (150, 150, 168),
          align="left", wrap=True)

    # ── world script ───────────────────────────────────────────────────────
    ws = world.add_world_script(name="Snakes")
    ws.script = SNAKES_SCRIPT

    world.gravity = 0.0
    return world


def main():
    os.makedirs("projects", exist_ok=True)
    world = build_world()
    out = os.path.join("projects", "Snakes and Ladders.json")
    world.save(out)
    print("Saved project -> %s" % out)
    print("  %d objects, %d world script(s)" % (len(world.objects),
                                                len(world.world_scripts)))
    print("Play it:  python launcher.py   (click the Snakes and Ladders card)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
