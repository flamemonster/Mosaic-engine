"""Build a demo of versioned save data and one-step migrations.

Run from the engine root with: python build_save_version_demo.py
The saved project appears in the Launcher as "Save Version Demo".
"""

import os

import pygame
from objects import Part
from ui_objects import UILabel
from world import World


PROJECT_NAME = "Save Version Demo"
OUT_PATH = os.path.join("projects", PROJECT_NAME + ".json")


SAVE_SCRIPT = r'''
def migrate_to_v1(data):
    data["gems"] = data.pop("coins", 0)
    data["tutorial_seen"] = False

def refresh_labels():
    world.find("Save Status").text = "Save version: " + str(save.get_version())
    world.find("Gem Count").text = "Saved gems: " + str(save.get("gems", 0))

def on_start():
    save.set_slot("Save Version Demo")
    if not save.has("coins") and not save.has("gems"):
        # Seed a v0 save so the migration can be seen on the first run.
        save.set("coins", 12)
    if save.get_version() < 1:
        if save.migrate(1, {1: migrate_to_v1}):
            print("Migrated the old coins field to gems")
        else:
            print("Save migration failed")
    refresh_labels()

def on_keydown(key):
    if key == "g":
        save.increment("gems", 1)
        refresh_labels()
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

    background = Part(name="Background", x=0, y=0, width=1020, height=628)
    background.color = (20, 27, 40)
    background.collidable = False
    background.z_index = -100
    world.objects.append(background)

    add_label(world, "Title", 38, 35, 820, 44,
              "SAVE VERSION LAB", 30, (237, 198, 118))
    add_label(world, "Explanation", 40, 90, 900, 50,
              "This project starts with old-style coins data, then migrates it to the current gems format.",
              17, (194, 210, 231))
    add_label(world, "Save Status", 80, 220, 850, 38,
              "Save version: Play to load or migrate the save", 24, (115, 193, 255))
    add_label(world, "Gem Count", 80, 270, 850, 38,
              "Saved gems: --", 24, (150, 224, 164))
    add_label(world, "Controls", 42, 390, 900, 40,
              "Press G to add a gem. Stop and Play again; the value persists in its own save slot.",
              17, (220, 198, 145))
    add_label(world, "CodeHint", 42, 468, 930, 44,
              "Open the World Script to see migrate_to_v1(data) and save.migrate(1, {1: migrate_to_v1}).",
              15, (168, 186, 211))

    manager = world.add_world_script(name="SaveManager")
    manager.script = SAVE_SCRIPT
    return world


def make_thumbnail():
    pygame.init()
    surface = pygame.Surface((320, 200))
    surface.fill((20, 27, 40))
    title_font = pygame.font.SysFont("Segoe UI", 24, bold=True)
    body_font = pygame.font.SysFont("Segoe UI", 15)
    surface.blit(title_font.render("SAVE VERSION LAB", True, (237, 198, 118)), (18, 24))
    surface.blit(body_font.render("Old coins data → migrated gems", True,
                                  (194, 210, 231)), (20, 78))
    surface.blit(body_font.render("Version 1     Saved gems: 12", True,
                                  (150, 224, 164)), (20, 112))
    pygame.draw.rect(surface, (47, 66, 91), (20, 154, 280, 20), border_radius=8)
    pygame.draw.rect(surface, (115, 193, 255), (20, 154, 205, 20), border_radius=8)
    pygame.image.save(surface, os.path.splitext(OUT_PATH)[0] + ".png")


def main():
    os.makedirs("projects", exist_ok=True)
    build_world().save(OUT_PATH)
    make_thumbnail()
    print(f"Saved {PROJECT_NAME} -> {OUT_PATH}")
    print("Open it from the Launcher and press Play.")


if __name__ == "__main__":
    main()
