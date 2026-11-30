"""Build a small project showing mass and surface friction.

Run from the engine root with: python build_physics_demo.py
Then open "Physics Lab" from the Launcher and press Play.
"""

import os

from components import ColliderComponent, PhysicsBodyComponent
from objects import Part
from ui_objects import UILabel
from world import World


PROJECT_NAME = "Physics Lab"
OUT_PATH = os.path.join("projects", PROJECT_NAME + ".json")
WIDTH, HEIGHT = 1020, 628


PUSHER_SCRIPT = r'''
def on_update(dt):
    right = input.key("right") or input.key("d")
    left = input.key("left") or input.key("a")
    self.velocity_x = (int(bool(right)) - int(bool(left))) * 260
'''


def add_part(world, name, x, y, width, height, color, collidable=False):
    part = Part(name=name, x=x, y=y, width=width, height=height)
    part.color = color
    part.collidable = collidable
    world.objects.append(part)
    return part


def add_label(world, name, x, y, width, height, text, size, color):
    label = UILabel(name=name, x=x, y=y, width=width, height=height)
    label.text = text
    label.font_size = size
    label.text_color = color
    label.bold = True
    world.objects.append(label)
    return label


def add_body(part, mass, friction):
    part.physics_enabled = True
    body = PhysicsBodyComponent()
    body.mass = mass
    body.friction = friction
    part.components.add(body)
    return body


def add_surface(part, friction):
    collider = ColliderComponent()
    collider.friction = friction
    part.components.add(collider)


def add_lane(world, floor_y, label, mass, floor_friction, target_color):
    floor = add_part(world, label + " Floor", 34, floor_y, 952, 18,
                     (72, 88, 112), collidable=True)
    add_surface(floor, floor_friction)

    pusher = add_part(world, label + " Pusher", 126, floor_y - 40,
                      36, 36, (81, 190, 255), collidable=True)
    pusher.script = PUSHER_SCRIPT
    add_body(pusher, mass=1.0, friction=0.6)

    target = add_part(world, label + " Target", 590, floor_y - 40,
                      40, 36, target_color, collidable=True)
    add_body(target, mass=mass, friction=0.9)
    return target


def build_world():
    world = World()
    world.gravity = 800
    world.gravity_x = 0

    background = add_part(world, "Background", 0, 0, WIDTH, HEIGHT,
                          (20, 27, 40))
    background.z_index = -100

    add_label(world, "Title", 28, 14, 600, 38,
              "PHYSICS LAB", 28, (237, 199, 112))
    add_label(world, "Controls", 30, 52, 920, 26,
              "Hold D / Right to push all four targets. Release to compare how far they slide.",
              16, (196, 211, 232))

    lanes = [
        (214, "MASS 1  |  LIGHT TARGET (mass 0.5)", 0.5, 0.35,
         (255, 175, 91)),
        (324, "MASS 2  |  HEAVY TARGET (mass 8)", 8.0, 0.35,
         (255, 116, 105)),
        (434, "FRICTION 1  |  SLIPPERY SURFACE (0.05)", 1.0, 0.05,
         (142, 224, 160)),
        (544, "FRICTION 2  |  GRIPPY SURFACE (1.0)", 1.0, 1.0,
         (195, 151, 255)),
    ]

    for floor_y, title, mass, surface_friction, color in lanes:
        add_label(world, title + " Label", 38, floor_y - 78, 790, 24,
                  title, 16, color)
        add_lane(world, floor_y, title.split("|")[0].strip(), mass,
                 surface_friction, color)

    add_label(world, "Legend", 820, 52, 170, 24,
              "BLUE = pusher", 14, (130, 205, 255))
    return world


def main():
    os.makedirs("projects", exist_ok=True)
    build_world().save(OUT_PATH)
    print(f"Saved {PROJECT_NAME} -> {OUT_PATH}")
    print("Open it from the Launcher and press Play.")


if __name__ == "__main__":
    main()
