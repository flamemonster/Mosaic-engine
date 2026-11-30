"""
build_battleship.py - Builds "Battleship" as a Launcher project.

Run from the project root:
    python build_battleship.py

Constructs two 8x8 grids (player fleet on left, enemy waters on right) with
ships and a minimal UI. A single World Script handles fleet placement, player
shots, simple enemy AI (hunt/target), sinking, win/lose, and restart.

Saved to projects/Battleship.json in exactly the format the Studio/Launcher use.
"""

import os
import sys

from objects import Part
from ui_objects import UILabel
from world import World

GAME_WIDTH = 1020
GAME_HEIGHT = 628

CELL = 48
GRID_TOP = 80
GRID_LEFT_PLAYER = 100
GRID_LEFT_ENEMY = 600
GRID_SIZE = 8
TOTAL = CELL * GRID_SIZE

FLEET_SIZES = [5, 4, 3, 3, 2]
FLEET_NAMES = ["Carrier", "Battleship", "Cruiser", "Submarine", "Destroyer"]

BATTLESHIP_SCRIPT = r"""
GAME_WIDTH = 1020
GAME_HEIGHT = 628
CELL = 48
GRID_TOP = 80
GRID_LEFT_PLAYER = 100
GRID_LEFT_ENEMY = 600
GRID_SIZE = 8
FLEET_SIZES = [5, 4, 3, 3, 2]
FLEET_NAMES = ["Carrier", "Battleship", "Cruiser", "Submarine", "Destroyer"]

state = "place"
msg = ""
result = ""
player_grid = []
enemy_grid = []
player_ships = []
enemy_ships = []
enemy_hunt = True
enemy_last_hit = None
enemy_target_queue = []

def _o(n):
    return world.find(n)

def init_grids():
    pg = []
    eg = []
    for r in range(GRID_SIZE):
        pg.append([-1] * GRID_SIZE)
        eg.append([-1] * GRID_SIZE)
    return pg, eg

def on_start():
    global state, msg, result, player_grid, enemy_grid, player_ships, enemy_ships, enemy_hunt, enemy_last_hit, enemy_target_queue
    state = "place"
    msg = "Place phase - auto-place fleets"
    result = ""
    player_grid, enemy_grid = init_grids()
    player_ships = []
    enemy_ships = []
    enemy_hunt = True
    enemy_last_hit = None
    enemy_target_queue = []
    _update_ui()
    _refresh_cells()

def cell_rect_left(col, row):
    x = GRID_LEFT_PLAYER + col * CELL
    y = GRID_TOP + row * CELL
    return x, y

def cell_rect_right(col, row):
    x = GRID_LEFT_ENEMY + col * CELL
    y = GRID_TOP + row * CELL
    return x, y

def place_fleet_random(grid):
    ships = []
    for i, size in enumerate(FLEET_SIZES):
        placed = False
        attempts = 0
        while not placed and attempts < 500:
            attempts += 1
            horizontal = random.randint(0, 1) == 0
            if horizontal:
                c = random.randint(0, GRID_SIZE - size)
                r = random.randint(0, GRID_SIZE - 1)
                ok = True
                for dc in range(size):
                    if grid[r][c + dc] != -1:
                        ok = False
                        break
                if ok:
                    cells = []
                    for dc in range(size):
                        grid[r][c + dc] = i
                        cells.append((r, c + dc))
                    ships.append({"name": FLEET_NAMES[i], "size": size, "cells": cells, "hits": [False] * size, "sunk": False})
                    placed = True
            else:
                c = random.randint(0, GRID_SIZE - 1)
                r = random.randint(0, GRID_SIZE - size)
                ok = True
                for dr in range(size):
                    if grid[r + dr][c] != -1:
                        ok = False
                        break
                if ok:
                    cells = []
                    for dr in range(size):
                        grid[r + dr][c] = i
                        cells.append((r + dr, c))
                    ships.append({"name": FLEET_NAMES[i], "size": size, "cells": cells, "hits": [False] * size, "sunk": False})
                    placed = True
        if not placed:
            raise RuntimeError("failed to place fleet")
    return ships

def auto_place():
    global player_grid, enemy_grid, player_ships, enemy_ships
    player_grid, enemy_grid = init_grids()
    player_ships = place_fleet_random(player_grid)
    enemy_ships = place_fleet_random(enemy_grid)

def start_play():
    auto_place()
    global state, msg
    state = "play"
    msg = "Your turn - click enemy cell to fire"
    _update_ui()
    _refresh_cells()

def _update_ui():
    startbtn = _o("StartBtn")
    if startbtn:
        startbtn.visible = (state == "place")
    newbtn = _o("NewGameBtn")
    if newbtn:
        newbtn.visible = (state == "play" or state == "over")
    status = _o("StatusLbl")
    if status:
        if state == "place":
            status.text = "AUTO-PLACE: fleets placed automatically. Click START to play."
        elif state == "play":
            status.text = msg
        elif state == "over":
            status.text = "GAME OVER: " + result
    log = _o("LogLbl")
    if log:
        sunk_count = 0
        for s in enemy_ships:
            if s["sunk"]:
                sunk_count += 1
        log.text = "Enemy ships sunk: %d / 5" % sunk_count
    ylist = _o("YourListLbl")
    if ylist:
        parts = []
        for s in player_ships:
            parts.append(s["name"] + (" (sunk)" if s["sunk"] else ""))
        ylist.text = "Your fleet:\n" + ("\n".join(parts) if parts else "")
    elist = _o("EnemyListLbl")
    if elist:
        parts = []
        for s in enemy_ships:
            parts.append(s["name"] + (" (sunk)" if s["sunk"] else ""))
        elist.text = "Enemy fleet:\n" + ("\n".join(parts) if parts else "")

def _refresh_cells():
    for r in range(GRID_SIZE):
        for c in range(GRID_SIZE):
            name = "P_%d_%d" % (r, c)
            o = _o(name)
            if o:
                v = player_grid[r][c]
                if v == -2:
                    o.color = (180, 200, 230)
                elif v == -3:
                    o.color = (200, 50, 50)
                else:
                    if v >= 0:
                        o.color = (120, 140, 180)
                    else:
                        o.color = (90, 110, 150)
    for r in range(GRID_SIZE):
        for c in range(GRID_SIZE):
            name = "E_%d_%d" % (r, c)
            o = _o(name)
            if o:
                v = enemy_grid[r][c]
                if v == -2:
                    o.color = (200, 210, 220)
                elif v == -3:
                    o.color = (200, 60, 60)
                else:
                    o.color = (140, 160, 190)

def ship_at(grid_ships, r, c):
    for idx, s in enumerate(grid_ships):
        for i, cell in enumerate(s["cells"]):
            if cell[0] == r and cell[1] == c:
                return idx, i
    return -1, -1

def check_sink(ship):
    for h in ship["hits"]:
        if not h:
            return False
    ship["sunk"] = True
    return True
def player_fire(r, c):
    global state, result
    if state != "play":
        return
    if enemy_grid[r][c] == -2 or enemy_grid[r][c] == -3:
        return
    if enemy_grid[r][c] >= 0:
        idx = enemy_grid[r][c]
        ship = enemy_ships[idx]
        for i, cell in enumerate(ship["cells"]):
            if cell[0] == r and cell[1] == c:
                ship["hits"][i] = True
                break
        enemy_grid[r][c] = -3
        check_sink(ship)
        if all(s["sunk"] for s in enemy_ships):
            state = "over"
            result = "You win!"
    else:
        enemy_grid[r][c] = -2
    _refresh_cells()
    _update_ui()
    if state != "over":
        enemy_fire()
        _refresh_cells()
        _update_ui()
        if all(s["sunk"] for s in player_ships):
            state = "over"
            result = "You lose!"

def adjacent_unhit(r, c):
    dirs = [(-1, 0), (1, 0), (0, -1), (0, 1)]
    opts = []
    for dr, dc in dirs:
        nr, nc = r + dr, c + dc
        if nr < 0 or nr >= GRID_SIZE or nc < 0 or nc >= GRID_SIZE:
            continue
        if player_grid[nr][nc] == -2 or player_grid[nr][nc] == -3:
            continue
        opts.append((nr, nc))
    return opts

def enemy_fire():
    global enemy_hunt, enemy_last_hit, enemy_target_queue
    while True:
        if enemy_hunt:
            r = random.randint(0, GRID_SIZE - 1)
            c = random.randint(0, GRID_SIZE - 1)
            if player_grid[r][c] == -2 or player_grid[r][c] == -3:
                continue
            _enemy_shoot(r, c)
            return
        else:
            if len(enemy_target_queue) == 0:
                enemy_hunt = True
                continue
            cell = enemy_target_queue.pop(0)
            r, c = cell
            if player_grid[r][c] == -2 or player_grid[r][c] == -3:
                continue
            _enemy_shoot(r, c)
            return

def _enemy_shoot(r, c):
    global enemy_hunt, enemy_last_hit, enemy_target_queue
    if player_grid[r][c] >= 0:
        idx = player_grid[r][c]
        ship = player_ships[idx]
        for i, cell in enumerate(ship["cells"]):
            if cell[0] == r and cell[1] == c:
                ship["hits"][i] = True
                break
        player_grid[r][c] = -3
        sunk = check_sink(ship)
        if sunk:
            enemy_hunt = True
            enemy_target_queue = []
            enemy_last_hit = None
        else:
            enemy_hunt = False
            enemy_last_hit = (r, c)
            enemy_target_queue.extend(adjacent_unhit(r, c))
    else:
        player_grid[r][c] = -2

def on_update(dt):
    pass

def on_keydown(key):
    pass

def on_global_click(button, x, y):
    if button != 1:
        return
    if state == "place":
        startbtn = _o("StartBtn")
        if startbtn and x >= startbtn.x and x <= startbtn.x + startbtn.width and y >= startbtn.y and y <= startbtn.y + startbtn.height:
            start_play()
            return
    elif state == "play":
        for r in range(GRID_SIZE):
            for c in range(GRID_SIZE):
                name = "E_%d_%d" % (r, c)
                o = _o(name)
                if o and x >= o.x and x <= o.x + o.width and y >= o.y and y <= o.y + o.height:
                    player_fire(r, c)
                    return
        newbtn = _o("NewGameBtn")
        if newbtn and x >= newbtn.x and x <= newbtn.x + newbtn.width and y >= newbtn.y and y <= newbtn.y + newbtn.height:
            on_start()
            return
    elif state == "over":
        newbtn = _o("NewGameBtn")
        if newbtn and x >= newbtn.x and x <= newbtn.x + newbtn.width and y >= newbtn.y and y <= newbtn.y + newbtn.height:
            on_start()
            return
"""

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

    add_part(world, "PanelBG", 640, 0, GAME_WIDTH - 640, GAME_HEIGHT, (22, 22, 30), z=-4)
    add_part(world, "LeftBG", GRID_LEFT_PLAYER - 10, GRID_TOP - 10, TOTAL + 20, TOTAL + 20, (25, 28, 35), z=-3)
    add_part(world, "RightBG", GRID_LEFT_ENEMY - 10, GRID_TOP - 10, TOTAL + 20, TOTAL + 20, (25, 28, 35), z=-3)

    for r in range(GRID_SIZE):
        for c in range(GRID_SIZE):
            add_part(world, "P_%d_%d" % (r, c), GRID_LEFT_PLAYER + c * CELL + 1, GRID_TOP + r * CELL + 1, CELL - 2, CELL - 2, (90, 110, 150), z=0)
            add_part(world, "E_%d_%d" % (r, c), GRID_LEFT_ENEMY + c * CELL + 1, GRID_TOP + r * CELL + 1, CELL - 2, CELL - 2, (140, 160, 190), z=0)

    def label(name, x, y, w, h, text, size=14, color=(230, 230, 238), align="left", bg=None, alpha=0, visible=True, wrap=False):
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

    label("TitleLbl", 660, 20, 340, 40, "BATTLESHIP", 32, (250, 214, 120), align="center")
    label("FleetLbl", 660, GRID_TOP, 340, 20, "Your Fleet (Left) | Enemy Waters (Right)", 12, (160, 160, 175), align="center")
    label("StatusLbl", 660, GRID_TOP + 40, 340, 80, "Place phase", 13, (235, 235, 240), align="left", wrap=True)
    label("LogLbl", 660, GRID_TOP + 130, 340, 30, "", 12, (210, 210, 220), align="left")
    label("YourListLbl", 660, GRID_TOP + 170, 160, 140, "", 11, (200, 210, 230), align="left", wrap=True)
    label("EnemyListLbl", 840, GRID_TOP + 170, 160, 140, "", 11, (200, 210, 230), align="left", wrap=True)
    label("StartBtn", 660, GRID_TOP + 320, 340, 40, "START (Auto-Place)", 16, (255, 255, 255), align="center", bg=(72, 132, 210), alpha=235)
    label("NewGameBtn", 660, GRID_TOP + 370, 340, 40, "NEW GAME", 16, (255, 255, 255), align="center", bg=(90, 90, 105), alpha=235, visible=False)
    label("InstrLbl", 660, GRID_TOP + 420, 340, 120, "Click enemy cell to fire. Enemy shoots back. Hit=red, miss=light gray. Ships revealed when sunk.", 11, (150, 150, 168), align="left", wrap=True)

    ws = world.add_world_script(name="Battleship")
    ws.script = BATTLESHIP_SCRIPT

    world.gravity = 0.0
    return world


def main():
    os.makedirs("projects", exist_ok=True)
    world = build_world()
    out = os.path.join("projects", "Battleship.json")
    world.save(out)
    print("Saved project -> %s" % out)
    print("  %d objects, %d world script(s)" % (len(world.objects), len(world.world_scripts)))
    print("Play it:  python launcher.py   (click the Battleship card)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
