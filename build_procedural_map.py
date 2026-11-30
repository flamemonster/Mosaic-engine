"""Build a small playable demo of seeded, streaming procedural terrain.

Run from the project root with: python build_procedural_map.py
"""
import os
import pygame

from components import TagComponent
from objects import Camera, Part, Tilemap
from ui_objects import UILabel, UIPanel
from world import World

PROJECT_PATH = os.path.join("projects", "Procedural Biome Map.json")
TILESET_PATH = os.path.join("assets", "tilesets", "procedural_biomes.png")
TILE = 32
COLS, ROWS = 48, 32
SEED = 73021

HERO_SCRIPT = r'''
vx = 0.0
vy = 0.0
def on_update(dt):
    global vx, vy
    dx = (1 if input.key("d") or input.key("right") else 0) - (1 if input.key("a") or input.key("left") else 0)
    dy = (1 if input.key("s") or input.key("down") else 0) - (1 if input.key("w") or input.key("up") else 0)
    length = math.sqrt(dx * dx + dy * dy)
    if length:
        dx, dy = dx / length, dy / length
    vx += dx * 1100.0 * dt
    vy += dy * 1100.0 * dt
    cap = 175.0
    speed = math.sqrt(vx * vx + vy * vy)
    if speed > cap:
        vx, vy = vx / speed * cap, vy / speed * cap
    drag = 1.0 / (1.0 + 9.0 * dt)
    vx, vy = vx * drag, vy * drag
    if not dx: vx *= 0.93
    if not dy: vy *= 0.93
    self.move_actor(vx * dt, vy * dt)
'''

WORLD_SCRIPT = r'''
SEED = 73021
TILE = 32
COLS = 48
ROWS = 32
BUDGET = 180
terrain = None
pending = []

def biome_at(c, r):
    # A small safe meadow around the spawn makes the demo easy to start.
    if abs(c - 16) <= 3 and abs(r - 16) <= 3:
        return "Meadow"
    elevation = math.fbm(c * 0.035, r * 0.035, SEED, 0, octaves=4)
    moisture = math.fbm(c * 0.027 + 71.0, r * 0.027 + 71.0, SEED, 400, octaves=3)
    temperature = math.fbm(c * 0.018 + 19.0, r * 0.018 + 19.0, SEED, 800, octaves=3)
    if elevation < 0.28: return "Deep Water"
    if elevation < 0.34: return "Shallow Water"
    if elevation > 0.77: return "Mountain"
    if elevation > 0.70: return "Rocky Highlands"
    if temperature < 0.36: return "Snowfield"
    if temperature > 0.66 and moisture < 0.43: return "Desert"
    if moisture > 0.64: return "Marsh"
    if moisture > 0.56: return "Forest"
    return "Meadow"

def tile_for(kind):
    if kind == "Deep Water": return 0, True
    if kind == "Shallow Water": return 1, True
    if kind == "Desert": return 2, False
    if kind == "Meadow": return 3, False
    if kind == "Forest": return 4, False
    if kind == "Marsh": return 5, False
    if kind == "Rocky Highlands": return 6, True
    return 7, False

def queue_window(hero):
    global pending
    tc = int(hero.center_x // TILE)
    tr = int(hero.center_y // TILE)
    left = tc - COLS // 2
    top = tr - ROWS // 2
    missing = []
    # Queue far cells first so pop() generates the nearest cells first.
    for r in range(top, top + ROWS):
        for c in range(left, left + COLS):
            if terrain.get_tile(c, r) == -1:
                dc, dr = c - tc, r - tr
                missing.append((dc * dc + dr * dr, c, r))
    missing.sort(reverse=True)
    pending = [(c, r) for _, c, r in missing]

def generate_slice():
    global pending
    n = min(BUDGET, len(pending))
    for i in range(n):
        c, r = pending.pop()
        kind = biome_at(c, r)
        tile, solid = tile_for(kind)
        terrain.set_tile(c, r, tile)
        terrain.set_solid(c, r, solid)

def on_start():
    global terrain, pending
    terrain = world.find("Terrain")
    hero = world.find("Explorer")
    terrain.stream(hero.center_x, hero.center_y)
    pending = []
    queue_window(hero)
    generate_slice()
    world.find("Hint").text = "Generating nearby terrain..."

def on_update(dt):
    hero = world.find("Explorer")
    if terrain.stream(hero.center_x, hero.center_y):
        queue_window(hero)
    generate_slice()
    world.find("Biome").text = "BIOME  " + biome_at(int(hero.center_x // TILE), int(hero.center_y // TILE)).upper()
    world.find("Coords").text = "TILE  %d, %d" % (int(hero.center_x // TILE), int(hero.center_y // TILE))
    if pending:
        world.find("Hint").text = "Filling terrain window: %d tiles left" % len(pending)
    else:
        world.find("Hint").text = "WASD / ARROWS TO EXPLORE  •  WATER AND MOUNTAINS BLOCK MOVEMENT"
'''


def create_tileset(path):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    colors = [
        (28, 65, 128), (61, 124, 174), (218, 185, 105), (91, 157, 84),
        (43, 111, 71), (119, 147, 90), (116, 112, 112), (218, 229, 235),
    ]
    sheet = pygame.Surface((TILE * 4, TILE * 2))
    for tile_id, base in enumerate(colors):
        cell = pygame.Surface((TILE, TILE))
        cell.fill(base)
        # Repeatable speckles add texture while preserving the same tile IDs.
        darker = tuple(max(0, c - 24) for c in base)
        lighter = tuple(min(255, c + 20) for c in base)
        state = 9101 + tile_id * 997
        for i in range(32):
            state = (state * 1103515245 + 12345) & 0x7FFFFFFF
            x = state % TILE
            state = (state * 1103515245 + 12345) & 0x7FFFFFFF
            y = state % TILE
            pygame.draw.rect(cell, lighter if i % 4 == 0 else darker, (x, y, 3, 3))
        pygame.draw.line(cell, darker, (0, TILE - 2), (TILE - 1, TILE - 2), 2)
        sheet.blit(cell, ((tile_id % 4) * TILE, (tile_id // 4) * TILE))
    pygame.image.save(sheet, path)


def build_world():
    world = World()
    world.gravity = 0.0
    camera = world.objects[0]
    camera.follow_target = "Explorer"
    camera.follow_speed = 9.0
    camera.bounds_enabled = False

    terrain = Tilemap(name="Terrain", columns=COLS, rows=ROWS, tile_size=TILE)
    terrain.tileset_path = TILESET_PATH
    terrain.streaming = True
    terrain.chunk_size = 1
    terrain.stream_radius = 3
    terrain.tile_collision = True
    terrain.collidable = False
    terrain.z_index = -10
    world.objects.append(terrain)

    # One character cell at (16, 16), with a safe meadow around the spawn.
    hero = Part(name="Explorer", x=16 * TILE + 6, y=16 * TILE + 3, width=20, height=26)
    hero.color = (255, 218, 112)
    hero.collidable = True
    hero.z_index = 10
    hero.script = HERO_SCRIPT
    tags = TagComponent()
    tags.tag = "player"
    hero.components.add(tags)
    world.objects.append(hero)

    manager = world.add_world_script(name="ProceduralTerrain")
    manager.script = WORLD_SCRIPT

    panel = UIPanel(name="MapHUD", x=12, y=12, width=460, height=112)
    panel.title = "SEED 73021  •  PROCEDURAL BIOME MAP"
    panel.bg_color = (10, 18, 28)
    panel.alpha = 225
    world.objects.append(panel)
    biome = UILabel(name="Biome", x=26, y=51, width=330, height=28)
    biome.text, biome.font_size, biome.text_color = "BIOME  MEADOW", 22, (169, 238, 180)
    world.objects.append(biome)
    coords = UILabel(name="Coords", x=26, y=80, width=180, height=22)
    coords.text, coords.font_size, coords.text_color = "TILE  16, 16", 16, (189, 213, 231)
    world.objects.append(coords)
    hint = UILabel(name="Hint", x=500, y=28, width=500, height=24)
    hint.text, hint.font_size, hint.text_color = "WASD / ARROWS TO EXPLORE", 15, (220, 231, 239)
    world.objects.append(hint)
    return world


def main():
    os.makedirs("projects", exist_ok=True)
    create_tileset(TILESET_PATH)
    world = build_world()
    world.save(PROJECT_PATH)
    print("Saved project -> " + PROJECT_PATH)
    print("Tileset -> " + TILESET_PATH)


if __name__ == "__main__":
    main()
