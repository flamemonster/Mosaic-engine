"""
build_starter.py — Builds the starter game the Studio seeds new sessions with.

Run from the project root:
    python build_starter.py

This constructs a small, complete single-screen game using the engine's own
object/script API and saves it to projects/Starter.json. The Studio
(engine.py) imports build_world() directly to seed every fresh session, so
pressing Play on a brand-new world immediately runs a real game.

The game is "Coin Dash" — a compact arena platformer you can play from the
very first Play press:
    - Move: A/D or arrow keys      Jump: Space / W / Up
    - Grab coins for +10, stomp the patrol for +25
    - Touch the flag to win, fall off the screen or get hit to lose a life
    - 3 lives, then game over. Win or lose auto-restarts after a beat.
All game logic lives in the engine's sandboxed script strings below.
"""

import os

from world import World
from objects import Part
from ui_objects import UILabel
from components import ColliderComponent, TagComponent

PROJECT_NAME = "Starter"
OUT_PATH = os.path.join("projects", PROJECT_NAME + ".json")

CANVAS_W = 1020
CANVAS_H = 628
GROUND_TOP = 560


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
    elif other.has_tag("goal"):
        emit("level_complete")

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

    self.velocity_x = vx

    if jump_buffer > 0.0 and on_ground > 0.0:
        self.velocity_y = JUMP_VEL
        jump_buffer = 0.0
        on_ground = 0.0

    self.x = max(0.0, min(self.x, %(right_edge)f))

    if self.y > %(fall_y)f:
        emit("player_fell")
''' % {
    "right_edge": CANVAS_W - 44.0,
    "fall_y": CANVAS_H + 80.0,
}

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

ENEMY_SCRIPT = r'''
patrol_dir = 1

def on_start():
    prop("patrol_min", 250.0, "float", "Patrol Min")
    prop("patrol_max", 650.0, "float", "Patrol Max")
    prop("speed", 65.0, "float", "Patrol Speed")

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

MANAGER_SCRIPT = r'''
def on_start():
    game.set("score", 0)
    game.set("lives", 3)
    game.set("state", "playing")
    game.set("invuln", 0.0)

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
    after(3.0, do_restart)

def do_restart():
    world.restart()
'''


# ─────────────────────────────────────────────────────────────────────────────
# Builder helpers
# ─────────────────────────────────────────────────────────────────────────────

def add_solid(world, name, x, y, w, h, color):
    p = Part(name=name, x=x, y=y, width=w, height=h)
    p.color = color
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


# ─────────────────────────────────────────────────────────────────────────────
# World builder
# ─────────────────────────────────────────────────────────────────────────────

def build_world():
    """A small, complete single-screen game, ready to Play in the editor."""
    world = World()

    # ── Background (decorative, non-colliding) ─────────────────────────────
    sky = Part(name="Sky", x=0, y=0, width=CANVAS_W, height=CANVAS_H)
    sky.color = (14, 26, 50)
    sky.z_index = -100
    sky.collidable = False
    world.objects.append(sky)

    sun = Part(name="Sun", x=110, y=90, width=100, height=100)
    sun.color = (255, 212, 110)
    sun.z_index = -99
    sun.collidable = False
    sun.shape = "circle"
    world.objects.append(sun)

    cloud1 = Part(name="Cloud1", x=560, y=150, width=160, height=60)
    cloud1.color = (52, 84, 124)
    cloud1.z_index = -99
    cloud1.collidable = False
    cloud1.shape = "circle"
    world.objects.append(cloud1)

    cloud2 = Part(name="Cloud2", x=790, y=100, width=150, height=55)
    cloud2.color = (48, 78, 118)
    cloud2.z_index = -99
    cloud2.collidable = False
    cloud2.shape = "circle"
    world.objects.append(cloud2)

    # ── Player ─────────────────────────────────────────────────────────────
    player = Part(name="Player", x=80, y=508, width=44, height=52)
    player.color = (240, 180, 60)
    player.physics_enabled = True
    player.collidable = True
    player.script = PLAYER_SCRIPT
    add_tag(player, "player")
    world.objects.append(player)

    # ── Ground ─────────────────────────────────────────────────────────────
    add_solid(world, "Ground", 0, GROUND_TOP, CANVAS_W, CANVAS_H - GROUND_TOP,
              (70, 150, 80))

    # ── Floating platforms ─────────────────────────────────────────────────
    add_solid(world, "Platform1", 290, 430, 132, 22, (110, 150, 220))
    add_solid(world, "Platform2", 600, 360, 132, 22, (116, 156, 226))

    # ── Coins (trigger pickups) ────────────────────────────────────────────
    coin_spots = [
        (334, 398),   # on Platform1
        (646, 326),   # on Platform2
        (480, 526),   # on the ground, mid-arena
        (780, 526),   # on the ground, near the goal
    ]
    for i, (cx, cy) in enumerate(coin_spots, start=1):
        coin = Part(name=f"Coin_{i}", x=cx, y=cy, width=24, height=24)
        coin.color = (255, 208, 60)
        coin.collidable = True
        coin.shape = "circle"
        coin.script = COIN_SCRIPT
        add_tag(coin, "coin")
        add_trigger(coin)
        world.objects.append(coin)

    # ── Enemy (patrolling hazard) ──────────────────────────────────────────
    enemy = Part(name="Enemy1", x=400, y=GROUND_TOP - 36, width=40, height=36)
    enemy.color = (200, 60, 60)
    enemy.collidable = True
    enemy.script = ENEMY_SCRIPT
    add_tag(enemy, "enemy")
    world.objects.append(enemy)

    # ── Goal flag (trigger → level complete) ───────────────────────────────
    goal = Part(name="Goal", x=CANVAS_W - 90, y=GROUND_TOP - 80, width=46, height=80)
    goal.color = (110, 220, 100)
    goal.collidable = True
    goal.script = GOAL_SCRIPT
    add_tag(goal, "goal")
    add_trigger(goal)
    world.objects.append(goal)

    # ── World script (score/lives/state manager) ───────────────────────────
    manager = world.add_world_script(name="GameManager")
    manager.script = MANAGER_SCRIPT

    # ── HUD ────────────────────────────────────────────────────────────────
    add_label(world, "Title", 10, 8, "COIN DASH", font_size=30,
              text_color=(255, 235, 180), width=400, height=40)
    add_label(world, "ScoreLabel", 16, 52, "Score: 0", font_size=22)
    add_label(world, "LivesLabel", 16, 82, "Lives: 3", font_size=22,
              text_color=(255, 120, 120))
    add_label(world, "Instructions", 16, 596,
              "A/D or <-/-> move   Space/W/Up jump   stomp enemies   reach the flag",
              font_size=16, text_color=(150, 160, 180), width=700, height=22)
    add_label(world, "WinLabel", 155, 235, "LEVEL COMPLETE!", font_size=52,
              text_color=(130, 255, 150), align="center", width=700, height=70,
              visible=False)
    add_label(world, "GameOverLabel", 155, 235, "GAME OVER", font_size=60,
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
    surface.fill((14, 26, 50))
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
        print("  thumbnail -> projects/Starter.png")
    except Exception as e:
        print(f"  (thumbnail skipped: {e})")
    print("Play it:  python launcher.py   (click the Starter card)")
    return 0


if __name__ == "__main__":
    main()