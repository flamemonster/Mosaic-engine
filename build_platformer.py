"""
build_platformer.py — Builds the "Skyfall Platformer" as a Launcher project.

Run from the project root:
    python build_platformer.py

This constructs a World with the engine's own object/script API and saves it
to projects/Platformer.json — exactly the format the Studio (engine.py) saves
and the Launcher (launcher.py) plays. After running this, open the Launcher
(python launcher.py) and click the "Platformer" card.

The game itself is a small side-view platformer built from engine parts:
    - A player with run/jump, coyote time and jump buffering
    - Static and moving platforms, coins, patrolling enemies
    - A goal flag, score/lives HUD, and a best-score saved between runs
All game logic lives in the engine's sandboxed script strings below.
"""

import os
import sys

from world import World
from objects import Part
from ui_objects import UILabel
from components import ColliderComponent, TagComponent

PROJECT_NAME = "Platformer"
OUT_PATH = os.path.join("projects", PROJECT_NAME + ".json")


# ─────────────────────────────────────────────────────────────────────────────
# Scripts (these run inside the engine's sandbox at play time)
# ─────────────────────────────────────────────────────────────────────────────

PLAYER_SCRIPT = r'''
MOVE_ACCEL = 2600.0
AIR_ACCEL  = 1800.0
MAX_SPEED  = 340.0
FRICTION   = 2400.0
JUMP_VEL   = -470.0
COYOTE     = 0.09
BUFFER     = 0.12

on_ground = 0.0
jump_buffer = 0.0
spawn_x = 0.0
spawn_y = 0.0

def on_start():
    global spawn_x, spawn_y, on_ground, jump_buffer
    spawn_x = self.x
    spawn_y = self.y
    on_ground = 0.0
    jump_buffer = 0.0

def on_keydown(key):
    global jump_buffer
    if key in ("space", "w", "up"):
        jump_buffer = BUFFER

def on_collision_stay(other, side):
    global on_ground
    if side == "bottom" and not other.has_tag("enemy"):
        on_ground = COYOTE

def on_collision_enter(other, side):
    if other.has_tag("enemy"):
        if side == "bottom":
            self.velocity_y = -380.0
            emit("score_add", 25)
            destroy(other)
        else:
            emit("player_hurt")

def on_respawn():
    global on_ground, jump_buffer
    self.x = spawn_x
    self.y = spawn_y
    self.velocity_x = 0.0
    self.velocity_y = 0.0
    on_ground = 0.0
    jump_buffer = 0.0

def on_update(dt):
    global on_ground, jump_buffer
    if game.get("state", "playing") != "playing":
        self.velocity_x = 0.0
        return

    on_ground = max(0.0, on_ground - dt)
    jump_buffer = max(0.0, jump_buffer - dt)

    left = input.key("left") or input.key("a")
    right = input.key("right") or input.key("d")
    vx = self.velocity_x

    if left and not right:
        vx -= (MOVE_ACCEL if on_ground > 0 else AIR_ACCEL) * dt
        if vx < -MAX_SPEED:
            vx = -MAX_SPEED
    elif right and not left:
        vx += (MOVE_ACCEL if on_ground > 0 else AIR_ACCEL) * dt
        if vx > MAX_SPEED:
            vx = MAX_SPEED
    else:
        if on_ground > 0:
            if vx > 0:
                vx = max(0.0, vx - FRICTION * dt)
            elif vx < 0:
                vx = min(0.0, vx + FRICTION * dt)
        else:
            vx *= (1.0 - 0.4 * min(1.0, dt))
    self.velocity_x = vx

    if jump_buffer > 0 and on_ground > 0:
        jump_buffer = 0.0
        on_ground = 0.0
        self.velocity_y = JUMP_VEL

    if self.y > 950.0:
        emit("player_fell")
'''

ENEMY_SCRIPT = r'''
patrol_dir = 1

def on_start():
    prop("patrol_min", 300.0, "float", "Patrol Min")
    prop("patrol_max", 700.0, "float", "Patrol Max")
    prop("speed", 60.0, "float", "Patrol Speed")

def on_update(dt):
    global patrol_dir
    lo = self.props["patrol_min"]
    hi = self.props["patrol_max"]
    self.x += self.props["speed"] * patrol_dir * dt
    if self.x <= lo:
        self.x = lo
        patrol_dir = 1
    if self.x >= hi:
        self.x = hi
        patrol_dir = -1
'''

MOVING_PLATFORM_SCRIPT = r'''
patrol_dir = 1

def on_start():
    prop("patrol_min", 900.0, "float", "Patrol Min")
    prop("patrol_max", 1200.0, "float", "Patrol Max")
    prop("speed", 90.0, "float", "Patrol Speed")

def on_update(dt):
    global patrol_dir
    lo = self.props["patrol_min"]
    hi = self.props["patrol_max"]
    self.x += self.props["speed"] * patrol_dir * dt
    if self.x <= lo:
        self.x = lo
        patrol_dir = 1
    if self.x >= hi:
        self.x = hi
        patrol_dir = -1
'''

COIN_SCRIPT = r'''
def on_collision_enter(other, side):
    if other.has_tag("player"):
        emit("score_add", 10)
        destroy(self)
'''

GOAL_SCRIPT = r'''
def on_collision_enter(other, side):
    if other.has_tag("player"):
        emit("level_complete")
'''

MANAGER_SCRIPT = r'''
def on_start():
    game.set("score", 0)
    game.set("lives", 3)
    game.set("state", "playing")
    game.set("invuln", 0.0)
    hi = save.get("platformer_highscore", 0)
    hi_lbl = world.find("HighscoreLabel")
    if hi_lbl:
        hi_lbl.text = "BEST: %d" % hi

def on_update(dt):
    invuln = game.get("invuln", 0.0)
    if invuln > 0.0:
        game.set("invuln", max(0.0, invuln - dt))
    p = world.find("Player")
    if p:
        if game.get("invuln", 0.0) > 0.0:
            p.visible = (time.frame // 5) % 2 == 0
        else:
            p.visible = True

def on_score_add(amount):
    score = game.get("score", 0) + int(amount)
    game.set("score", score)
    lbl = world.find("ScoreLabel")
    if lbl:
        lbl.text = "Score: %d" % score

def on_player_fell():
    on_player_hurt(True)

def on_player_hurt(fall=False):
    if game.get("state", "playing") != "playing":
        return
    if game.get("invuln", 0.0) > 0.0 and not fall:
        return
    lives = game.get("lives", 3) - 1
    game.set("lives", lives)
    game.set("invuln", 1.5)
    lbl = world.find("LivesLabel")
    if lbl:
        lbl.text = "Lives: %d" % max(0, lives)
    if lives <= 0:
        game.set("state", "gameover")
        go = world.find("GameOverLabel")
        if go:
            go.visible = True
        pl = world.find("Player")
        if pl:
            pl.visible = False
        after(2.5, do_restart)
        return
    emit("respawn")

def on_level_complete():
    if game.get("state", "playing") != "playing":
        return
    game.set("state", "win")
    win = world.find("WinLabel")
    if win:
        win.visible = True
    score = game.get("score", 0)
    hi = save.get("platformer_highscore", 0)
    if score > hi:
        save.set("platformer_highscore", score)
        hi = score
    hi_lbl = world.find("HighscoreLabel")
    if hi_lbl:
        hi_lbl.text = "BEST: %d" % hi
    after(3.0, do_restart)

def do_restart():
    world.restart()
'''


# ─────────────────────────────────────────────────────────────────────────────
# Builder helpers
# ─────────────────────────────────────────────────────────────────────────────

def add_solid(world, name, x, y, w, h, color, physics_enabled=False):
    p = Part(name=name, x=x, y=y, width=w, height=h)
    p.color = color
    p.physics_enabled = physics_enabled
    p.collidable = True
    world.objects.append(p)
    return p


def add_tag(obj, *tags):
    t = TagComponent()
    for i, tag in enumerate(tags[:3]):
        setattr(t, "tag" if i == 0 else f"tag{i + 1}", tag)
    obj.components.add(t)
    return t


def add_trigger(obj):
    c = ColliderComponent()
    c.is_trigger = True
    obj.components.add(c)
    return c


def add_prop(obj, key, default, type_hint, label):
    obj.props[key] = {
        "value": default, "type": type_hint, "label": label, "default": default,
    }


def add_label(world, name, x, y, text, font_size=24, text_color=(255, 255, 255),
              align="left", width=180, height=28, visible=True):
    lb = UILabel(name=name, x=x, y=y, width=width, height=height)
    lb.text = text
    lb.font_size = font_size
    lb.text_color = text_color
    lb.align = align
    lb.visible = visible
    world.objects.append(lb)
    return lb


def build_world():
    world = World()

    # ── Camera ─────────────────────────────────────────────────────────────
    cam = world.objects[0]
    cam.follow_target = "Player"
    cam.follow_speed = 5.0
    cam.bounds_enabled = True
    cam.bounds_x = 0.0
    cam.bounds_y = 0.0
    cam.bounds_w = 3900.0
    cam.bounds_h = 628.0

    # ── Background (decorative, non-colliding) ─────────────────────────────
    sky = Part(name="Sky", x=0, y=0, width=3900, height=628)
    sky.color = (16, 30, 50)
    sky.z_index = -100
    sky.collidable = False
    world.objects.append(sky)

    sun = Part(name="Sun", x=120, y=60, width=150, height=150)
    sun.color = (255, 215, 120)
    sun.z_index = -99
    sun.collidable = False
    sun.shape = "circle"
    world.objects.append(sun)

    cloud1 = Part(name="Cloud1", x=700, y=100, width=220, height=70)
    cloud1.color = (60, 90, 130)
    cloud1.z_index = -99
    cloud1.collidable = False
    cloud1.shape = "circle"
    world.objects.append(cloud1)

    cloud2 = Part(name="Cloud2", x=1500, y=150, width=260, height=80)
    cloud2.color = (55, 85, 125)
    cloud2.z_index = -99
    cloud2.collidable = False
    cloud2.shape = "circle"
    world.objects.append(cloud2)

    cloud3 = Part(name="Cloud3", x=2500, y=90, width=230, height=70)
    cloud3.color = (58, 88, 128)
    cloud3.z_index = -99
    cloud3.collidable = False
    cloud3.shape = "circle"
    world.objects.append(cloud3)

    # ── Player ─────────────────────────────────────────────────────────────
    player = Part(name="Player", x=120, y=502, width=48, height=58)
    player.color = (240, 180, 60)
    player.physics_enabled = True
    player.collidable = True
    player.script = PLAYER_SCRIPT
    add_tag(player, "player")
    world.objects.append(player)

    # ── Ground segments (top edge at y=560) ────────────────────────────────
    grounds = [
        ("Ground1", 0, 560, 880, 68,  (70, 150, 80)),
        ("Ground2", 1020, 560, 640, 68, (74, 155, 84)),
        ("Ground3", 1820, 560, 640, 68, (78, 160, 88)),
        ("Ground4", 2660, 560, 940, 86, (82, 165, 92)),
    ]
    for name, x, y, w, h, color in grounds:
        add_solid(world, name, x, y, w, h, color)

    # ── Floating platforms ─────────────────────────────────────────────────
    platforms = [
        ("Platform1", 700, 470, 110, 22),
        ("Platform2", 980, 420, 110, 22),
        ("Platform3", 1500, 430, 110, 22),
        ("Platform4", 1860, 410, 110, 22),
        ("Platform5", 2250, 440, 110, 22),
    ]
    for name, x, y, w, h in platforms:
        add_solid(world, name, x, y, w, h, (110, 150, 220))

    # ── Moving platform ────────────────────────────────────────────────────
    mplat = Part(name="MovPlatform", x=1300, y=470, width=130, height=22)
    mplat.color = (140, 160, 220)
    mplat.collidable = True
    mplat.script = MOVING_PLATFORM_SCRIPT
    add_prop(mplat, "patrol_min", 1150.0, "float", "Patrol Min")
    add_prop(mplat, "patrol_max", 1750.0, "float", "Patrol Max")
    add_prop(mplat, "speed", 90.0, "float", "Patrol Speed")
    world.objects.append(mplat)

    # ── Coins (trigger pickups) ────────────────────────────────────────────
    coin_spots = [
        (760, 420),
        (1035, 370),
        (1555, 380),
        (1915, 360),
        (2305, 390),
        (940, 500),
        (1080, 520),
        (1150, 520),
        (1210, 430),
        (1340, 430),
        (1470, 430),
        (2720, 520),
        (2780, 520),
        (3100, 520),
        (3160, 520),
        (3220, 520),
    ]
    for i, (cx, cy) in enumerate(coin_spots, start=1):
        coin = Part(name=f"Coin_{i}", x=cx, y=cy, width=26, height=26)
        coin.color = (255, 210, 60)
        coin.collidable = True
        coin.shape = "circle"
        coin.script = COIN_SCRIPT
        add_tag(coin, "coin")
        add_trigger(coin)
        world.objects.append(coin)

    # ── Enemies (patrolling hazards) ───────────────────────────────────────
    enemy_spots = [
        ("Enemy1", 350, 520, 200, 700, 60),
        ("Enemy2", 1200, 520, 1080, 1560, 75),
        ("Enemy3", 2000, 520, 1900, 2400, 65),
        ("Enemy4", 2900, 520, 2700, 3300, 70),
    ]
    for name, ex, ey, lo, hi, speed in enemy_spots:
        e = Part(name=name, x=ex, y=ey, width=44, height=40)
        e.color = (200, 60, 60)
        e.collidable = True
        e.script = ENEMY_SCRIPT
        add_tag(e, "enemy")
        add_prop(e, "patrol_min", float(lo), "float", "Patrol Min")
        add_prop(e, "patrol_max", float(hi), "float", "Patrol Max")
        add_prop(e, "speed", float(speed), "float", "Patrol Speed")
        world.objects.append(e)

    # ── Goal flag (trigger → level complete) ───────────────────────────────
    goal = Part(name="Goal", x=3130, y=464, width=56, height=96)
    goal.color = (120, 220, 90)
    goal.collidable = True
    goal.script = GOAL_SCRIPT
    add_tag(goal, "goal")
    add_trigger(goal)
    world.objects.append(goal)

    # ── World script (score/lives/state manager) ───────────────────────────
    manager = world.add_world_script(name="GameManager")
    manager.script = MANAGER_SCRIPT

    # ── HUD ────────────────────────────────────────────────────────────────
    add_label(world, "Title", 210, 10, "SKYFALL", font_size=40,
              text_color=(255, 235, 180), align="center", width=600, height=46)
    add_label(world, "ScoreLabel", 16, 12, "Score: 0", font_size=24)
    add_label(world, "LivesLabel", 16, 44, "Lives: 3", font_size=24,
              text_color=(255, 120, 120))
    add_label(world, "HighscoreLabel", 16, 78, "BEST: 0", font_size=18,
              text_color=(200, 200, 120))
    add_label(world, "Instructions", 16, 596,
              "A/D or <-/-> move   Space/W/Up jump   stomp enemies   reach the flag",
              font_size=16, text_color=(150, 160, 180), width=700, height=22)
    add_label(world, "WinLabel", 160, 240, "LEVEL COMPLETE!", font_size=52,
              text_color=(130, 255, 150), align="center", width=700, height=70,
              visible=False)
    add_label(world, "GameOverLabel", 160, 240, "GAME OVER", font_size=60,
              text_color=(255, 90, 90), align="center", width=700, height=80,
              visible=False)

    return world


def render_thumbnail(world, path, frames=90):
    """Run the game headlessly for a moment and save a real gameplay frame
    as the Launcher card thumbnail (PNG). Best-effort — never fails the
    build if a display/font isn't available."""
    import os as _os
    _os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
    _os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

    import pygame
    pygame.init()

    import builtins as _bt
    from game_config import GAME_WIDTH, GAME_HEIGHT
    from renderer import Renderer
    from physics import PhysicsEngine
    from scripting import ScriptRunner
    from game_state import GameState
    from time_tracker import TimeTracker
    from tween import TweenManager
    from timers import TimerManager

    physics = PhysicsEngine();  physics.start()
    tweens = TweenManager();    tweens.start()
    timers = TimerManager();    timers.start()
    time_tracker = TimeTracker()

    logs = []
    scripts = ScriptRunner(lambda *a, **k: logs.append(a))
    _bt._engine_physics = physics
    _bt._engine_tweens = tweens
    _bt._engine_timers = timers
    _bt._engine_save = None
    _bt._engine_game = GameState()
    _bt._engine_world = world
    _bt._engine_scripts = scripts
    _bt._engine_time = time_tracker

    scripts.start(world)
    dt = 1 / 60
    for _ in range(frames):
        scaled = time_tracker.tick(dt)
        scripts.update(scaled)
        tweens.update(scaled)
        timers.update(scaled)
        physics.update(world, scaled, scripts)

    cam = next((o for o in world.objects if o.object_type == "Camera"), None)
    renderer = Renderer()
    if cam is not None:
        cx, cy, zoom = cam.update(dt, world, GAME_WIDTH, GAME_HEIGHT)
        renderer.cam_x, renderer.cam_y, renderer.zoom = cx, cy, zoom

    surface = pygame.Surface((GAME_WIDTH, GAME_HEIGHT))
    surface.fill((16, 30, 50))
    renderer.draw_objects(surface, pygame.Rect(0, 0, GAME_WIDTH, GAME_HEIGHT),
                          world, None, dt=dt)
    pygame.image.save(surface, path)

    for name in ("_engine_physics", "_engine_tweens", "_engine_timers",
                 "_engine_save", "_engine_game", "_engine_world",
                 "_engine_scripts", "_engine_time"):
        setattr(_bt, name, None)
    return True


def main():
    os.makedirs("projects", exist_ok=True)
    world = build_world()
    world.save(OUT_PATH)
    print(f"Saved project -> {OUT_PATH}")
    print(f"  {len(world.objects)} objects, {len(world.world_scripts)} world script(s)")
    try:
        render_thumbnail(world, os.path.join("projects", PROJECT_NAME + ".png"))
        print("  thumbnail -> projects/Platformer.png")
    except Exception as e:
        print(f"  (thumbnail skipped: {e})")
    print("Play it:  python launcher.py   (click the Platformer card)")
    return 0


if __name__ == "__main__":
    sys.exit(main())