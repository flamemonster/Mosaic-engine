"""
build_calculator.py - Builds "Calculator" as a Launcher project.

Run from the project root:
    python build_calculator.py

Builds a handheld calculator on the 1020x628 canvas out of Part objects and
UILabel buttons: a large right-aligned display, an expression line, and a
4x5 keypad (C / +/- / % / divide, 7-8-9 multiply, 4-5-6 minus, 1-2-3 plus,
0 spanning two columns / . / equals). All behaviour lives in a single World
Script, driven by mouse clicks (on_global_click) and the keyboard
(on_keydown: digits, . - * / + enter backspace escape).

Saved to projects/calculator.json in exactly the format the Studio/Launcher
use.
"""

import os
import sys

from objects import Part
from ui_objects import UILabel
from world import World

GAME_WIDTH = 1020
GAME_HEIGHT = 628

DEV_X = 330
DEV_Y = 54
DEV_W = 360
DEV_H = 520

DISPLAY_X = 346
DISPLAY_Y = 74
DISPLAY_W = 328
DISPLAY_H = 112

BTN_W = 74
BTN_H = 62
BTN_GAP_X = 10
BTN_GAP_Y = 12
COL_X0 = 346
ROW_Y0 = 196

BG = (18, 18, 24)
DEV_BG = (32, 32, 38)
DISP_BG = (10, 10, 13)
NUM_BG = (60, 60, 66)
NUM_FG = (245, 245, 248)
OP_BG = (240, 140, 30)
OP_FG = (255, 255, 255)
FN_BG = (150, 150, 158)
FN_FG = (18, 18, 20)


CALCULATOR_SCRIPT = r'''
BTN_PREFIX = "Btn_"
DISPLAY = "DisplayLbl"
EXPR = "ExprLbl"

acc = None
op = None
entry = "0"
typing = False
err = False


def _o(n):
    return world.find(n)


def _tofloat(s):
    try:
        return float(s)
    except Exception:
        return 0.0


def _fmt(x):
    if x != x:
        return "Error"
    if x == float("inf") or x == float("-inf"):
        return "Error"
    if abs(x) < 1e-12:
        x = 0.0
    if x != 0.0 and (abs(x) >= 1e12 or abs(x) < 1e-9):
        return "%.6e" % x
    s = "%.10f" % x
    if "." in s:
        s = s.rstrip("0").rstrip(".")
    if s == "" or s == "-":
        s = "0"
    return s


def _calc(a, sym, b):
    if sym == "+":
        return a + b
    if sym == "-":
        return a - b
    if sym == "x" or sym == "*":
        return a * b
    if sym == "/" or sym == "y":
        if b == 0:
            return None
        return a / b
    return None


def refresh():
    d = _o(DISPLAY)
    if d is not None:
        d.text = entry
    e = _o(EXPR)
    if e is not None:
        if op is not None and acc is not None:
            e.text = _fmt(acc) + "  " + op
        else:
            e.text = ""


def clear():
    global acc, op, entry, typing, err
    acc = None
    op = None
    entry = "0"
    typing = False
    err = False
    refresh()


def _fail():
    global err, entry, acc, op, typing
    err = True
    entry = "Error"
    acc = None
    op = None
    typing = False
    refresh()


def digit(d):
    global entry, typing
    if err:
        clear()
    if not typing:
        entry = d
        typing = True
    else:
        if entry == "0":
            entry = d
        else:
            entry = entry + d
    refresh()


def dot():
    global entry, typing
    if err:
        clear()
    if not typing:
        entry = "0."
        typing = True
    elif "." not in entry:
        entry = entry + "."
    refresh()


def backspace():
    global entry, typing
    if err:
        clear()
        return
    if not typing:
        return
    entry = entry[:-1]
    if entry == "" or entry == "-":
        entry = "0"
        typing = False
    refresh()


def set_op(sym):
    global acc, op, entry, typing
    if err:
        return
    v = _tofloat(entry)
    if op is not None and typing:
        r = _calc(acc, op, v)
        if r is None:
            _fail()
            return
        acc = r
        entry = _fmt(r)
    else:
        acc = v
    op = sym
    typing = False
    refresh()


def equals():
    global acc, op, entry, typing
    if err or op is None:
        return
    r = _calc(acc, op, _tofloat(entry))
    op = None
    acc = None
    typing = False
    if r is None:
        _fail()
        return
    entry = _fmt(r)
    refresh()


def press(label):
    global entry, typing
    if label is None:
        return
    if label == "C":
        clear()
        return
    if label == "+/-":
        if err:
            return
        if entry.startswith("-"):
            entry = entry[1:]
        elif entry != "0":
            entry = "-" + entry
        refresh()
        return
    if label == "%":
        if err:
            return
        entry = _fmt(_tofloat(entry) / 100.0)
        typing = False
        refresh()
        return
    if label == ".":
        dot()
        return
    if label == "x" or label == "y":
        return
    if label in ("+", "-", "*", "/"):
        set_op(label)
        return
    if label == "=":
        equals()
        return
    if len(label) == 1 and label >= "0" and label <= "9":
        digit(label)
        return


def on_start():
    clear()


def on_update(dt):
    pass


def on_keydown(key):
    k = str(key).replace("[", "").replace("]", "")
    if len(k) == 1 and k >= "0" and k <= "9":
        digit(k)
        return
    if k == ".":
        dot()
        return
    if k == "+" or k == "=":
        set_op("+")
        return
    if k == "-":
        set_op("-")
        return
    if k == "*" or k == "x" or k == "X":
        set_op("*")
        return
    if k == "/":
        set_op("/")
        return
    if k == "return" or k == "enter":
        equals()
        return
    if k == "backspace":
        backspace()
        return
    if k == "escape" or k == "c" or k == "C":
        clear()
        return
    if k == "%":
        press("%")
        return


def on_global_click(button, x, y):
    if button != 1:
        return
    for o in world.find_all_by_name(BTN_PREFIX):
        if not o.visible:
            continue
        if o.x <= x <= o.x + o.width and o.y <= y <= o.y + o.height:
            press(o.text)
            return
'''


def add_part(world, name, x, y, w, h, color, z=0, visible=True):
    p = Part(name=name, x=x, y=y, width=w, height=h)
    p.color = color
    p.shape = "rectangle"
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

    add_part(world, "BG", 0, 0, GAME_WIDTH, GAME_HEIGHT, BG, z=-6)
    add_part(world, "Device", DEV_X, DEV_Y, DEV_W, DEV_H, DEV_BG, z=-4)
    add_part(world, "Display", DISPLAY_X, DISPLAY_Y, DISPLAY_W, DISPLAY_H,
             DISP_BG, z=-2)

    def label(name, x, y, w, h, text, size=14, color=(230, 230, 238),
              align="center", bg=None, alpha=0, wrap=False):
        lb = UILabel(name=name, x=x, y=y, width=w, height=h)
        lb.text = text
        lb.font_size = size
        lb.text_color = color
        lb.align = align
        lb.visible = True
        lb.wrap = wrap
        if bg is not None:
            lb.bg_color = bg
            lb.alpha = alpha
        world.objects.append(lb)
        return lb

    label("TitleLbl", DEV_X, 16, DEV_W, 34, "CALCULATOR", 20,
          (240, 200, 120))

    label("ExprLbl", DISPLAY_X + 12, DISPLAY_Y + 8, DISPLAY_W - 24, 24, "",
          14, (140, 140, 155), align="right")
    label("DisplayLbl", DISPLAY_X + 12, DISPLAY_Y + 34, DISPLAY_W - 24, 70,
          "0", 46, (250, 250, 250), align="right")

    style = {
        "num": (NUM_BG, NUM_FG),
        "op": (OP_BG, OP_FG),
        "fn": (FN_BG, FN_FG),
    }

    def button(idx, text, x, y, w, h, kind):
        bg, fg = style[kind]
        label("Btn_%d" % idx, x, y, w, h, text, 24, fg, bg=bg, alpha=255)
        return idx + 1

    idx = 0
    rows = [
        [("C", "fn", 1), ("+/-", "fn", 1), ("%", "fn", 1), ("/", "op", 1)],
        [("7", "num", 1), ("8", "num", 1), ("9", "num", 1), ("*", "op", 1)],
        [("4", "num", 1), ("5", "num", 1), ("6", "num", 1), ("-", "op", 1)],
        [("1", "num", 1), ("2", "num", 1), ("3", "num", 1), ("+", "op", 1)],
    ]

    def col_x(j):
        return COL_X0 + j * (BTN_W + BTN_GAP_X)

    def row_y(i):
        return ROW_Y0 + i * (BTN_H + BTN_GAP_Y)

    for r, row in enumerate(rows):
        for c, (text, kind, span) in enumerate(row):
            idx = button(idx, text, col_x(c), row_y(r), BTN_W, BTN_H, kind)

    y5 = row_y(4)
    idx = button(idx, "0", col_x(0), y5, BTN_W * 2 + BTN_GAP_X, BTN_H, "num")
    idx = button(idx, ".", col_x(2), y5, BTN_W, BTN_H, "num")
    idx = button(idx, "=", col_x(3), y5, BTN_W, BTN_H, "op")

    label("HintLbl", DEV_X, DEV_Y + DEV_H - 26, DEV_W, 20,
          "mouse or keyboard", 12, (120, 120, 135))

    ws = world.add_world_script(name="Calculator")
    ws.script = CALCULATOR_SCRIPT

    world.gravity = 0.0
    return world


def main():
    os.makedirs("projects", exist_ok=True)
    world = build_world()
    out = os.path.join("projects", "calculator.json")
    world.save(out)
    print("Saved project -> %s" % out)
    print("  %d objects, %d world script(s)" % (len(world.objects),
                                                len(world.world_scripts)))
    print("Play it:  python launcher.py   (click the Calculator card)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
