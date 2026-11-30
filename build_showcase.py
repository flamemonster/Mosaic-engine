"""Build Feature Frontier, a playable tour of the 2D engine's core systems.

Run with: python build_showcase.py
"""
import os

from world import World
from objects import Part, Camera
from ui_objects import UILabel, UIBar
from components import (AudioSourceComponent, ColliderComponent,
                        LightComponent, PhysicsBodyComponent, TagComponent)

OUT_PATH = os.path.join("projects", "Feature Frontier.json")
W, H = 2400, 628

PLAYER = r'''
grounded = 0.0
spawn_x = 80.0
spawn_y = 490.0
speed = 0.0

def on_start():
    global spawn_x, spawn_y
    spawn_x, spawn_y = self.x, self.y

def on_keydown(key):
    if key in ("space", "w", "up") and grounded > 0:
        self.velocity_y = -470.0
    if key in ("e", "interact"):
        emit("interact")

def on_collision_stay(other, side):
    global grounded
    if side == "bottom" and not other.has_tag("enemy"):
        grounded = 0.12

def on_collision_enter(other, side):
    if other.has_tag("enemy"):
        if side == "bottom":
            self.velocity_y = -390.0
            emit("score_add", 50)
            destroy(other)
        else:
            emit("hurt")

def on_respawn():
    self.x, self.y = spawn_x, spawn_y
    self.velocity_x = 0.0
    self.velocity_y = 0.0

def on_update(dt):
    global grounded, speed
    grounded = max(0.0, grounded - dt)
    left = input.key("left") or input.key("a")
    right = input.key("right") or input.key("d")
    direction = (1 if right else 0) - (1 if left else 0)
    speed = self.velocity_x
    if direction:
        speed += direction * 2200.0 * dt
        speed = max(-300.0, min(300.0, speed))
    elif grounded > 0:
        speed *= max(0.0, 1.0 - 12.0 * dt)
    self.velocity_x = speed
    if self.y > 760:
        emit("hurt")
'''

PICKUP = r'''
def on_trigger_enter(other, side):
    if other.has_tag("player"):
        emit("score_add", 25)
        emit("pickup", self.x, self.y)
        destroy(self)
'''

ENEMY = r'''
direction = 1
def on_update(dt):
    global direction
    self.x += direction * 72.0 * dt
    if self.x < self.props["left"]:
        self.x = self.props["left"]
        direction = 1
    if self.x > self.props["right"]:
        self.x = self.props["right"]
        direction = -1
'''

CHECKPOINT = r'''
def on_trigger_enter(other, side):
    if other.has_tag("player"):
        game.set("checkpoint_x", self.x)
        game.set("checkpoint_y", self.y - 55)
        emit("message", "CHECKPOINT SAVED")
'''

SWITCH = r'''
def on_trigger_enter(other, side):
    if other.has_tag("player"):
        game.set("near_switch", True)
        emit("message", "Press E to open the energy gate")
def on_trigger_exit(other, side):
    if other.has_tag("player"):
        game.set("near_switch", False)
'''

EXIT = r'''
def on_trigger_enter(other, side):
    if other.has_tag("player"):
        emit("message", "BEACON REACHED — YOU FOUND THE FRONTIER")
'''

MANAGER = r'''
def on_start():
    game.set("score", 0)
    game.set("lives", 3)
    game.set("near_switch", False)
    game.set("gate_open", False)
    game.set("checkpoint_x", 80.0)
    game.set("checkpoint_y", 490.0)
    best = save.get("feature_frontier_best", 0)
    world.find("Best").text = "BEST  " + str(best)

def on_score_add(amount):
    score = game.get("score", 0) + int(amount)
    game.set("score", score)
    world.find("Score").text = "SHARDS  " + str(score)
    if score > save.get("feature_frontier_best", 0):
        save.set("feature_frontier_best", score)
        world.find("Best").text = "BEST  " + str(score)
    world.find("Camera").shake_intensity = 2.5

def on_pickup(x, y):
    world.find("Toast").text = "+25  ENERGY SHARD"
    world.find("Toast").visible = True
    after(0.9, hide_toast)

def hide_toast():
    world.find("Toast").visible = False

def on_message(text):
    world.find("Hint").text = text
    after(2.5, restore_hint)

def restore_hint():
    world.find("Hint").text = "A/D MOVE    SPACE JUMP    E INTERACT"

def on_interact():
    if game.get("near_switch", False) and not game.get("gate_open", False):
        game.set("gate_open", True)
        gate = world.find("EnergyGate")
        gate.visible = False
        gate.collidable = False
        emit("message", "GATE OPEN — KEEP EXPLORING")

def on_hurt():
    lives = game.get("lives", 3) - 1
    game.set("lives", lives)
    world.find("Lives").text = "VITALS  " + "◆ " * max(0, lives)
    world.find("Camera").shake_intensity = 9.0
    if lives <= 0:
        game.set("lives", 3)
        game.set("score", 0)
        world.find("Score").text = "SHARDS  0"
        world.find("Lives").text = "VITALS  ◆ ◆ ◆"
        game.set("checkpoint_x", 80.0)
        game.set("checkpoint_y", 490.0)
    player = world.find("Player")
    player.x = game.get("checkpoint_x", 80.0)
    player.y = game.get("checkpoint_y", 490.0)
    player.velocity_x = 0.0
    player.velocity_y = 0.0
'''


def tag(obj, *values):
    c = TagComponent()
    for i, value in enumerate(values[:3]):
        setattr(c, "tag" if i == 0 else "tag" + str(i + 1), value)
    obj.components.add(c)


def trigger(obj):
    c = ColliderComponent()
    c.is_trigger = True
    obj.components.add(c)


def block(world, name, x, y, w, h, color, script=""):
    p = Part(name=name, x=x, y=y, width=w, height=h)
    p.color = color
    p.collidable = True
    p.script = script
    world.objects.append(p)
    return p


def label(world, name, x, y, text, size=20, color=(220, 238, 255), width=300):
    obj = UILabel(name=name, x=x, y=y, width=width, height=size + 12)
    obj.text, obj.font_size, obj.text_color = text, size, color
    world.objects.append(obj)
    return obj


def build_world():
    world = World()
    world.gravity = 900
    sky = Part(name="Sky", x=0, y=0, width=W, height=H)
    sky.color, sky.collidable, sky.z_index = (12, 20, 38), False, -100
    world.objects.append(sky)

    # Atmospheric scenery and three distinct biomes.
    for i, (x, y, size, color) in enumerate([
        (150, 95, 68, (245, 185, 88)), (520, 150, 28, (63, 91, 143)),
        (850, 82, 36, (67, 104, 160)), (1260, 115, 30, (100, 74, 162)),
        (1740, 85, 56, (70, 186, 174)), (2160, 140, 34, (80, 100, 165))]):
        deco = Part(name="SkyGlow" + str(i), x=x, y=y, width=size, height=size)
        deco.shape, deco.color, deco.collidable = "circle", color, False
        deco.z_index = -80
        world.objects.append(deco)

    # Main walkable route with gaps, raised ledges, and a moving-platform section.
    for i, (x, width) in enumerate([(0, 510), (620, 440), (1160, 400), (1640, 760)]):
        block(world, "Ground" + str(i), x, 560, width, 68,
              [(47, 105, 104), (86, 76, 135), (50, 117, 143), (84, 96, 116)][i])
    for i, (x, y, width) in enumerate([(300, 450, 140), (700, 430, 150),
                                       (910, 350, 120), (1200, 445, 150),
                                       (1430, 390, 130), (1740, 450, 150),
                                       (1980, 365, 180)]):
        block(world, "FloatPlatform" + str(i), x, y, width, 20, (83, 192, 184))

    player = Part(name="Player", x=80, y=490, width=34, height=54)
    player.color, player.physics_enabled, player.collidable = (255, 194, 88), True, True
    player.script = PLAYER
    tag(player, "player", "hero")
    body = PhysicsBodyComponent()
    body.gravity_scale, body.bounce, body.drag = 1.0, 0.0, 0.1
    player.components.add(body)
    lamp = LightComponent()
    lamp.radius, lamp.color, lamp.intensity = 150, (100, 230, 219), 0.65
    player.components.add(lamp)
    world.objects.append(player)

    camera = Camera(name="Camera", x=0, y=0)
    camera.follow_target, camera.follow_speed = "Player", 7.0
    camera.follow_offset_x, camera.follow_offset_y = 0, 30
    camera.bounds_enabled = True
    camera.bounds_x, camera.bounds_y, camera.bounds_w, camera.bounds_h = 0, 0, W, H
    world.objects.append(camera)

    # Pickups, checkpoint, patrols, and a switch controlled gate.
    for i, (x, y) in enumerate([(180, 505), (350, 405), (470, 505), (730, 385),
                                (960, 305), (1260, 400), (1480, 345), (1770, 405),
                                (2050, 320), (2250, 505)]):
        gem = Part(name="Shard" + str(i), x=x, y=y, width=22, height=22)
        gem.shape, gem.color, gem.collidable = "circle", (90, 240, 227), True
        gem.script = PICKUP
        tag(gem, "pickup", "shard")
        trigger(gem)
        world.objects.append(gem)

    cp = Part(name="Checkpoint", x=1168, y=500, width=28, height=60)
    cp.color, cp.collidable, cp.script = (255, 126, 84), True, CHECKPOINT
    tag(cp, "checkpoint")
    trigger(cp)
    world.objects.append(cp)

    for i, (x, lo, hi) in enumerate([(390, 350, 470), (820, 740, 990), (1800, 1700, 1880)]):
        enemy = Part(name="Sentinel" + str(i), x=x, y=524, width=36, height=36)
        enemy.color, enemy.collidable, enemy.script = (223, 91, 103), True, ENEMY
        enemy.props["left"], enemy.props["right"] = lo, hi
        tag(enemy, "enemy", "sentinel")
        world.objects.append(enemy)

    sw = Part(name="SwitchZone", x=1030, y=490, width=44, height=70)
    sw.color, sw.collidable, sw.script = (190, 126, 255), True, SWITCH
    tag(sw, "switch")
    trigger(sw)
    world.objects.append(sw)
    gate = block(world, "EnergyGate", 1110, 465, 24, 95, (242, 102, 220))
    tag(gate, "gate")

    manager = world.add_world_script(name="ShowcaseManager")
    manager.script = MANAGER

    # HUD uses anchored screen-space UI while the world scrolls underneath.
    # Use a UI panel for a true screen-space header background.
    from ui_objects import UIPanel
    hud = UIPanel(name="HUD", x=0, y=0, width=1020, height=100)
    hud.bg_color, hud.alpha, hud.border_width = (8, 14, 28), 220, 0
    world.objects.append(hud)
    label(world, "GameTitle", 18, 10, "FEATURE FRONTIER", 25, (125, 240, 224), 320)
    label(world, "Score", 18, 52, "SHARDS  0", 18, (255, 222, 142), 200)
    label(world, "Lives", 226, 52, "VITALS  ◆ ◆ ◆", 18, (255, 150, 150), 230)
    label(world, "Best", 445, 52, "BEST  0", 18, (196, 179, 255), 180)
    label(world, "Biome", 700, 15, "THE LUMEN TRAIL   •   3 ZONES", 16, (171, 198, 222), 300)
    label(world, "Hint", 700, 52, "A/D MOVE    SPACE JUMP    E INTERACT", 15, (195, 211, 227), 390)
    toast = label(world, "Toast", 690, 110, "+25 ENERGY SHARD", 21, (113, 255, 226), 340)
    toast.visible = False
    label(world, "Footer", 18, 592, "EXPLORE • COLLECT • STOMP SENTINELS • ACTIVATE THE SWITCH • REACH THE BEACON", 14, (164, 186, 202), 850)

    beacon = Part(name="ExitBeacon", x=2310, y=475, width=42, height=85)
    beacon.color, beacon.collidable, beacon.script = (107, 238, 177), True, EXIT
    beacon.shape = "circle"
    beacon.components.add(LightComponent())
    tag(beacon, "exit")
    trigger(beacon)
    world.objects.append(beacon)
    label(world, "Welcome", 38, 130, "A small playable tour of movement, physics, scripts, components, triggers, camera, UI and save data.", 17, (187, 212, 227), 800)
    return world


def main():
    os.makedirs("projects", exist_ok=True)
    world = build_world()
    world.save(OUT_PATH)
    print("Saved Feature Frontier -> " + OUT_PATH)
    print("Open it in the Studio project list or run python launcher.py.")


if __name__ == "__main__":
    main()
