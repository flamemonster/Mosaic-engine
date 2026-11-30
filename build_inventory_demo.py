"""Build a small, persistent item-inventory demo.

Run from the engine root with: python build_inventory_demo.py
Open "Inventory Demo" from the Launcher and press Play.
"""

import os

from objects import Part
from ui_objects import UIButton, UILabel, UIPanel
from world import World


PROJECT_NAME = "Inventory Demo"
OUT_PATH = os.path.join("projects", PROJECT_NAME + ".json")


INVENTORY_SCRIPT = r'''
def refresh():
    rows = []
    for stack in bag.get_items():
        rows.append(stack["item"] + "  x" + str(stack["quantity"]))
    if not rows:
        rows = ["(empty)"]
    world.find("Bag Contents").text = "\n".join(rows)
    world.find("Bag Slots").text = "Slots used: " + str(bag.used_slots) + "/" + str(bag.capacity)
    world.find("Bag Status").text = notice

def on_start():
    global bag, notice
    save.set_slot("Inventory Demo")
    if save.has("bag"):
        bag = Inventory.from_dict(save.get("bag"))
    else:
        bag = Inventory(capacity=4, stack_limit=3)
        bag.add("Key", 1)
        save.set("bag", bag.to_dict())
    notice = "Items save automatically in this demo slot."
    refresh()

def on_button_click(button_name):
    global notice
    if button_name == "Collect Gem":
        notice = "Gem collected." if bag.add("Gem") else "Bag is full."
    elif button_name == "Collect Potion":
        notice = "Potion collected." if bag.add("Potion") else "Bag is full."
    elif button_name == "Collect Key":
        notice = "Key collected." if bag.add("Key") else "Bag is full."
    elif button_name == "Use Key":
        notice = "Key used." if bag.remove("Key") else "You have no key."
    elif button_name == "Clear Inventory":
        bag.clear()
        notice = "Inventory cleared."
    save.set("bag", bag.to_dict())
    refresh()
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

    bg = Part(name="Inventory Background", x=0, y=0,
              width=1020, height=628)
    bg.color = (23, 31, 44)
    bg.collidable = False
    bg.z_index = -100
    world.objects.append(bg)

    add_label(world, "Inventory Title", 34, 24, 800, 44,
              "INVENTORY LAB", 30, (231, 203, 143))
    add_label(world, "Inventory Help", 36, 70, 900, 28,
              "Collect items, fill the slots, and stop/play again to see saved contents.",
              16, (196, 211, 228))

    panel = UIPanel(name="Inventory Panel", x=80, y=126,
                    width=860, height=420)
    panel.title = "Backpack"
    panel.bg_color = (18, 25, 37)
    panel.border_color = (105, 137, 172)
    panel.border_width = 2
    panel.border_radius = 8
    panel.draggable = False
    world.objects.append(panel)

    contents = add_label(world, "Bag Contents", 20, 20, 390, 220,
                         "(empty)", 22, (239, 235, 220))
    contents.wrap = True
    contents.parent_panel = panel.name
    panel.add_child(contents.name)

    slots = add_label(world, "Bag Slots", 440, 22, 360, 38,
                      "Slots used: 0/4", 18, (119, 200, 235))
    slots.parent_panel = panel.name
    panel.add_child(slots.name)

    status = add_label(world, "Bag Status", 440, 63, 360, 48,
                       "Items save automatically in this demo slot.", 14,
                       (163, 207, 163))
    status.wrap = True
    status.parent_panel = panel.name
    panel.add_child(status.name)

    actions = [
        ("Collect Gem", 20, 230, (72, 105, 143)),
        ("Collect Potion", 414, 230, (83, 118, 94)),
        ("Collect Key", 20, 278, (132, 103, 57)),
        ("Use Key", 414, 278, (113, 79, 79)),
        ("Clear Inventory", 20, 326, (75, 75, 92)),
    ]
    for name, x, y, color in actions:
        button = UIButton(name=name, x=x, y=y, width=370, height=42)
        button.text = name
        button.color = color
        button.hover_color = tuple(min(255, c + 22) for c in color)
        button.press_color = tuple(max(0, c - 18) for c in color)
        button.border_color = (160, 175, 194)
        button.parent_panel = panel.name
        panel.add_child(button.name)
        world.objects.append(button)

    manager = world.add_world_script(name="Inventory Manager")
    manager.script = INVENTORY_SCRIPT
    return world


def main():
    os.makedirs("projects", exist_ok=True)
    build_world().save(OUT_PATH)
    print(f"Saved {PROJECT_NAME} -> {OUT_PATH}")
    print("Open it from the Launcher and press Play.")


if __name__ == "__main__":
    main()
