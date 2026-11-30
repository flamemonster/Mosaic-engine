"""Build a small project demonstrating reusable, reactive behavior trees.

Run from the engine root with: python build_behavior_tree_demo.py
Open "Behavior Tree Demo" from the Launcher and move with WASD / arrows.
"""

import os

from objects import Part
from ui_objects import UILabel
from world import World


PROJECT_NAME = "Behavior Tree Demo"
OUT_PATH = os.path.join("projects", PROJECT_NAME + ".json")
WIDTH, HEIGHT = 1020, 628


PLAYER_SCRIPT = r'''
SPEED = 220

def on_update(dt):
    dx = int(input.key("d") or input.key("right")) - int(input.key("a") or input.key("left"))
    dy = int(input.key("s") or input.key("down")) - int(input.key("w") or input.key("up"))
    if dx and dy:
        dx *= 0.7071
        dy *= 0.7071
    if dx and world.has_line_of_sight(self.center_x, self.center_y,
                                      self.center_x + dx * SPEED * dt,
                                      self.center_y, ignore=self):
        self.x += dx * SPEED * dt
    if dy and world.has_line_of_sight(self.center_x, self.center_y,
                                      self.center_x,
                                      self.center_y + dy * SPEED * dt, ignore=self):
        self.y += dy * SPEED * dt
'''


GUARD_SCRIPT = r'''
def can_see_player(dt):
    return (player is not None
            and self.distance_to(player) < 300
            and world.has_line_of_sight(self.center_x, self.center_y,
                                        player.center_x, player.center_y,
                                        ignore=self))

def chase_player(dt):
    global mode
    if mode != "chase":
        mode = "chase"
        agent.chase(player, max_distance=300)
    agent.update(dt)
    return BehaviorTree.RUNNING

def patrol(dt):
    global mode
    if mode != "patrol":
        mode = "patrol"
        agent.set_patrol(patrol_points)
    agent.update(dt)
    return BehaviorTree.RUNNING

def on_start():
    global player, agent, patrol_points, mode, tree
    player = world.find("Player")
    patrol_points = []
    for point in world.find_all_by_name("Patrol Point"):
        patrol_points.append((point.x, point.y))

    agent = world.create_navigation_agent(self, speed=110, cell_size=24,
                                          repath_interval=0.2,
                                          clearance=12)
    mode = "patrol"
    agent.set_patrol(patrol_points)

    # If the guard can see the player, chase. Otherwise patrol the markers.
    tree = BehaviorTree(BehaviorTree.selector(
        BehaviorTree.sequence(
            BehaviorTree.condition(can_see_player),
            BehaviorTree.action(chase_player)),
        BehaviorTree.action(patrol)))

def on_update(dt):
    tree.update(dt)
    label = world.find("Guard State")
    if label:
        label.text = "Guard behavior: " + mode.upper()
'''


def add_part(world, name, x, y, width, height, color, collidable=False):
    obj = Part(name=name, x=x, y=y, width=width, height=height)
    obj.color = color
    obj.collidable = collidable
    world.objects.append(obj)
    return obj


def add_label(world, name, x, y, width, height, text, size, color):
    obj = UILabel(name=name, x=x, y=y, width=width, height=height)
    obj.text = text
    obj.font_size = size
    obj.text_color = color
    obj.bold = True
    world.objects.append(obj)
    return obj


def build_world():
    world = World()
    world.gravity = 0

    bg = add_part(world, "Arena", 0, 0, WIDTH, HEIGHT,
                  (22, 30, 43), collidable=False)
    bg.z_index = -100

    for name, x, y, w, h in (
        ("Wall 1", 340, 90, 45, 280),
        ("Wall 2", 340, 465, 45, 100),
        ("Wall 3", 575, 0, 45, 185),
        ("Wall 4", 575, 285, 45, 343),
    ):
        add_part(world, name, x, y, w, h, (70, 88, 112), collidable=True)

    player = add_part(world, "Player", 100, 290, 28, 28,
                      (82, 198, 255), collidable=False)
    player.script = PLAYER_SCRIPT
    guard = add_part(world, "Guard", 820, 105, 30, 30,
                     (255, 154, 74), collidable=False)
    guard.script = GUARD_SCRIPT

    for i, (x, y) in enumerate(((820, 110), (790, 505), (220, 505), (215, 115)), 1):
        point = add_part(world, f"Patrol Point {i}", x - 5, y - 5, 10, 10,
                         (255, 216, 120), collidable=False)
        point.shape = "circle"
        point.z_index = 2

    add_label(world, "Title", 28, 16, 700, 42,
              "BEHAVIOR TREE LAB", 30, (228, 205, 148))
    add_label(world, "Instructions", 30, 63, 850, 30,
              "Move with WASD / arrows. Break line of sight behind walls to escape.",
              17, (190, 207, 226))
    add_label(world, "Tree Flow", 30, 98, 850, 28,
              "Selector: [can see? → chase] → patrol", 16, (255, 216, 120))
    add_label(world, "Guard State", 30, 132, 440, 28,
              "Guard behavior: PATROL", 18, (255, 166, 92))
    return world


def main():
    os.makedirs("projects", exist_ok=True)
    build_world().save(OUT_PATH)
    print(f"Saved {PROJECT_NAME} -> {OUT_PATH}")
    print("Open it from the Launcher and press Play.")


if __name__ == "__main__":
    main()
