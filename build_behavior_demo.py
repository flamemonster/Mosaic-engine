"""Build a demo of attaching one reusable behavior to several objects.

Run from the engine root with: python build_behavior_demo.py
The saved project appears in the Launcher as "Reusable Behaviors Demo".
"""

import os

from components import BehaviorComponent
from objects import Part
from ui_objects import UILabel
from world import World


PROJECT_NAME = "Reusable Behaviors Demo"
OUT_PATH = os.path.join("projects", PROJECT_NAME + ".json")
SPIN_BEHAVIOR = '''\
speed = prop("spin_speed", 60.0, "float", "Spin Speed (deg/s)")

def on_update(dt):
    self.rotation = (self.rotation + speed * dt) % 360
'''


def add_label(world, name, x, y, width, height, text, size, color):
    label = UILabel(name=name, x=x, y=y, width=width, height=height)
    label.text = text
    label.font_size = size
    label.text_color = color
    label.bold = True
    world.objects.append(label)
    return label


def build_world():
    world = World()
    world.gravity = 0
    behavior = world.add_behavior("Spin")
    behavior.script = SPIN_BEHAVIOR

    background = Part(name="Background", x=0, y=0, width=1020, height=628)
    background.color = (21, 28, 42)
    background.collidable = False
    background.z_index = -100
    world.objects.append(background)

    add_label(world, "Title", 38, 25, 800, 42,
              "REUSABLE BEHAVIORS", 29, (237, 198, 118))
    add_label(world, "Instructions", 40, 72, 920, 32,
              "These three objects all run game_behaviors/Spin.py, with a different speed each.",
              17, (192, 208, 230))

    examples = [
        (215, "Slow Spinner", 30.0, (98, 192, 255)),
        (510, "Medium Spinner", 90.0, (255, 177, 91)),
        (805, "Fast Spinner", 180.0, (190, 145, 255)),
    ]
    for x, name, speed, color in examples:
        marker = Part(name=name, x=x - 56, y=242, width=112, height=112)
        marker.shape = "triangle"
        marker.color = color
        marker.collidable = False
        marker.components.add(BehaviorComponent())
        marker.components[-1].behavior_name = "Spin"
        marker.props["spin_speed"] = {
            "value": speed,
            "type": "float",
            "label": "Spin Speed (deg/s)",
            "default": 60.0,
            "networked": False,
        }
        world.objects.append(marker)
        add_label(world, name + " Label", x - 100, 383, 200, 26,
                  name, 18, color)
        add_label(world, name + " Speed", x - 100, 411, 200, 24,
                  str(int(speed)) + " degrees / second", 14, (174, 190, 214))

    add_label(world, "HowTo", 40, 500, 920, 44,
              "To reuse it: add a Behavior component, set Behavior Asset to Spin, then tune Spin Speed under Script Properties.",
              15, (177, 195, 219))
    add_label(world, "EditTip", 40, 558, 920, 24,
              "Edit Spin in the Behaviors section; every attached object hot-reloads the shared script.",
              13, (122, 143, 171))
    return world


def main():
    os.makedirs("projects", exist_ok=True)
    os.makedirs("game_behaviors", exist_ok=True)
    build_world().save(OUT_PATH)
    print(f"Saved {PROJECT_NAME} -> {OUT_PATH}")
    print("Open it from the Launcher and press Play.")


if __name__ == "__main__":
    main()
