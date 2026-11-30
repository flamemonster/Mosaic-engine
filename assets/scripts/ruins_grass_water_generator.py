# Procedural grass and ruin generator for the 1024x1024 atlas in
# Top-down Movement Tutorial/assets/tiles/tileset.png, sliced at 16x16.
# Attach to a World Script. The Tilemap must be named "Terrain" and use
# that atlas with tile_size = 16.
#
# Atlas IDs are zero-based: id = source_row * 64 + source_column.
# Grass variations come from the grass patch at atlas columns 0-15,
# rows 0-7. The small rectangular ruin is stamped from columns 16-21,
# rows 0-7. The stamp skips the transparent cells so the grass shows
# through its open center.

TERRAIN_NAME = "Terrain"
SEED = 4817
BUDGET_PER_FRAME = 500
ATLAS_COLUMNS = 64

terrain = None
pending = []


def _atlas_id(col, row):
    return row * ATLAS_COLUMNS + col


def _grass_id(col, row):
    # The top-left patch contains subtly varied grass cells.
    n = min(127, int(math.noise(col * 0.31, row * 0.31, SEED, 120) * 128))
    source_col = n % 16
    source_row = n // 16
    return _atlas_id(source_col, source_row)


def _queue_ruin(left, top):
    # Occupied cells of the 6x8 ruin stamp in the source atlas.
    # Dots are transparent openings and are left as grass.
    shape = ["######",
             "#....#",
             "#....#",
             "#....#",
             "######",
             "######",
             "######",
             "######"]
    for dy in range(8):
        for dx in range(6):
            if shape[dy][dx] != "#":
                continue
            tile_id = _atlas_id(16 + dx, dy)
            solid = (dy == 0 or dy == 4 or dx == 0 or dx == 5)
            pending.append((left + dx, top + dy, tile_id, solid))


def on_start():
    global terrain, pending
    terrain = world.find(TERRAIN_NAME)
    pending = []
    if terrain is None:
        return

    # Queue ruins first so the grass jobs below are processed first (jobs
    # are popped from the end), then stamp the structures over the grass.
    step_x = 22
    step_y = 17
    for top in range(2, terrain.rows - 8, step_y):
        for left in range(2, terrain.columns - 6, step_x):
            chance = math.noise(left * 0.17, top * 0.17, SEED, 360)
            if chance > 0.28:
                _queue_ruin(left, top)

    for row in range(terrain.rows):
        for col in range(terrain.columns):
            pending.append((col, row, _grass_id(col, row), False))


def on_update(dt):
    global pending
    if terrain is None or not pending:
        return

    count = min(BUDGET_PER_FRAME, len(pending))
    for _ in range(count):
        col, row, tile_id, solid = pending.pop()
        terrain.set_tile(col, row, tile_id)
        terrain.set_solid(col, row, solid)
