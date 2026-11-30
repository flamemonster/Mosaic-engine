"""Build a compact project demonstrating A* navigation and NPC agents.

Run from the engine root with: python build_navigation_demo.py
The saved project appears in the Launcher as "Navigation Demo".
"""

import os

from objects import Part
from ui_objects import UILabel
from world import World


PROJECT_NAME = "Navigation Demo"
OUT_PATH = os.path.join("projects", PROJECT_NAME + ".json")
WIDTH, HEIGHT = 1020, 628


PLAYER_SCRIPT = r'''
SPEED = 210.0

def on_update(dt):
    dx = int(input.key("d") or input.key("right")) - int(input.key("a") or input.key("left"))
    dy = int(input.key("s") or input.key("down")) - int(input.key("w") or input.key("up"))
    if dx and dy:
        dx *= 0.7071
        dy *= 0.7071
    if dx and world.has_line_of_sight(self.center_x, self.center_y,
                                      self.center_x + dx * SPEED * dt, self.center_y, ignore=self):
        self.x += dx * SPEED * dt
    if dy and world.has_line_of_sight(self.center_x, self.center_y,
                                      self.center_x, self.center_y + dy * SPEED * dt, ignore=self):
        self.y += dy * SPEED * dt
'''


NPC_SCRIPT = r'''
def on_start():
    wpoints = world.find_all_by_name("Waypoint")
    spoints = []
    for point in wpoints:
        spoints.append((point.x, point.y))
    global agent
    agent = world.create_navigation_agent(self, speed=105, cell_size=24,
                                           repath_interval=0.25)
    agent.set_patrol(spoints)

def on_update(dt):
    agent.update(dt)
'''


def add_part(world, name, x, y, width, height, color, collidable=False):
    obj = Part(name=name, x=x, y=y, width=width, height=height)
    obj.color = color
    obj.collidable = collidable
    world.objects.append(obj)
    return obj


def add_label(world, name, x, y, width, text, size, color):
    label = UILabel(name=name, x=x, y=y, width=width, height=size + 10)
    label.text = text
    label.font_size = size
    label.text_color = color
    world.objects.append(label)
    return label


def build_world():
    world = World()
    world.gravity = 0

    background = add_part(world, "Arena", 0, 0, WIDTH, HEIGHT,
                          (23, 32, 48), collidable=False)
    background.z_index = -100

    # A staggered set of walls leaves clear routes around both ends. The
    # patrol crosses the map, so it must route around these blocks.
    walls = [
        (345, 75, 42, 330),
        (345, 500, 42, 80),
        (530, 0, 42, 175),
        (530, 270, 42, 358),
        (690, 145, 42, 330),
    ]
    for i, (x, y, w, h) in enumerate(walls, start=1):
        add_part(world, f"Wall {i}", x, y, w, h, (67, 87, 112), collidable=True)

    player = add_part(world, "Player", 100, 285, 30, 30,
                      (90, 205, 255), collidable=False)
    player.script = PLAYER_SCRIPT

    npc = add_part(world, "Navigator", 810, 110, 28, 28,
                   (255, 158, 75), collidable=False)
    npc.script = NPC_SCRIPT

    # Patrol stops, rendered as small markers so the route has visible goals.
    for i, (x, y) in enumerate(((815, 112), (800, 500), (230, 500), (220, 112)), start=1):
        marker = add_part(world, f"Waypoint {i}", x - 5, y - 5, 10, 10,
                          (255, 216, 120), collidable=False)
        marker.shape = "circle"
        marker.z_index = 2

    add_label(world, "Title", 24, 16, 550, "NAVIGATION LAB", 30, (226, 239, 255))
    add_label(world, "Controls", 26, 58, 700,
              "Move with WASD / arrows. Watch the orange NPC path around the walls.",
              17, (175, 197, 221))
    add_label(world, "Legend", 26, 88, 450,
              "BLUE: you     ORANGE: A* patrol agent     GOLD: patrol points",
              15, (255, 216, 120))

    return world


def main():
    os.makedirs("projects", exist_ok=True)
    world = build_world()
    world.save(OUT_PATH)
    print(f"Saved {PROJECT_NAME} -> {OUT_PATH}")
    print("Open it from the Launcher and press Play.")


if __name__ == "__main__":
    main()
