"""Build a small demo of project localization and language switching.

Run from the engine root with: python build_localization_demo.py
Open "Localization Demo" from the Launcher and press Play.
"""

import os

from ui_objects import UIButton, UILabel
from world import World


PROJECT_NAME = "Localization Demo"
OUT_PATH = os.path.join("projects", PROJECT_NAME + ".json")

SCRIPT = r'''
def on_start():
    world.localize_ui("Title", "title")
    world.localize_ui("Message", "message")
    world.localize_ui("English", "english")
    world.localize_ui("Spanish", "spanish")
    world.localize_ui("French", "french")
    world.language = "en"
    update_status()

def update_status():
    world.find("Status").text = world.translate("status", language=world.language)

def on_button_click(name):
    languages = {"English": "en", "Spanish": "es", "French": "fr"}
    if name in languages:
        world.set_language(languages[name])
        update_status()
'''


def add_label(world, name, x, y, width, height, text, size, color, bold=False):
    label = UILabel(name=name, x=x, y=y, width=width, height=height)
    label.text, label.font_size, label.text_color, label.bold = text, size, color, bold
    world.objects.append(label)
    return label


def build_world():
    world = World()
    world.gravity = 0
    world.translations = {
        "en": {
            "title": "Localization Demo",
            "message": "Switch languages while the game is running.",
            "english": "English", "spanish": "Spanish", "french": "French",
            "status": "Current language: {language}",
        },
        "es": {
            "title": "Demostración de idiomas",
            "message": "Cambia el idioma mientras el juego está abierto.",
            "english": "Inglés", "spanish": "Español", "french": "Francés",
            "status": "Idioma actual: {language}",
        },
        "fr": {
            "title": "Démo de traduction",
            "message": "Changez de langue pendant le jeu.",
            "english": "Anglais", "spanish": "Espagnol", "french": "Français",
            "status": "Langue actuelle : {language}",
        },
    }
    add_label(world, "Title", 100, 80, 820, 62, "Localization Demo", 34,
              (233, 208, 150), True)
    add_label(world, "Message", 100, 155, 820, 44,
              "Switch languages while the game is running.", 19,
              (195, 210, 231))
    add_label(world, "Status", 100, 390, 820, 44, "Current language: en",
              20, (159, 214, 176), True)
    for name, x, color in (
            ("English", 100, (67, 102, 142)),
            ("Spanish", 370, (126, 82, 69)),
            ("French", 640, (91, 86, 145))):
        button = UIButton(name=name, x=x, y=250, width=230, height=62)
        button.text, button.color = name, color
        button.hover_color = tuple(min(255, c + 22) for c in color)
        button.press_color = tuple(max(0, c - 18) for c in color)
        world.objects.append(button)
    world.add_world_script(name="Localization Demo").script = SCRIPT
    return world


def main():
    os.makedirs("projects", exist_ok=True)
    build_world().save(OUT_PATH)
    print(f"Saved {PROJECT_NAME} -> {OUT_PATH}")
    print("Open it from the Launcher and press Play.")


if __name__ == "__main__":
    main()
