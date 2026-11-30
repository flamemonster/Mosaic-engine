"""
build_tictactoe.py - Builds "Tic Tac Toe" as a Launcher project.

Run from the project root:
    python build_tictactoe.py

Builds a 3x3 board out of Part objects on the left of the 1020x628 canvas and
a control panel on the right (title, turn/status, score, New Game, Reset
Scores, Rules). The whole game runs from a single World Script: a mode menu
(Solo = human X vs a perfect-minimax CPU O, or 2 Players hot-seat), click an
empty cell to drop the current mark, three-in-a-row / draw detection, a
highlighted winning line, and persistent score tallying.

Saved to projects/Tic Tac Toe.json in exactly the format the Studio/Launcher
use.
"""

import os
import sys

from objects import Part
from ui_objects import UILabel
from world import World

CELL = 150
BOARD = CELL * 3           # 450
BX = 100                   # board left (left side of the canvas)
BY = 89                    # board top  (centred vertically: (628-450)/2)

GAME_WIDTH = 1020
GAME_HEIGHT = 628

PANEL_X = 580
PANEL_W = GAME_WIDTH - PANEL_X     # 440

CELL_COLOR = (238, 238, 232)


TICTACTOE_SCRIPT = r'''
CELL = 150.0
BOARD = 450.0
BX = 100.0
BY = 89.0

WIN_LINES = [(0,1,2),(3,4,5),(6,7,8),(0,3,6),(1,4,7),(2,5,8),(0,4,8),(2,4,6)]
CELL_ON = (238, 238, 232)
CELL_WIN = (250, 214, 120)
XCOL = (232, 92, 92)
OCOL = (92, 150, 235)

state = "menu"
mode = "solo"
board = [0,0,0,0,0,0,0,0,0]
current = 1
over = False
winner = 0
win_line = []
xwins = 0
owins = 0
draws = 0
cpu_wait = 0.0
MSG = ""


def _o(n):
    return world.find(n)


def _in_rect(o, x, y):
    if o is None or not o.visible:
        return False
    return o.x <= x <= o.x + o.width and o.y <= y <= o.y + o.height


# ── pure logic (callable from tests) ────────────────────────────────────────
def winner_of(b):
    for a, c, d in WIN_LINES:
        if b[a] != 0 and b[a] == b[c] and b[c] == b[d]:
            return b[a]
    return 0


def win_line_of(b):
    for a, c, d in WIN_LINES:
        if b[a] != 0 and b[a] == b[c] and b[c] == b[d]:
            return [a, c, d]
    return []


def check_win(b, mark):
    return winner_of(b) == mark


def board_full(b):
    for v in b:
        if v == 0:
            return False
    return True


def _avail(b):
    out = []
    i = 0
    while i < 9:
        if b[i] == 0:
            out.append(i)
        i += 1
    return out


def _minimax(b, player, mark, depth):
    w = winner_of(b)
    if w == mark:
        return 10 - depth
    if w != 0:
        return depth - 10
    if board_full(b):
        return 0
    if player == mark:
        best = -1000
        for i in _avail(b):
            b[i] = player
            v = _minimax(b, 3 - player, mark, depth + 1)
            b[i] = 0
            if v > best:
                best = v
        return best
    best = 1000
    for i in _avail(b):
        b[i] = player
        v = _minimax(b, 3 - player, mark, depth + 1)
        b[i] = 0
        if v < best:
            best = v
    return best


def best_move(b, mark):
    best_i = -1
    best_v = -1000
    for i in _avail(b):
        b[i] = mark
        v = _minimax(b, 3 - mark, mark, 1)
        b[i] = 0
        if v > best_v:
            best_v = v
            best_i = i
    return best_i


# ── lifecycle ───────────────────────────────────────────────────────────────
def on_start():
    global state, xwins, owins, draws
    state = "menu"
    xwins = 0
    owins = 0
    draws = 0
    _clear_marks()
    _reset_cells()
    _set_ui_state()
    update_ui()


def start_game(m):
    global state, mode
    state = "playing"
    mode = m
    new_round()


def new_round():
    global board, current, over, winner, win_line, cpu_wait
    board = [0,0,0,0,0,0,0,0,0]
    current = 1
    over = False
    winner = 0
    win_line = []
    cpu_wait = 0.0
    _clear_marks()
    _reset_cells()
    _set_ui_state()
    update_ui()


def _clear_marks():
    i = 0
    while i < 9:
        o = _o("Mark_%d" % i)
        if o:
            o.visible = False
            o.text = ""
        i += 1


def _reset_cells():
    i = 0
    while i < 9:
        o = _o("Cell_%d" % i)
        if o:
            o.color = CELL_ON
        i += 1


def _show_mark(i, mark):
    o = _o("Mark_%d" % i)
    if o is None:
        return
    o.visible = True
    if mark == 1:
        o.text = "X"
        o.text_color = XCOL
    else:
        o.text = "O"
        o.text_color = OCOL


def _place(i, mark):
    global current, over
    if over or i < 0 or board[i] != 0:
        return
    board[i] = mark
    _show_mark(i, mark)
    w = winner_of(board)
    if w != 0:
        _finish(w, win_line_of(board))
        return
    if board_full(board):
        _finish(0, [])
        return
    current = 3 - mark
    update_ui()


def _finish(w, line):
    global over, winner, win_line, xwins, owins, draws, MSG, cpu_wait
    over = True
    winner = w
    win_line = list(line)
    cpu_wait = 0.0
    if w == 1:
        xwins += 1
        MSG = "X wins!"
    elif w == 2:
        owins += 1
        MSG = "O wins!"
    else:
        draws += 1
        MSG = "It's a draw!"
    n = 0
    while n < len(win_line):
        o = _o("Cell_%d" % win_line[n])
        if o:
            o.color = CELL_WIN
        n += 1
    update_ui()


def _reset_scores():
    global xwins, owins, draws
    xwins = 0
    owins = 0
    draws = 0
    update_ui()


# ── UI ──────────────────────────────────────────────────────────────────────
def update_ui():
    if state == "menu":
        return
    if over:
        _o("StatusLbl").text = MSG
    elif current == 1:
        _o("StatusLbl").text = "Turn: X"
    elif mode == "solo":
        _o("StatusLbl").text = "Turn: O (CPU)"
    else:
        _o("StatusLbl").text = "Turn: O"
    _o("ScoreLbl").text = "X %d    O %d    Draws %d" % (xwins, owins, draws)


def _set_ui_state():
    playing = state != "menu"
    _o("SoloBtn").visible = (state == "menu")
    _o("TwoPBtn").visible = (state == "menu")
    _o("SubtitleLbl").visible = (state == "menu")
    _o("NewGameBtn").visible = playing
    _o("ResetScoresBtn").visible = playing
    _o("StatusLbl").visible = playing
    _o("ScoreLbl").visible = playing


def _to_menu():
    global state
    state = "menu"
    _clear_marks()
    _reset_cells()
    _set_ui_state()
    update_ui()


# ── CPU + input ─────────────────────────────────────────────────────────────
def _cpu_step():
    global cpu_wait
    if state != "playing" or over or mode != "solo" or current != 2:
        return
    mv = best_move(board, 2)
    if mv >= 0:
        _place(mv, 2)


def on_update(dt):
    global cpu_wait
    if cpu_wait > 0.0:
        cpu_wait -= dt
        if cpu_wait <= 0.0:
            cpu_wait = 0.0
            _cpu_step()


def on_keydown(key):
    if key == "n" and state == "playing":
        new_round()
    elif key == "escape":
        _to_menu()


def on_global_click(button, x, y):
    global cpu_wait
    if button != 1:
        return
    if state == "menu":
        if _in_rect(_o("SoloBtn"), x, y):
            start_game("solo")
        elif _in_rect(_o("TwoPBtn"), x, y):
            start_game("2p")
        return
    if _in_rect(_o("NewGameBtn"), x, y):
        new_round()
        return
    if _in_rect(_o("ResetScoresBtn"), x, y):
        _reset_scores()
        return
    if over:
        return
    if mode == "solo" and current != 1:
        return
    if x < BX or y < BY or x > BX + BOARD or y > BY + BOARD:
        return
    c = int((x - BX) // CELL)
    r = int((y - BY) // CELL)
    if c < 0 or c > 2 or r < 0 or r > 2:
        return
    i = r * 3 + c
    if board[i] != 0:
        return
    _place(i, current)
    if state == "playing" and mode == "solo" and not over and current == 2:
        cpu_wait = 0.4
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

    # ── backdrop + right panel ─────────────────────────────────────────────
    add_part(world, "BG", 0, 0, GAME_WIDTH, GAME_HEIGHT, (18, 18, 26), z=-6)
    add_part(world, "BoardBG", BX - 10, BY - 10, BOARD + 20, BOARD + 20,
             (44, 44, 58), z=-3)
    add_part(world, "PanelBG", PANEL_X, 0, PANEL_W, GAME_HEIGHT,
             (24, 24, 33), z=-3)

    # ── 3x3 cells ──────────────────────────────────────────────────────────
    for i in range(9):
        c = i % 3
        r = i // 3
        add_part(world, "Cell_%d" % i,
                 BX + c * CELL + 4, BY + r * CELL + 4,
                 CELL - 8, CELL - 8, CELL_COLOR, z=0)

    # ── marks (X / O labels, hidden until placed) ──────────────────────────
    for i in range(9):
        c = i % 3
        r = i // 3
        lb = UILabel(name="Mark_%d" % i,
                     x=BX + c * CELL + 4, y=BY + r * CELL + 4,
                     width=CELL - 8, height=CELL - 8)
        lb.text = ""
        lb.font_size = 120
        lb.text_color = (232, 92, 92)
        lb.align = "center"
        lb.visible = False
        world.objects.append(lb)

    # ── right-panel UI ─────────────────────────────────────────────────────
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

    px = PANEL_X
    pw = PANEL_W
    label("TitleLbl", px + 10, 20, pw - 20, 56, "TIC TAC TOE", 40,
          (250, 214, 120))
    label("SubtitleLbl", px + 10, 80, pw - 20, 22, "choose a mode", 14,
          (160, 160, 175))

    label("SoloBtn", px + 20, 300, pw - 40, 50, "Solo  -  You vs CPU", 18,
          (255, 255, 255), bg=(72, 132, 210), alpha=235)
    label("TwoPBtn", px + 20, 366, pw - 40, 50, "2 Players (hot-seat)", 18,
          (255, 255, 255), bg=(78, 172, 96), alpha=235)

    label("StatusLbl", px + 10, 120, pw - 20, 40, "", 26, (250, 240, 210),
          visible=False)
    label("ScoreLbl", px + 10, 172, pw - 20, 30, "X 0    O 0    Draws 0", 18,
          (210, 210, 222), visible=False)
    label("NewGameBtn", px + 20, 300, pw - 40, 44, "New Game", 17,
          (255, 255, 255), bg=(90, 90, 105), alpha=235, visible=False)
    label("ResetScoresBtn", px + 20, 356, pw - 40, 44, "Reset Scores", 17,
          (255, 255, 255), bg=(90, 90, 105), alpha=235, visible=False)

    label("RulesLbl", px + 16, 430, pw - 32, 180,
          "Get three of your marks in a row - across, down, or diagonal. "
          "Click any empty cell to place your mark; X always moves first. "
          "In Solo you play X against a CPU that never loses. In 2 Players "
          "you and a friend share the board. Press N for a new round.",
          13, (150, 150, 168), align="left", wrap=True)

    # ── world script ───────────────────────────────────────────────────────
    ws = world.add_world_script(name="TicTacToe")
    ws.script = TICTACTOE_SCRIPT

    world.gravity = 0.0
    return world


def main():
    os.makedirs("projects", exist_ok=True)
    world = build_world()
    out = os.path.join("projects", "Tic Tac Toe.json")
    world.save(out)
    print("Saved project -> %s" % out)
    print("  %d objects, %d world script(s)" % (len(world.objects),
                                                len(world.world_scripts)))
    print("Play it:  python launcher.py   (click the Tic Tac Toe card)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
