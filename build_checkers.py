"""
build_checkers.py - Builds "Checkers" as a Launcher project.

Run from the project root:
    python build_checkers.py

An 8x8 draughts board built from Part objects plus one World Script that runs
the whole game: Solo (you = Red, bottom, vs a CPU playing White) or two-player
hot-seat. Click one of your pieces to select it (legal destinations turn
green), then click a green square to move. Capturing is compulsory and chains
automatically. Reach the far side to become a King. Win by leaving your
opponent with no legal move.

Saved to projects/Checkers.json in exactly the format the Studio/Launcher use.
"""

import os
import sys

from objects import Part
from ui_objects import UILabel
from world import World

GAME_WIDTH = 1020
GAME_HEIGHT = 628

CELL = 66
BOARD = CELL * 8          # 528
BX = 40                   # board left
BY = 50                   # board top

CARD_X = 230
CARD_Y = 140
CARD_W = 560
CARD_H = 348

SQL = (236, 228, 206)     # light square
SQD = (150, 105, 72)      # dark square (playable)
COL_RED = (214, 70, 70)
COL_WHT = (240, 240, 240)


CHECKERS_SCRIPT = '''
state = "menu"       # menu | play | over
mode = "solo"        # solo | two
turn = 1             # 1 = Red (bottom/human), -1 = White (top)
sel = -1             # selected piece id, or -1
dest = []            # list of (nr, nc, mr, mc) legal destinations for sel
chain = False        # mid multi-jump
MSG = ""
SCHED_T = 0.0
SCHED_ACTION = ""
ANIMS = []
grid = []            # grid[r][c] = piece id or -1
pieces = []          # list of dicts, index == pid

CELL = 66
BX = 40
BY = 50
SQL = (236, 228, 206)
SQD = (150, 105, 72)
HILITE = (120, 190, 110)
COL_RED = (214, 70, 70)
COL_WHT = (240, 240, 240)

GAME_WIDTH = 1020
GAME_HEIGHT = 628
CARD_X = 230
CARD_Y = 140
CARD_W = 560
CARD_H = 348

OVER_T = 0.0
OUTCOME = ""          # win | lose | red | white
CONFETTI = []         # list of {"name": str, "vy": float}


def _o(n):
    return world.find(n)


def _in_rect(o, x, y):
    if o is None or not o.visible:
        return False
    return o.x <= x <= o.x + o.width and o.y <= y <= o.y + o.height


def _cell(r, c):
    return BX + (c + 0.5) * CELL, BY + (r + 0.5) * CELL


def _is_cpu(s):
    return mode == "solo" and s == -1


def _reset():
    global grid, pieces, turn, sel, dest, chain, MSG, OUTCOME, OVER_T
    OUTCOME = ""
    OVER_T = 0.0
    grid = []
    for r in range(8):
        row = []
        for c in range(8):
            row.append(-1)
        grid.append(row)
    pieces = []
    pid = 0
    for r in range(3):
        for c in range(8):
            if (r + c) % 2 == 1:
                pieces.append({"pid": pid, "s": -1, "r": r, "c": c,
                               "king": False, "alive": True})
                grid[r][c] = pid
                pid += 1
    for r in range(5, 8):
        for c in range(8):
            if (r + c) % 2 == 1:
                pieces.append({"pid": pid, "s": 1, "r": r, "c": c,
                               "king": False, "alive": True})
                grid[r][c] = pid
                pid += 1
    turn = 1
    sel = -1
    dest = []
    chain = False
    MSG = ""


def _all_moves(s):
    out = []
    caps = []
    for p in pieces:
        if not p["alive"] or p["s"] != s:
            continue
        r = p["r"]
        c = p["c"]
        dirs = [-1, 1] if p["king"] else ([-1] if s == 1 else [1])
        for dr in dirs:
            for dc in (-1, 1):
                nr = r + dr
                nc = c + dc
                if 0 <= nr < 8 and 0 <= nc < 8 and grid[nr][nc] == -1:
                    out.append((p["pid"], nr, nc, -1, -1))
                jr = r + 2 * dr
                jc = c + 2 * dc
                mr = r + dr
                mc = c + dc
                if (0 <= jr < 8 and 0 <= jc < 8 and grid[jr][jc] == -1
                        and grid[mr][mc] != -1
                        and pieces[grid[mr][mc]]["s"] != s):
                    caps.append((p["pid"], jr, jc, mr, mc))
    if len(caps) > 0:
        return caps
    return out


def _moves_from(pid):
    p = pieces[pid]
    s = p["s"]
    r = p["r"]
    c = p["c"]
    dirs = [-1, 1] if p["king"] else ([-1] if s == 1 else [1])
    simple = []
    caps = []
    for dr in dirs:
        for dc in (-1, 1):
            nr = r + dr
            nc = c + dc
            if 0 <= nr < 8 and 0 <= nc < 8 and grid[nr][nc] == -1:
                simple.append((nr, nc, -1, -1))
            jr = r + 2 * dr
            jc = c + 2 * dc
            mr = r + dr
            mc = c + dc
            if (0 <= jr < 8 and 0 <= jc < 8 and grid[jr][jc] == -1
                    and grid[mr][mc] != -1 and pieces[grid[mr][mc]]["s"] != s):
                caps.append((jr, jc, mr, mc))
    if len(caps) > 0:
        return caps
    return simple


def _do_move(pid, nr, nc, mr, mc):
    global sel, dest, chain
    p = pieces[pid]
    grid[p["r"]][p["c"]] = -1
    captured = False
    if mr != -1:
        v = pieces[grid[mr][mc]]
        v["alive"] = False
        v["r"] = -1
        v["c"] = -1
        grid[mr][mc] = -1
        captured = True
    p["r"] = nr
    p["c"] = nc
    grid[nr][nc] = pid
    promoted = False
    if not p["king"]:
        if (p["s"] == 1 and nr == 0) or (p["s"] == -1 and nr == 7):
            p["king"] = True
            promoted = True

    if captured:
        _animate(pid, [_cell(mr, mc), _cell(nr, nc)])
    else:
        _animate(pid, [_cell(nr, nc)])

    if captured and not promoted:
        mcaps = []
        for m in _moves_from(pid):
            if m[2] != -1:
                mcaps.append(m)
        if len(mcaps) > 0:
            sel = pid
            dest = []
            for m in mcaps:
                dest.append((m[0], m[1], m[2], m[3]))
            chain = True
            if _is_cpu(turn):
                schedule(0.5, "ai")
            refresh()
            update_ui()
            return

    sel = -1
    dest = []
    chain = False
    _end_turn()


def _end_turn():
    global turn
    turn = -turn
    if len(_all_moves(turn)) == 0:
        _game_over()
        return
    if _is_cpu(turn):
        schedule(0.5, "ai")
    refresh()
    update_ui()


def _game_over():
    global state, MSG, OUTCOME, OVER_T
    state = "over"
    OVER_T = 0.0
    if turn == 1:
        MSG = "White wins - Red has no moves!"
    else:
        MSG = "Red wins - White has no moves!"
    winner = -turn
    if mode == "solo":
        OUTCOME = "win" if winner == 1 else "lose"
    elif winner == 1:
        OUTCOME = "red"
    else:
        OUTCOME = "white"
    _stage_overlay()
    _set_ui()
    update_ui()


def _stage_overlay():
    """Reset the win/lose presentation: hide the card, replay the pop-in and
    (for a win) launch the confetti."""
    global CONFETTI
    for n in ("Card", "ResultLbl", "ResultSubLbl", "ScoreLine",
              "RematchBtn", "MenuBtn"):
        o = _o(n)
        if o:
            o.visible = False
    ov = _o("Overlay")
    if OUTCOME == "lose":
        ov.bg_color = (26, 6, 10)
    else:
        ov.bg_color = (8, 12, 24)
    ov.alpha = 0
    ov.visible = True
    CONFETTI = []
    fest = OUTCOME != "lose"
    k = 0
    while k < 48:
        o = _o("CFT_%d" % k)
        if fest:
            o.visible = True
            CONFETTI.append({"name": o.name, "vy": 60.0 + random.random() * 130.0})
        else:
            o.visible = False
        k += 1


def _score(m):
    nr = m[1]
    mr = m[3]
    sc = random.random() * 3.0
    if mr != -1:
        sc += 60.0
    if nr == 7:
        sc += 45.0
    if nr == 0:
        sc += 8.0
    return sc + nr * 1.5


def _ai():
    global sel, dest, chain
    if chain and sel != -1:
        cand = []
        for d in dest:
            cand.append((sel, d[0], d[1], d[2], d[3]))
    else:
        cand = _all_moves(turn)
    if len(cand) == 0:
        _game_over()
        return
    best = cand[0]
    best_s = -1.0e9
    for m in cand:
        sc = _score(m)
        if sc > best_s:
            best_s = sc
            best = m
    _do_move(best[0], best[1], best[2], best[3], best[4])


def _anim_on():
    return bool(game.get("checkers_anim", 1))


def _animate(pid, pts):
    if not _anim_on():
        return
    name = "P_%d" % pid
    k = 0
    while k < len(ANIMS):
        if ANIMS[k]["name"] == name:
            ANIMS.pop(k)
        else:
            k += 1
    o = world.find(name)
    if o is None:
        return
    ANIMS.append({"name": name, "from": (o.x + o.width / 2, o.y + o.height / 2),
                  "pts": pts, "i": 0, "t": 0.0, "dur": 0.18})


def refresh():
    skip = {}
    for a in ANIMS:
        skip[a["name"]] = True
    for p in pieces:
        o = _o("P_%d" % p["pid"])
        k = _o("K_%d" % p["pid"])
        if not p["alive"]:
            if o:
                o.visible = False
            if k:
                k.visible = False
            continue
        cx, cy = _cell(p["r"], p["c"])
        moving = o is not None and o.name in skip
        if o:
            if not moving:
                o.x = cx - o.width / 2
                o.y = cy - o.height / 2
            o.visible = True
            if p["pid"] == sel:
                o.color = (255, 160, 160) if p["s"] == 1 else (255, 255, 255)
            else:
                o.color = COL_RED if p["s"] == 1 else COL_WHT
        if k:
            if o and not moving:
                k.x = o.x + o.width / 2 - k.width / 2
                k.y = o.y + o.height / 2 - k.height / 2
            k.visible = p["king"]
    r = 0
    while r < 8:
        c = 0
        while c < 8:
            sq = _o("SQ_%d_%d" % (r, c))
            if sq:
                base = SQD if (r + c) % 2 == 1 else SQL
                hit = False
                for d in dest:
                    if d[0] == r and d[1] == c:
                        hit = True
                sq.color = HILITE if hit else base
            c += 1
        r += 1


def _count(s):
    n = 0
    for p in pieces:
        if p["alive"] and p["s"] == s:
            n += 1
    return n


def _present_over():
    if OUTCOME == "win":
        head = "YOU WIN!"
        hcol = (255, 214, 102)
    elif OUTCOME == "lose":
        head = "YOU LOSE"
        hcol = (255, 96, 96)
    elif OUTCOME == "red":
        head = "RED WINS!"
        hcol = (255, 150, 120)
    else:
        head = "WHITE WINS!"
        hcol = (235, 235, 245)
    rl = _o("ResultLbl")
    rl.text = head
    rl.text_color = hcol
    if mode == "solo":
        if OUTCOME == "win":
            sub = "White is out of moves. You cleaned up the board - nice work!"
        else:
            sub = "Red is out of moves. White had %d pieces left." % _count(-1)
    else:
        loser = "White" if OUTCOME == "red" else "Red"
        sub = "%s is out of moves." % loser
    _o("ResultSubLbl").text = sub
    _o("ScoreLine").text = "Red %d    White %d" % (_count(1), _count(-1))
    _o("RematchBtn").text = "Rematch (Solo)" if mode == "solo" else "Rematch (2P)"
    for n in ("Card", "ResultLbl", "ResultSubLbl", "ScoreLine",
              "RematchBtn", "MenuBtn"):
        o = _o(n)
        if o:
            o.visible = True


def update_ui():
    if state == "menu":
        return
    who = "Red" if turn == 1 else "White"
    tag = " (CPU)" if _is_cpu(turn) else ""
    _o("TurnLbl").text = "%s%s to move" % (who, tag)
    _o("ScoreLbl").text = "Red %d    White %d" % (_count(1), _count(-1))
    _o("MsgLbl").text = MSG
    if state == "over":
        _present_over()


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
        hop = -7.0 * math.sin(math.pi * frac)
        o = world.find(a["name"])
        if o:
            o.x = cx - o.width / 2
            o.y = cy - o.height / 2 + hop
            k = world.find("K_" + a["name"][2:])
            if k:
                k.x = o.x + o.width / 2 - k.width / 2
                k.y = o.y + o.height / 2 - k.height / 2
        n += 1


def schedule(t, action):
    global SCHED_T, SCHED_ACTION
    SCHED_T = t
    SCHED_ACTION = action


def _layout_overlay(dy):
    o = _o("Card")
    if o:
        o.y = CARD_Y + dy
    o = _o("ResultLbl")
    if o:
        o.y = CARD_Y + 40 + dy
    o = _o("ResultSubLbl")
    if o:
        o.y = CARD_Y + 118 + dy
    o = _o("ScoreLine")
    if o:
        o.y = CARD_Y + 186 + dy
    for n in ("RematchBtn", "MenuBtn"):
        o = _o(n)
        if o:
            o.y = CARD_Y + 250 + dy


def on_update(dt):
    global SCHED_T, SCHED_ACTION, OVER_T
    if SCHED_T > 0.0:
        SCHED_T -= dt
        if SCHED_T <= 0.0:
            a = SCHED_ACTION
            SCHED_ACTION = ""
            if a == "ai":
                _ai()
    _update_anims(dt)
    refresh()
    if state == "over":
        OVER_T += dt
        f = OVER_T / 0.35
        if f > 1.0:
            f = 1.0
        e = 1.0 - (1.0 - f) * (1.0 - f)
        ov = _o("Overlay")
        if ov:
            ov.alpha = int(205 * e)
        _layout_overlay(int(-28 * (1.0 - e)))
        if OUTCOME != "lose" and f >= 1.0:
            for c in CONFETTI:
                o = _o(c["name"])
                if o:
                    o.y += c["vy"] * dt
                    if o.y > GAME_HEIGHT:
                        o.y = -16.0
                        o.x = random.random() * (GAME_WIDTH - o.width)


def on_keydown(key):
    if state == "menu":
        if key == "1":
            start_game("solo")
        elif key == "2":
            start_game("two")
    elif state == "over":
        if key in ("return", "enter", "space", "r"):
            start_game(mode)
        else:
            _to_menu()


def on_global_click(button, x, y):
    global sel, dest, MSG
    if button != 1:
        return
    if state == "menu":
        if _in_rect(_o("SoloBtn"), x, y):
            start_game("solo")
        elif _in_rect(_o("TwoBtn"), x, y):
            start_game("two")
        return
    if state == "over":
        if _in_rect(_o("RematchBtn"), x, y):
            start_game(mode)
        elif _in_rect(_o("MenuBtn"), x, y):
            _to_menu()
        return
    if _in_rect(_o("NewGameBtn"), x, y):
        _to_menu()
        return
    if _is_cpu(turn):
        return
    c = int((x - BX) // CELL)
    r = int((y - BY) // CELL)
    if not (0 <= r < 8 and 0 <= c < 8):
        return
    for d in dest:
        if d[0] == r and d[1] == c:
            _do_move(sel, d[0], d[1], d[2], d[3])
            return
    pid = grid[r][c]
    if pid != -1 and pieces[pid]["s"] == turn:
        dd = []
        for m in _all_moves(turn):
            if m[0] == pid:
                dd.append((m[1], m[2], m[3], m[4]))
        if len(dd) > 0:
            sel = pid
            dest = dd
        else:
            MSG = "That piece has no move (you must capture if you can)."
        refresh()
        update_ui()


def start_game(m):
    global state, mode, MSG
    state = "play"
    mode = m
    _reset()
    if m == "solo":
        MSG = "You are Red (bottom). Click a piece, then a green square."
    else:
        MSG = "Click a piece, then a green square."
    _set_ui()
    refresh()
    update_ui()


def _to_menu():
    global state, MSG, sel, dest, chain
    state = "menu"
    sel = -1
    dest = []
    chain = False
    MSG = ""
    _reset()
    refresh()
    _set_ui()


def _set_ui():
    playing = state != "menu"
    over = state == "over"
    _o("TitleLbl").visible = True
    _o("SubtitleLbl").visible = not playing
    _o("SoloBtn").visible = not playing
    _o("TwoBtn").visible = not playing
    _o("TurnLbl").visible = playing
    _o("ScoreLbl").visible = playing
    _o("MsgLbl").visible = playing
    _o("NewGameBtn").visible = playing and not over
    _o("RulesLbl").visible = True
    _o("Overlay").visible = over
    for n in ("Card", "ResultLbl", "ResultSubLbl", "ScoreLine",
              "RematchBtn", "MenuBtn"):
        _o(n).visible = over
    fest = over and OUTCOME != "lose"
    for k in range(48):
        c = _o("CFT_%d" % k)
        if c:
            c.visible = fest
    if not playing:
        for p in pieces:
            o = _o("P_%d" % p["pid"])
            if o:
                o.visible = False
            k = _o("K_%d" % p["pid"])
            if k:
                k.visible = False


def on_start():
    _reset()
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

    add_part(world, "Frame", BX - 8, BY - 8, BOARD + 16, BOARD + 16,
             (70, 46, 30), z=-3)

    for r in range(8):
        for c in range(8):
            base = SQD if (r + c) % 2 == 1 else SQL
            add_part(world, "SQ_%d_%d" % (r, c),
                     BX + c * CELL, BY + r * CELL, CELL, CELL, base, z=-2)

    tok = CELL * 0.74
    crown = CELL * 0.30
    for pid in range(24):
        s = -1 if pid < 12 else 1
        col = COL_WHT if s == -1 else COL_RED
        add_part(world, "P_%d" % pid, 0, 0, tok, tok, col, shape="circle",
                 z=10, visible=False)
        add_part(world, "K_%d" % pid, 0, 0, crown, crown, (250, 210, 90),
                 shape="circle", z=11, visible=False)

    px = BX + BOARD + 16
    pw = GAME_WIDTH - px - 16
    add_part(world, "PanelBG", px - 8, BY - 8, pw + 16, BOARD + 16,
             (24, 24, 32), z=-3)

    add_label(world, "TitleLbl", px, BY + 6, pw, 48, "CHECKERS", 40,
              (250, 210, 120))
    add_label(world, "SubtitleLbl", px, BY + 58, pw, 18, "choose a mode", 13,
              (160, 160, 175))

    add_label(world, "SoloBtn", px, BY + 110, pw, 44, "Solo: You (Red) vs CPU",
              16, (255, 255, 255), bg=(72, 132, 210), alpha=235)
    add_label(world, "TwoBtn", px, BY + 162, pw, 44, "2 Players (hot-seat)",
              16, (255, 255, 255), bg=(78, 172, 96), alpha=235)

    add_label(world, "TurnLbl", px, BY + 230, pw, 30, "", 20, (250, 240, 210),
              visible=False)
    add_label(world, "ScoreLbl", px, BY + 264, pw, 24, "", 15, (200, 220, 255),
              visible=False)
    add_label(world, "MsgLbl", px, BY + 296, pw, 60, "", 13, (230, 230, 238),
              align="left", wrap=True, visible=False)
    add_label(world, "NewGameBtn", px, BY + 372, pw, 44, "Main Menu", 16,
              (255, 255, 255), bg=(70, 70, 86), alpha=240)
    add_label(world, "RulesLbl", px, BY + 428, pw, 118,
              "Red (you, bottom) moves up; White moves down. Click a piece, "
              "then a green square. Capturing is compulsory; keep jumping "
              "while you can. Reach the far side to become a King. Win by "
              "leaving your opponent with no moves.", 11, (150, 150, 168),
              align="left", wrap=True)

    add_label(world, "Overlay", 0, 0, GAME_WIDTH, GAME_HEIGHT, "", 12,
              (0, 0, 0), bg=(8, 12, 24), alpha=205, visible=False)

    cft = [(255, 214, 102), (120, 200, 255), (255, 120, 160),
           (150, 240, 160), (255, 180, 90), (210, 160, 255)]
    for k in range(48):
        cw = 8 + (k % 5) * 3
        ch = 8 + (k % 4) * 4
        cx = (k * 71 + 13) % (GAME_WIDTH - cw)
        cy = -20 - (k * 37) % 260
        col = cft[k % 6]
        add_label(world, "CFT_%d" % k, cx, cy, cw, ch, "", 8, col,
                  bg=col, alpha=255, visible=False)

    add_label(world, "Card", CARD_X, CARD_Y, CARD_W, CARD_H, "", 12,
              bg=(20, 24, 40), alpha=246, visible=False)
    add_label(world, "ResultLbl", CARD_X, CARD_Y + 40, CARD_W, 72, "YOU WIN!",
              46, (255, 214, 102), visible=False)
    add_label(world, "ResultSubLbl", CARD_X + 26, CARD_Y + 118, CARD_W - 52, 48,
              "", 15, (200, 205, 220), wrap=True, visible=False)
    add_label(world, "ScoreLine", CARD_X, CARD_Y + 188, CARD_W, 28, "",
              18, (235, 235, 245), visible=False)
    add_label(world, "RematchBtn", CARD_X + 46, CARD_Y + 250, 210, 54,
              "Rematch (Solo)", 19, (255, 255, 255), bg=(72, 132, 210),
              alpha=240, visible=False)
    add_label(world, "MenuBtn", CARD_X + 304, CARD_Y + 250, 210, 54,
              "Main Menu", 19, (255, 255, 255), bg=(70, 70, 86),
              alpha=240, visible=False)

    ws = world.add_world_script(name="Checkers")
    ws.script = CHECKERS_SCRIPT

    world.gravity = 0.0
    return world


def main():
    os.makedirs("projects", exist_ok=True)
    world = build_world()
    out = os.path.join("projects", "Checkers.json")
    world.save(out)
    print("Saved project -> %s" % out)
    print("  %d objects, %d world script(s)" % (len(world.objects),
                                                len(world.world_scripts)))
    print("Play it:  python launcher.py   (click the Checkers card)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
