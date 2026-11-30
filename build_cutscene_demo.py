"""Build a scripted cutscene timeline and its destination scene.

Run from the engine root with: python build_cutscene_demo.py
Open "Cutscene Timeline Demo" from the Launcher and press Play.
"""

import os

from objects import Part
from ui_objects import UILabel, UIPanel
from world import World


DEMO_NAME = "Cutscene Timeline Demo"
NEXT_NAME = "Cutscene Arrival"


PLAYER_SCRIPT = r'''
def on_update(dt):
    if world.input_locked:
        return
    dx = int(input.key("d") or input.key("right")) - int(input.key("a") or input.key("left"))
    dy = int(input.key("s") or input.key("down")) - int(input.key("w") or input.key("up"))
    if dx and dy:
        dx *= 0.7071
        dy *= 0.7071
    self.x += dx * 190 * dt
    self.y += dy * 190 * dt
'''


DIRECTOR_SCRIPT = r'''
def guide_line():
    world.camera.follow_target = "Guide"
    world.find("DialogueText").text = "The old bridge is still standing. We can reach the gate before nightfall."
    world.find("DialoguePanel").visible = True
    world.find("Cutscene State").text = "BEAT 1  ·  THE GUIDE SPEAKS"

def hero_line():
    world.camera.follow_target = "Player"
    world.find("DialogueText").text = "Then let's move. The road behind us is no longer safe."
    world.find("Cutscene State").text = "BEAT 2  ·  THE CAMERA FOLLOWS THE HERO"
    tween("Guide", "x", 505, 1.5, "ease_inout")
    tween("Player", "x", 625, 1.8, "ease_inout")

def gate_line():
    world.camera.follow_target = "Gate"
    world.find("DialogueText").text = "The gate opens. Press Space any time to skip the rest of this scene."
    world.find("Cutscene State").text = "BEAT 3  ·  THE NEXT SCENE IS READY"
    world.play_avatar_animation("Wave", loop=False)
    tween("Gate", "rotation", -68, 1.2, "ease_inout")
    tween("Gate Glow", "rotation", -68, 1.2, "ease_inout")

def offer_route():
    world.find("DialoguePanel").visible = False
    world.find("Cutscene State").text = "CHOOSE WHAT THE PARTY DOES NEXT"
    world.show_dialogue_choices(
        "The bridge is unstable, but the forest path is longer. Which route do you take?",
        [("bridge", "Cross the old bridge"),
         ("forest", "Take the forest path")])

def on_dialogue_choice(button_name):
    choice = world.get_dialogue_choice(button_name)
    world.hide_dialogue_choices()
    world.stop_avatar_animation()
    world.loading_bg = (13, 20, 35)
    if choice == "bridge":
        world.loading_text = "Crossing the old bridge..."
        world.load_scene("Cutscene Arrival", loading_time=2.4,
                         data={"chapter": 2,
                               "message": "You chose the bridge. The party reached the far side."})
    elif choice == "forest":
        world.loading_text = "Following the forest path..."
        world.load_scene("Cutscene Forest", loading_time=2.4,
                         data={"chapter": 2,
                               "message": "You chose the forest. The party found a quiet trail."})

def on_start():
    global timeline
    world.input_locked = True
    world.set_letterbox(True, 0.12)
    timeline = CutsceneTimeline()
    timeline.at(0.0, guide_line)
    timeline.at(2.8, hero_line)
    timeline.at(5.5, gate_line)
    timeline.at(7.8, offer_route)
    timeline.start()

def on_update(dt):
    timeline.update(dt)

def on_keydown(key):
    if key == "space" and timeline.is_playing:
        timeline.skip()
'''


ARRIVAL_SCRIPT = r'''
def on_start():
    data = world.scene_data or {}
    label = world.find("Arrival Story")
    label.text = data.get("message", "The journey continues.")
    world.set_letterbox(True, 0.12)
    world.fade_in(duration=0.7)
'''


def add_part(world, name, x, y, width, height, color, collidable=False):
    obj = Part(name=name, x=x, y=y, width=width, height=height)
    obj.color = color
    obj.collidable = collidable
    world.objects.append(obj)
    return obj


def add_label(world, name, x, y, width, height, text, size, color):
    label = UILabel(name=name, x=x, y=y, width=width, height=height)
    label.text = text
    label.font_size = size
    label.text_color = color
    label.bold = True
    world.objects.append(label)
    return label


def build_demo():
    world = World()
    world.gravity = 0
    bg = add_part(world, "Valley", 0, 0, 1400, 850, (28, 45, 57))
    bg.z_index = -100
    hills = add_part(world, "Far Hills", 0, 0, 1400, 220, (39, 65, 74))
    hills.z_index = -90
    road = add_part(world, "Road", 0, 505, 1400, 110, (71, 66, 58))
    road.z_index = -80

    guide = add_part(world, "Guide", 325, 420, 36, 58, (229, 182, 103))
    hero = add_part(world, "Player", 450, 425, 36, 58, (102, 184, 231))
    gate = add_part(world, "Gate", 930, 330, 54, 180, (166, 143, 103))
    gate.collidable = True
    add_part(world, "Gate Glow", 945, 350, 24, 140, (245, 206, 129))

    add_label(world, "Title", 30, 18, 680, 44,
              "CUTSCENE TIMELINE", 28, (244, 215, 158))
    add_label(world, "Help", 32, 61, 880, 28,
              "Your avatar walks and waves. At the end, choose the bridge or forest path.",
              16, (208, 221, 231))
    add_label(world, "Cutscene State", 32, 98, 760, 28,
              "CUTSCENE STARTING", 16, (240, 190, 120))

    panel = UIPanel(name="DialoguePanel", x=160, y=482, width=700, height=112)
    panel.bg_color = (16, 22, 32)
    panel.alpha = 238
    panel.border_color = (215, 174, 100)
    panel.border_width = 2
    panel.draggable = False
    panel.visible = False
    world.objects.append(panel)
    text = add_label(world, "DialogueText", 16, 16, 664, 74, "", 17,
                     (244, 238, 222))
    text.wrap = True
    text.parent_panel = panel.name
    panel.add_child(text.name)

    director = add_part(world, "Cutscene Director", 30, 30, 1, 1,
                        (0, 0, 0))
    director.visible = False
    director.collidable = False
    director.script = DIRECTOR_SCRIPT
    hero.script = PLAYER_SCRIPT
    world.use_player_avatar = True
    neutral = {"head": 0, "torso": 0, "left_arm": 0, "right_arm": 0,
               "left_leg": 0, "right_leg": 0}
    world.avatar_animations = [
        {"name": "Idle", "duration": 1.0, "loop": True,
         "keyframes": [{"time": 0.0, "pose": neutral},
                       {"time": 1.0, "pose": neutral}]},
        {"name": "Walk", "duration": 0.6, "loop": True,
         "keyframes": [
             {"time": 0.0, "pose": dict(neutral, left_arm=-24, right_arm=24,
                                         left_leg=24, right_leg=-24)},
             {"time": 0.3, "pose": neutral},
             {"time": 0.6, "pose": dict(neutral, left_arm=24, right_arm=-24,
                                         left_leg=-24, right_leg=24)},
         ]},
        {"name": "Wave", "duration": 0.9, "loop": False,
         "keyframes": [
             {"time": 0.0, "pose": neutral},
             {"time": 0.15, "pose": dict(neutral, right_arm=-75)},
             {"time": 0.32, "pose": dict(neutral, right_arm=-25)},
             {"time": 0.49, "pose": dict(neutral, right_arm=-75)},
             {"time": 0.66, "pose": dict(neutral, right_arm=-25)},
             {"time": 0.9, "pose": neutral},
         ]},
    ]
    return world


def build_destination(headline, story, background_color):
    world = World()
    world.gravity = 0
    bg = add_part(world, "Arrival Background", 0, 0, 1100, 700,
                  background_color)
    bg.z_index = -100
    add_part(world, "Arrival Ground", 0, 450, 1100, 150, (68, 78, 62))
    add_part(world, "Arrival Hero", 430, 360, 38, 62, (102, 184, 231))
    add_part(world, "Arrival Guide", 490, 360, 38, 62, (229, 182, 103))
    add_label(world, "Arrival Title", 80, 90, 900, 70,
              headline, 32, (244, 215, 158))
    add_label(world, "Arrival Story", 80, 170, 900, 50,
              story, 20, (220, 229, 228))
    world.add_world_script(name="Arrival Story")
    world.world_scripts[-1].script = ARRIVAL_SCRIPT
    return world


def main():
    os.makedirs("projects", exist_ok=True)
    build_demo().save(os.path.join("projects", DEMO_NAME + ".json"))
    build_destination("THE BRIDGE", "The party reached the far side.",
                      (26, 47, 52)).save(
        os.path.join("projects", NEXT_NAME + ".json"))
    build_destination("THE FOREST PATH", "The party found a quiet trail.",
                      (29, 48, 41)).save(
        os.path.join("projects", "Cutscene Forest.json"))

    # The arrival scene is available through the project manager and
    # world.load_scene(), but stays out of the launcher's list of games.
    from project_manager import ProjectManager
    pm = ProjectManager()
    pm.mark_as_scene(NEXT_NAME, True)
    pm.mark_as_scene("Cutscene Forest", True)
    print(f"Saved {DEMO_NAME} and its two branch scenes.")
    print("Open the demo from the Launcher and press Play.")


if __name__ == "__main__":
    main()
