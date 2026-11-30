"""Build a playable animation and UI controls demo project."""

import os

from animation import AnimationClip, ImageSequence
from objects import Part, Sprite
from ui_objects import UILabel, UICheckbox, UIDropdown, UIPanel
from world import World


PROJECT_NAME = "Animation UI Demo"
OUT_PATH = os.path.join("projects", PROJECT_NAME + ".json")
WIDTH, HEIGHT = 1020, 628


PLAYER_SCRIPT = r'''
SPEEDS = {"Slow": 90, "Normal": 150, "Fast": 220}
step_count = 0

def on_start():
    self.animator.add_transition("move", "Walk", from_clip="Idle")
    self.animator.add_transition("stop", "Idle", from_clip="Walk")
    self.animator.add_event("Walk", 0, "step")
    self.animator.add_event("Walk", 4, "step")

def on_update(dt):
    dx = int(input.key("right") or input.key("d")) - int(input.key("left") or input.key("a"))
    dy = int(input.key("down") or input.key("s")) - int(input.key("up") or input.key("w"))
    if dx and dy:
        dx *= 0.7071
        dy *= 0.7071

    self.animator.trigger("move" if dx or dy else "stop")
    speed_name = world.find("Speed").value
    speed = SPEEDS.get(speed_name, 150)
    self.x = max(20, min(850, self.x + dx * speed * dt))
    self.y = max(90, min(520, self.y + dy * speed * dt))

def on_animation_event(clip_name, frame, event_name):
    global step_count
    if event_name == "step" and world.find("ShowEvents").value:
        step_count += 1
        world.find("EventLog").text = "Frame event: " + clip_name + " / " + str(frame)
        world.find("StepCount").text = "Step events: " + str(step_count)
'''


def add_label(world, name, x, y, width, height, text, size=18, color=(230, 235, 245)):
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

    bg = Part(name="Background", x=0, y=0, width=WIDTH, height=HEIGHT)
    bg.color = (25, 31, 44)
    bg.z_index = -20
    bg.collidable = False
    world.objects.append(bg)

    # A simple frame around the play area makes the movement bounds visible.
    for name, x, y, w, h in [
        ("Top Edge", 16, 74, 880, 4), ("Bottom Edge", 16, 548, 880, 4),
        ("Left Edge", 16, 74, 4, 478), ("Right Edge", 892, 74, 4, 478),
    ]:
        edge = Part(name=name, x=x, y=y, width=w, height=h)
        edge.color = (70, 83, 106)
        edge.collidable = False
        edge.z_index = -5
        world.objects.append(edge)

    player = Sprite(name="Animated Player", x=360, y=280, width=128, height=128)
    idle = ImageSequence(folder=os.path.join("assets", "idle"))
    walk = ImageSequence(folder=os.path.join("assets", "down"))
    player.animator.add_clip(AnimationClip("Idle", idle, list(range(8)), fps=5, loop=True))
    player.animator.add_clip(AnimationClip("Walk", walk, list(range(8)), fps=10, loop=True))
    player.script = PLAYER_SCRIPT
    world.objects.append(player)

    add_label(world, "Title", 26, 18, 600, 38,
              "ANIMATION + UI DEMO", size=28, color=(238, 218, 160))
    add_label(world, "Controls", 26, 52, 840, 24,
              "Move with WASD / arrows. Idle and Walk transition automatically.",
              size=16, color=(190, 205, 228))

    panel = UIPanel(name="ControlsPanel", x=650, y=116, width=300, height=270)
    panel.title = "Controls"
    panel.layout = "vbox"
    panel.gap = 8
    panel.padding = 12
    panel.draggable = False
    world.objects.append(panel)

    speed_label = add_label(world, "SpeedLabel", 0, 0, 260, 26,
                            "Movement speed", size=16)
    speed_label.parent_panel = panel.name
    panel.add_child(speed_label.name)

    speed = UIDropdown(name="Speed", x=0, y=0, width=260, height=34)
    speed.options = ["Slow", "Normal", "Fast"]
    speed.selected_index = 1
    speed.parent_panel = panel.name
    world.objects.append(speed)
    panel.add_child(speed.name)

    show_events = UICheckbox(name="ShowEvents", x=0, y=0, width=260, height=30)
    show_events.text = "Show animation frame events"
    show_events.value = True
    show_events.parent_panel = panel.name
    world.objects.append(show_events)
    panel.add_child(show_events.name)

    event_log = add_label(world, "EventLog", 0, 0, 260, 42,
                          "Frame event: waiting", size=15,
                          color=(255, 220, 145))
    event_log.parent_panel = panel.name
    panel.add_child(event_log.name)

    step_count = add_label(world, "StepCount", 0, 0, 260, 28,
                           "Step events: 0", size=15,
                           color=(185, 225, 200))
    step_count.parent_panel = panel.name
    panel.add_child(step_count.name)

    add_label(world, "FeatureNote", 660, 384, 290, 82,
              "Transitions and frame events are set on the sprite's script.\n"
              "Try hiding the event label or changing speed.",
              size=15, color=(180, 193, 215))
    return world


def main():
    os.makedirs("projects", exist_ok=True)
    world = build_world()
    world.save(OUT_PATH)
    print(f"Saved {PROJECT_NAME} -> {OUT_PATH}")
    print("Open it from the Launcher and press Play.")


if __name__ == "__main__":
    main()
