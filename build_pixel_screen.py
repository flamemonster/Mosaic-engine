"""Create a 32x32 black pixel display from ordered engine Parts."""
import os

import pygame
from world import World
from objects import Part

PROJECT_NAME = "Pixel Screen 32x32"
GRID_WIDTH = 32
GRID_HEIGHT = 32
PIXEL_SIZE = 12
PIXEL_GAP = 1
ORIGIN_X = 300
ORIGIN_Y = 100
IMAGE_PATH = os.path.join("assets", "pixel_screen_source.png")

PIXEL_SCRIPT = r'''
def on_start():
    self.color = (0, 0, 0)

def on_update(dt):
    colors = game.get("pixel_colors", {})
    next_color = colors.get("%02d_%02d", (0, 0, 0))
    if self.color != tuple(next_color):
        self.color = tuple(next_color)
'''


def make_image_rows():
    source = pygame.image.load(IMAGE_PATH)
    src_w, src_h = source.get_size()
    scale = min(GRID_WIDTH / src_w, GRID_HEIGHT / src_h)
    image_w = max(1, round(src_w * scale))
    image_h = max(1, round(src_h * scale))
    image = pygame.transform.smoothscale(source, (image_w, image_h))
    left = (GRID_WIDTH - image_w) // 2
    top = (GRID_HEIGHT - image_h) // 2
    rows = []
    for row in range(GRID_HEIGHT):
        line = ""
        for col in range(GRID_WIDTH):
            ix, iy = col - left, row - top
            if 0 <= ix < image_w and 0 <= iy < image_h:
                r, g, b, a = image.get_at((ix, iy))
                r, g, b = (r * a // 255), (g * a // 255), (b * a // 255)
                # Keep a compact 5-bit-per-channel color map for the script.
                r, g, b = (r >> 3) << 3, (g >> 3) << 3, (b >> 3) << 3
                line += "%02x%02x%02x" % (r, g, b)
            else:
                line += "000000"
        rows.append(line)
    return tuple(rows)


def image_controller_script(rows):
    return "IMAGE_ROWS = " + repr(rows) + r'''

def on_start():
    colors = {}
    for row in range(32):
        line = IMAGE_ROWS[row]
        for col in range(32):
            i = col * 6
            colors["%02d_%02d" % (row, col)] = (
                int(line[i:i+2], 16),
                int(line[i+2:i+4], 16),
                int(line[i+4:i+6], 16))
    game.set("pixel_colors", colors)
'''


def save_thumbnail(rows):
    scale = 14
    margin = 32
    surface = pygame.Surface((GRID_WIDTH * scale + margin * 2,
                              GRID_HEIGHT * scale + margin * 2))
    surface.fill((21, 31, 39))
    for row, line in enumerate(rows):
        for col in range(GRID_WIDTH):
            start = col * 6
            color = tuple(int(line[start + offset:start + offset + 2], 16)
                          for offset in (0, 2, 4))
            pygame.draw.rect(surface, color,
                             (margin + col * scale, margin + row * scale,
                              scale, scale))
    pygame.image.save(surface,
                      os.path.join("projects", PROJECT_NAME + ".png"))


def build_world():
    world = World()
    world.gravity = 0.0
    camera = world.objects[0]
    camera.x = 0.0
    camera.y = 0.0
    camera.zoom = 1.0
    camera.follow_target = ""

    # Fit the source image without stretching; unused cells stay black.
    image_rows = make_image_rows()
    controller = world.add_world_script(name="PixelImageDisplay")
    controller.script = image_controller_script(image_rows)

    # Append Parts in row-major order: left to right, then top to bottom.
    for row in range(GRID_HEIGHT):
        for col in range(GRID_WIDTH):
            encoded = image_rows[row][col * 6:col * 6 + 6]
            color = tuple(int(encoded[i:i + 2], 16) for i in (0, 2, 4))
            pixel = Part(
                name="Pixel_%02d_%02d" % (row, col),
                x=ORIGIN_X + col * (PIXEL_SIZE + PIXEL_GAP),
                y=ORIGIN_Y + row * (PIXEL_SIZE + PIXEL_GAP),
                width=PIXEL_SIZE,
                height=PIXEL_SIZE,
            )
            pixel.color = color
            pixel.collidable = False
            pixel.z_index = 1
            pixel.script = PIXEL_SCRIPT % (row, col)
            pixel.props["row"] = {
                "value": row, "type": "int", "label": "Row", "default": row
            }
            pixel.props["col"] = {
                "value": col, "type": "int", "label": "Column", "default": col
            }
            world.objects.append(pixel)
    return world


def main():
    os.makedirs("projects", exist_ok=True)
    world = build_world()
    path = os.path.join("projects", PROJECT_NAME + ".json")
    world.save(path)
    save_thumbnail(make_image_rows())
    print("Saved project ->", path)
    print("Created %d scripted Parts in row-major order (%d rows x %d columns)." %
          (GRID_WIDTH * GRID_HEIGHT, GRID_HEIGHT, GRID_WIDTH))
    print("Embedded the source image as per-pixel RGB colors.")
    print("Pixel names use Pixel_row_column, for example Pixel_00_00 and Pixel_31_31.")


if __name__ == "__main__":
    main()
