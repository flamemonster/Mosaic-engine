"""
build_car.py ? Builds the "TurboRoad" top-down arcade car game.

Run from the project root:
    python build_car.py

The game itself is a small top-down arcade racer built from engine parts:
    - A car with an arcade driving model: throttle / brake / coast, speed cap,
      reverse, and steering that scales yaw with forward speed (good turning:
      high-speed corners turn gradually, not unrealistically fast).
    - Ground + barriers, camera that follows the car.

All game logic lives in the engine's sandboxed script below.
"""

import os

from world import World
from objects import Part
from components import TagComponent

PROJECT_NAME = "TurboRoad"
OUT_PATH = os.path.join("projects", PROJECT_NAME + ".json")


# ?????????????????????????????????????????????????????????????????????????????
# Scripts (these run inside the engine's sandbox at play time)
# ?????????????????????????????????????????????????????????????????????????????????

CAR_SCRIPT = r'''
CAR_MAX_SPEED = 340.0
CAR_ACCEL    = 1500.0
CAR_TURN_RATE = 2.4          # radians per second at full lock
CAR_REVERSE_MAX = 90.0

heading = 0.0                # radians, 0 = +x, yaw is counter-clockwise
speed = 0.0                  # px/s along heading

def on_start():
    global heading, speed
    heading = 0.0
    speed = 0.0

def on_update(dt):
    global heading, speed
    steer = 0.0
    if input.key("d") or input.key("right"):
        steer += 1.0
    if input.key("a") or input.key("left"):
        steer -= 1.0
    throttle = 0.0
    if input.key("w") or input.key("up"):
        throttle = 1.0
    if input.key("s") or input.key("down"):
        throttle = -1.0

    # Arcade turning: yaw rate scales with forward speed, so fast cars turn
    # wide and controllably, while low-speed turns stay tight.
    turn_rate = 0.0
    if speed > 0.05:
        turn_rate = steer * CAR_TURN_RATE * (speed / CAR_MAX_SPEED)
    heading += turn_rate * dt
    heading = (heading + math.pi) % (2 * math.pi) - math.pi

    if throttle > 0.0:
        speed += CAR_ACCEL * dt
        if speed > CAR_MAX_SPEED:
            speed = CAR_MAX_SPEED
    elif throttle < 0.0:
        speed -= CAR_ACCEL * 0.6 * dt
        if speed < -CAR_REVERSE_MAX:
            speed = -CAR_REVERSE_MAX
    elif speed > 0.0:
        speed -= speed * min(1.0, 2.0 * dt)

    self.velocity_x = math.cos(heading) * speed
    self.velocity_y = math.sin(heading) * speed
'''


def build_world():
    world = World()
    world.gravity = 0.0

    # Camera follows the car, with generous bounds.
    cam = world.objects[0]
    cam.follow_target = "Car"
    cam.follow_speed = 6.0
    cam.bounds_enabled = True
    cam.bounds_x = -800.0
    cam.bounds_y = -400.0
    cam.bounds_w = 4200.0
    cam.bounds_h = 1200.0

    # Decorative background (non-colliding).
    sky = Part(name="Sky", x=0, y=0, width=4200, height=1200)
    sky.color = (12, 18, 34)
    sky.z_index = -100
    sky.collidable = False
    world.objects.append(sky)

    # Ground.
    ground = Part(name="Ground", x=0, y=520, width=4200, height=80)
    ground.color = (70, 140, 80)
    ground.physics_enabled = True
    ground.collidable = True
    world.objects.append(ground)

    # Barriers.
    wall1 = Part(name="Wall1", x=1500, y=200, width=30, height=400)
    wall1.color = (200, 60, 60)
    wall1.physics_enabled = True
    wall1.collidable = True
    world.objects.append(wall1)

    wall2 = Part(name="Wall2", x=2900, y=200, width=30, height=400)
    wall2.color = (200, 60, 60)
    wall2.physics_enabled = True
    wall2.collidable = True
    world.objects.append(wall2)

    # The car.
    car = Part(name="Car", x=100, y=200, width=56, height=26)
    car.color = (230, 40, 40)
    car.physics_enabled = True
    car.collidable = True
    car.script = CAR_SCRIPT
    world.objects.append(car)

    return world


def render_thumbnail(world, path, frames=90):
    """Run the game headlessly for a moment and save a real gameplay frame
    as the Launcher card thumbnail. Best-effort ? never fails the build if a
    display/font isn't available."""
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
        print("  thumbnail -> projects/TurboRoad.png")
    except Exception as e:
        print(f"  (thumbnail skipped: {e})")
    print("Play it:  python launcher.py   (click the TurboRoad card)")
    return 0


if __name__ == "__main__":
    import sys
    sys.exit(main())
