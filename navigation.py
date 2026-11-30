"""Grid based navigation helpers for 2D game worlds.

The public API works in world pixels. A grid is generated from solid object
colliders and tilemap collision data, then A* returns pixel-center waypoints.
It is intentionally rebuilt for each query so moving obstacles are reflected.
"""

from heapq import heappop, heappush
from itertools import count
import math


def _solid_objects(world, ignore=None):
    from ui_objects import is_ui_type
    for obj in world.objects:
        if obj is ignore or obj.object_type == "Camera" or is_ui_type(obj.object_type):
            continue
        if not world.is_effectively_visible(obj) or not getattr(obj, "collidable", True):
            continue
        collider = next((c for c in getattr(obj, "components", [])
                         if c.comp_type == "Collider" and c.enabled), None)
        if collider is not None and collider.is_trigger:
            continue
        yield obj, collider


def _cell_is_blocked(world, x, y, cell_size, actor_width, actor_height,
                     ignore=None, obstacles=None, clearance=0.0):
    # Test the actor's footprint at the proposed cell center, not just its
    # center point, so wide actors do not route through narrow gaps.
    clearance = max(0.0, float(clearance))
    left = x - actor_width * 0.5 - clearance
    top = y - actor_height * 0.5 - clearance
    right = x + actor_width * 0.5 + clearance
    bottom = y + actor_height * 0.5 + clearance
    for obj, collider in obstacles if obstacles is not None else _solid_objects(world, ignore):
        if obj.object_type == "Tilemap":
            # Tilemaps expose their solid cells through the physics helper.
            continue
        if collider:
            ox = obj.x + collider.offset_x
            oy = obj.y + collider.offset_y
            ow = collider.col_width if collider.col_width > 0 else obj.width
            oh = collider.col_height if collider.col_height > 0 else obj.height
        else:
            ox, oy, ow, oh = obj.x, obj.y, obj.width, obj.height
        if left < ox + ow and right > ox and top < oy + oh and bottom > oy:
            return True
    # Use the engine's tile collision grid, including streamed tilemap cells.
    try:
        from physics import tiles_block_rect
        if tiles_block_rect(world, left, top, max(0.001, actor_width), max(0.001, actor_height)):
            return True
    except Exception:
        pass
    return False


def _point_cell(point, cell_size):
    return (int(math.floor(float(point[0]) / cell_size)),
            int(math.floor(float(point[1]) / cell_size)))


def _center(cell, cell_size):
    return ((cell[0] + 0.5) * cell_size, (cell[1] + 0.5) * cell_size)


def find_path(world, start_x, start_y, goal_x, goal_y, cell_size=32,
              actor_width=1, actor_height=1, ignore=None, max_nodes=20000,
              clearance=8.0):
    """Return A* waypoints in world pixels, or [] if no path exists.

    The first point is the start cell center and the last point is the goal
    cell center. Diagonal moves are allowed only when both adjacent cardinal
    cells are clear, preventing corner cutting.
    """
    cell_size = max(4.0, float(cell_size))
    actor_width = max(0.0, float(actor_width))
    actor_height = max(0.0, float(actor_height))
    start = _point_cell((start_x, start_y), cell_size)
    goal = _point_cell((goal_x, goal_y), cell_size)
    obstacles = list(_solid_objects(world, ignore))

    # Bound the search to the level's occupied extent plus a small margin.
    xs = [start[0], goal[0]]
    ys = [start[1], goal[1]]
    for obj, _ in obstacles:
        if obj.object_type == "Tilemap":
            xs.extend((int(math.floor(obj.x / cell_size)),
                       int(math.floor((obj.x + obj.width) / cell_size))))
            ys.extend((int(math.floor(obj.y / cell_size)),
                       int(math.floor((obj.y + obj.height) / cell_size))))
        else:
            xs.extend((int(math.floor(obj.x / cell_size)),
                       int(math.floor((obj.x + obj.width) / cell_size))))
            ys.extend((int(math.floor(obj.y / cell_size)),
                       int(math.floor((obj.y + obj.height) / cell_size))))
    margin = 8
    bounds = (min(xs) - margin, min(ys) - margin,
              max(xs) + margin, max(ys) + margin)
    if start == goal:
        return [_center(start, cell_size)]

    blocked_cache = {}
    def blocked(cell):
        if cell not in blocked_cache:
            px, py = _center(cell, cell_size)
            blocked_cache[cell] = _cell_is_blocked(
                world, px, py, cell_size, actor_width, actor_height,
                ignore=ignore, obstacles=obstacles, clearance=clearance)
        return blocked_cache[cell]

    # Permit a goal within an obstacle to resolve to the closest nearby free
    # cell; this is useful when chasing a target whose collider is solid.
    if blocked(goal):
        candidates = []
        for radius in range(1, 5):
            for dx in range(-radius, radius + 1):
                for dy in range(-radius, radius + 1):
                    if max(abs(dx), abs(dy)) != radius:
                        continue
                    cell = (goal[0] + dx, goal[1] + dy)
                    if not blocked(cell):
                        candidates.append(cell)
            if candidates:
                goal = min(candidates, key=lambda c: (c[0] - goal[0]) ** 2 + (c[1] - goal[1]) ** 2)
                break
        else:
            return []
    if blocked(start):
        return []

    def heuristic(a, b):
        dx, dy = abs(a[0] - b[0]), abs(a[1] - b[1])
        return max(dx, dy) + (math.sqrt(2) - 1) * min(dx, dy)

    serial = count()
    frontier = [(heuristic(start, goal), next(serial), start)]
    came_from = {}
    cost = {start: 0.0}
    steps = 0
    directions = ((1, 0, 1.0), (-1, 0, 1.0), (0, 1, 1.0), (0, -1, 1.0),
                  (1, 1, math.sqrt(2)), (1, -1, math.sqrt(2)),
                  (-1, 1, math.sqrt(2)), (-1, -1, math.sqrt(2)))
    while frontier and steps < int(max_nodes):
        _, _, current = heappop(frontier)
        if current == goal:
            path = [current]
            while path[-1] != start:
                path.append(came_from[path[-1]])
            path.reverse()
            return [_center(cell, cell_size) for cell in path]
        steps += 1
        for dx, dy, move_cost in directions:
            nxt = (current[0] + dx, current[1] + dy)
            if not (bounds[0] <= nxt[0] <= bounds[2] and bounds[1] <= nxt[1] <= bounds[3]):
                continue
            if blocked(nxt):
                continue
            if dx and dy and (blocked((current[0] + dx, current[1])) or
                              blocked((current[0], current[1] + dy))):
                continue
            new_cost = cost[current] + move_cost
            if new_cost >= cost.get(nxt, float("inf")):
                continue
            cost[nxt] = new_cost
            came_from[nxt] = current
            heappush(frontier, (new_cost + heuristic(nxt, goal), next(serial), nxt))
    return []


def line_of_sight(world, x1, y1, x2, y2, ignore=None, cell_size=8):
    """Return whether a segment is clear of solid objects and tile cells."""
    dx, dy = float(x2) - float(x1), float(y2) - float(y1)
    distance = math.hypot(dx, dy)
    if distance <= 0.001:
        return True
    count_steps = max(1, int(math.ceil(distance / max(2.0, float(cell_size)))))
    obstacles = list(_solid_objects(world, ignore))
    for i in range(1, count_steps):
        t = i / count_steps
        if _cell_is_blocked(world, x1 + dx * t, y1 + dy * t, 0.01,
                            0.01, 0.01, ignore=ignore, obstacles=obstacles):
            return False
    return True


class NavigationAgent:
    """Small reusable path follower for script-driven top-down actors.

    Scripts choose a destination or patrol route and call update(dt). The
    agent replans at a bounded interval and moves with axis sliding against
    the same static geometry used by pathfinding.
    """

    def __init__(self, world, actor, speed=100, cell_size=32,
                 repath_interval=0.35, arrive_distance=5, clearance=8.0):
        self.world = world
        self.actor = actor
        self.speed = max(0.0, float(speed))
        self.cell_size = max(4.0, float(cell_size))
        self.repath_interval = max(0.05, float(repath_interval))
        self.arrive_distance = max(0.5, float(arrive_distance))
        self.clearance = max(0.0, float(clearance))
        self.destination = None
        self.path = []
        self.waypoint = 0
        self._repath = 0.0
        self._patrol = []
        self._patrol_index = 0
        self._chase_target = None
        self._chase_range = float("inf")

    @property
    def is_moving(self):
        return self.destination is not None and bool(self.path)

    @property
    def has_path(self):
        return bool(self.path)

    def set_destination(self, x, y):
        self._chase_target = None
        self._patrol = []
        self.destination = (float(x), float(y))
        self._repath = self.repath_interval
        return self

    def set_patrol(self, points, loop=True):
        self._patrol = [(float(p[0]), float(p[1])) for p in points]
        self._patrol_index = 0
        self._patrol_loop = bool(loop)
        self._chase_target = None
        self.destination = self._patrol[0] if self._patrol else None
        self._repath = self.repath_interval
        return self

    def chase(self, target, max_distance=float("inf")):
        self._patrol = []
        if hasattr(target, "_obj"):
            target = object.__getattribute__(target, "_obj")
        if self._chase_target is not target:
            self._repath = self.repath_interval
        self._chase_target = target
        self._chase_range = max(0.0, float(max_distance))
        return self

    def stop(self):
        self.destination = None
        self.path = []
        self._patrol = []
        self._chase_target = None

    def _target_position(self, target):
        if hasattr(target, "_obj"):
            target = object.__getattribute__(target, "_obj")
        if hasattr(target, "center_x"):
            return (float(target.center_x), float(target.center_y))
        if isinstance(target, (tuple, list)) and len(target) >= 2:
            return float(target[0]), float(target[1])
        return None

    def _rebuild_path(self):
        if self.destination is None:
            self.path, self.waypoint = [], 0
            return
        a = self.actor
        self.path = find_path(self.world, a.center_x, a.center_y,
                              self.destination[0], self.destination[1],
                              cell_size=self.cell_size, actor_width=a.width,
                              actor_height=a.height, ignore=a,
                              clearance=self.clearance)
        self.waypoint = 1 if len(self.path) > 1 else 0

    def update(self, dt):
        dt = max(0.0, min(0.25, float(dt)))
        actor = self.actor
        if self._chase_target is not None:
            target_pos = self._target_position(self._chase_target)
            if target_pos is None:
                self.stop()
                return False
            distance = math.hypot(target_pos[0] - actor.center_x,
                                  target_pos[1] - actor.center_y)
            if distance > self._chase_range or not line_of_sight(
                    self.world, actor.center_x, actor.center_y,
                    target_pos[0], target_pos[1], ignore=actor):
                self.destination = None
                self.path = []
                return False
            self.destination = target_pos
        if self.destination is None:
            return False
        self._repath -= dt
        if self._repath <= 0 or not self.path:
            self._rebuild_path()
            self._repath = self.repath_interval
        if not self.path:
            return False
        while self.waypoint < len(self.path):
            wx, wy = self.path[self.waypoint]
            dx, dy = wx - actor.center_x, wy - actor.center_y
            distance = math.hypot(dx, dy)
            if distance <= self.arrive_distance:
                self.waypoint += 1
                continue
            travel = min(distance, self.speed * dt)
            sx = dx / distance * travel
            sy = dy / distance * travel
            # Axis-separated movement provides wall sliding and respects
            # collider dimensions, tile collision, and trigger exclusions.
            if not _cell_is_blocked(self.world, actor.center_x + sx,
                                    actor.center_y, self.cell_size,
                                    actor.width, actor.height, ignore=actor,
                                    clearance=self.clearance):
                actor.x += sx
            if not _cell_is_blocked(self.world, actor.center_x,
                                    actor.center_y + sy, self.cell_size,
                                    actor.width, actor.height, ignore=actor,
                                    clearance=self.clearance):
                actor.y += sy
            return True
        self.path = []
        if self._patrol:
            next_index = self._patrol_index + 1
            if next_index >= len(self._patrol):
                if not getattr(self, "_patrol_loop", True):
                    self.destination = None
                    return False
                next_index = 0
            self._patrol_index = next_index
            self.destination = self._patrol[next_index]
            self._repath = 0.0
        elif self._chase_target is None:
            self.destination = None
        return False
