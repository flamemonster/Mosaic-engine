"""
physics.py — AABB physics + collision detection system

Physics:
  - Gravity + velocity integration for physics_enabled objects
  - Static collision resolution

Collision shapes:
  - Rectangle Parts (the default) use axis-aligned bounding box collision
    when rotation is 0 (the common case, and the fast path).
  - A Part/Sprite/Group with a non-zero rotation collides as a properly
    ROTATED rectangle (Separating Axis Theorem) — the collider always
    matches what's actually drawn, so a rotated platform or a spinning
    obstacle blocks/pushes things along its true rotated edges, not its
    loose unrotated bounding box. Applies to both overlap TESTING
    (is_touching, on_collision_*) and physics PUSH-OUT resolution.
  - Two Parts that both have shape="circle" collide as true circles
    (center-distance vs. summed radii), not rectangles — this matters for
    anything ball-shaped, where AABB collision feels wrong/early on the
    corners. Circles ignore rotation (a rotated circle is the same circle).
  - A circle Part against a rectangular one collides as circle-vs-box
    (closest-point-on-box test, NOT rotation-aware even if the box is
    rotated — a known simplification), so e.g. a rolling ball on a
    rectangular platform still gets a correctly-angled push-out instead
    of being treated as if it were square.
  - Everything else (triangle/hexagon Parts, Sprites, ...) still uses the
    rectangular bounding box (rotated if the object is rotated) — true
    per-shape polygon collision is out of scope.
  - world.raycast() is rotation-aware too — it tests against the
    object's true rotated box, not its loose unrotated bounds.

Collision Detection (all visible non-UI, non-Camera objects):
  - Broadphase uses a uniform spatial-hash grid over per-object AABBs, so
    far-apart objects are never exact-tested; only candidate pairs that
    share a grid cell (and whose AABBs overlap — with a small float
    tolerance so perfectly-flush objects are never dropped) run the exact
    shape-aware test.
  - on_collision_enter(other, side)  — first frame two objects touch
  - on_collision_stay(other, side)   — every frame they remain touching
  - on_collision_exit(other, side)   — first frame they stop touching
  - side = "top"|"bottom"|"left"|"right" (for circle collisions this is
    still derived from center offsets, same as rectangles — there's no
    separate circle-specific side computation)

Script usage:
  def on_collision_enter(other, side):
      if other.name == "Coin":
          other.visible = False

  def on_collision_stay(other, side):
      if other.name == "Lava" and side == "bottom":
          print("standing on lava!")

  def on_collision_exit(other, side):
      print(f"stopped touching {other.name}")

  # Manual check in on_update:
  def on_update(dt):
      if self.is_touching("Ground"):
          self.velocity_y = 0
"""

import math


GRAVITY        = 800.0
MAX_FALL_SPEED = 1200.0


class PhysicsEngine:
    """
    Runs AABB physics AND full collision detection with callbacks.
    update(world, dt, script_runner) must be called each frame.
    """

    def __init__(self):
        self.gravity         = GRAVITY
        self.gravity_x       = 0.0
        self.enabled         = False
        self.broadphase_cell = 64.0
        self._active_pairs   = set()   # pairs overlapping THIS frame
        self._previous_pairs = set()   # pairs overlapping LAST frame
        self._world_ref      = None    # kept so ObjectProxy helpers work

    def set_gravity(self, x, y):
        """Set scene gravity as world-space acceleration in px/s²."""
        self.gravity_x = float(x)
        self.gravity = float(y)

    def start(self):
        self.enabled         = True
        self._active_pairs   = set()
        self._previous_pairs = set()
        # Reset all spawner timers
        # (done in engine on play start)

    def stop(self):
        self.enabled         = False
        self._active_pairs   = set()
        self._previous_pairs = set()
        # Reset all spawner timers
        # (done in engine on play start)

    # ─── Main update ──────────────────────────────────────────────────────────

    def update(self, world, dt, script_runner=None):
        if not self.enabled:
            return

        self._world_ref = world

        # Cascade parent/child transform inheritance BEFORE collision
        # detection this frame, so a Group (or any parented object) that
        # a script moved/rotated/resized this frame carries its children
        # along in time for their collisions to be checked correctly.
        world.sync_all_hierarchies()

        from ui_objects import is_ui_type

        # physics_enabled and collidable are INDEPENDENT flags:
        #   physics_enabled — gets gravity + velocity integration every
        #                     frame, regardless of collidable.
        #   collidable      — participates in collision DETECTION,
        #                     push-out resolution, and on_collision_*
        #                     callbacks, regardless of physics_enabled.
        # They used to be wrongly entangled: `phys` (the list that
        # actually got gravity/velocity integration) was built by
        # filtering an ALREADY collidable-only list, so an object with
        # physics_enabled=True but collidable=False silently never
        # moved at all — physics_enabled was being ignored whenever
        # collidable was off. Building the two lists independently from
        # the same base set fixes that: a non-collidable object with
        # physics_enabled=True now still falls/moves under gravity, it
        # just passes through everything and never fires collision
        # events (which is what collidable=False is supposed to mean).
        base = [
            o for o in world.objects
            if world.is_effectively_visible(o)
            and o.object_type != "Camera"
            and not is_ui_type(o.object_type)
        ]
        simulated       = [o for o in base if o.physics_enabled]
        collidable      = [o for o in base if getattr(o, "collidable", True)]
        collidable_ids  = {id(o) for o in collidable}
        static          = [o for o in collidable if not o.physics_enabled]
        # Tilemaps with per-tile collision opted in — their SOLID CELLS
        # block movers, never their whole-bounds AABB (that's why
        # Tilemap.collidable stays False; a window covering a whole
        # region must not act as one giant box).
        tilemaps        = [o for o in base
                           if o.object_type == "Tilemap"
                           and getattr(o, "tile_collision", False)]

        # ── 1. Physics integration + static resolution ─────────────────────────
        for obj in simulated:
            # Apply PhysicsBody component if present
            pb = None
            for c in getattr(obj, "components", []):
                if c.comp_type == "PhysicsBody" and c.enabled:
                    pb = c; break

            gravity_scale = pb.gravity_scale if pb else 1.0
            gravity_x = self.gravity_x * gravity_scale
            gravity_y = self.gravity * gravity_scale
            obj.velocity_x += gravity_x * dt
            obj.velocity_y += gravity_y * dt
            gravity_len = math.hypot(gravity_x, gravity_y)
            if gravity_len > 0:
                gx, gy = gravity_x / gravity_len, gravity_y / gravity_len
                speed_along_gravity = obj.velocity_x * gx + obj.velocity_y * gy
                if speed_along_gravity > MAX_FALL_SPEED:
                    excess = speed_along_gravity - MAX_FALL_SPEED
                    obj.velocity_x -= gx * excess
                    obj.velocity_y -= gy * excess

            if pb:
                pb.apply_to(obj)

            obj.x += obj.velocity_x * dt
            obj.y += obj.velocity_y * dt

            # Only push out of / resolve against static geometry if THIS
            # object is ALSO collidable — physics_enabled alone should
            # never make an object collidable; collidable=False means it
            # deliberately passes through everything while still falling/
            # moving under gravity (e.g. decorative debris, a ghost).
            if id(obj) in collidable_ids:
                self._resolve_physics(obj, static)
                self._resolve_tiles(obj, tilemaps)

        # ── 2. Broad collision detection (respects Collider layers) ────────────
        # Pair scanning uses a uniform spatial-hash grid over each object's
        # AABB, so objects that can't possibly overlap (far apart) are never
        # exact-tested. The exact test below (_overlaps) is unchanged and
        # still decides what counts as touching.
        self._active_pairs = self._broadphase_pairs(collidable)

        # Resolve moving bodies against each other after their movement has
        # been integrated. The pair set is also used for callbacks below.
        self._resolve_dynamic_pairs(self._active_pairs, collidable, simulated)

        # ── 3. Fire callbacks ──────────────────────────────────────────────────
        if script_runner:
            entered = self._active_pairs   - self._previous_pairs
            staying = self._active_pairs   & self._previous_pairs
            exited  = self._previous_pairs - self._active_pairs

            by_id = {id(o): o for o in collidable}

            for pair in entered:
                a, b = self._pair_objs(pair, by_id)
                if a and b:
                    self._fire(script_runner, a, b, self._side(a, b), "on_collision_enter")
                    self._fire(script_runner, b, a, self._side(b, a), "on_collision_enter")

            for pair in staying:
                a, b = self._pair_objs(pair, by_id)
                if a and b:
                    self._fire(script_runner, a, b, self._side(a, b), "on_collision_stay")
                    self._fire(script_runner, b, a, self._side(b, a), "on_collision_stay")

            for pair in exited:
                a, b = self._pair_objs(pair, by_id)
                if a and b:
                    self._fire(script_runner, a, b, "none", "on_collision_exit")
                    self._fire(script_runner, b, a, "none", "on_collision_exit")

        self._previous_pairs = set(self._active_pairs)

        # ── Spawner components ─────────────────────────────────────────────────
        for obj in list(world.objects):
            for comp in getattr(obj, "components", []):
                if comp.comp_type == "Spawner" and comp.enabled:
                    comp.update(dt, obj, world, script_runner)

        # ── Particle components ────────────────────────────────────────────────
        for obj in list(world.objects):
            for comp in getattr(obj, "components", []):
                if comp.comp_type == "Particles" and comp.enabled:
                    comp.update(dt, obj, world)

        # ── Rig Animator components (object-based skeletal animation) ─────────
        for obj in list(world.objects):
            for comp in getattr(obj, "components", []):
                if comp.comp_type == "RigAnimator" and comp.enabled:
                    comp.rig.update(dt, obj, world)

        # ── Networked components — CLIENTS ONLY: smoothly interpolate
        # toward the latest transform received from the host instead of
        # snapping to it (the host doesn't need this — it IS the
        # authority, so it never has an incoming target to move toward).
        import builtins as _bt
        net = getattr(_bt, "_engine_network", None)
        if net is not None and net.is_client:
            for obj in list(world.objects):
                for comp in getattr(obj, "components", []):
                    if comp.comp_type == "Networked" and comp.enabled:
                        comp.update(dt, obj)

    # ─── Internal helpers ──────────────────────────────────────────────────────

    # ─── Broadphase (spatial hash) ────────────────────────────────────────────

    def _aabb(self, obj):
        """Axis-aligned bounding box for broadphase purposes. Rotated
        objects use their OBB's bounding box so the grid stays
        conservative (can only ever add potential pairs, never miss one);
        everything else is just its plain rect (which fully contains a
        circle's inscribed shape). Collider offsets/overrides apply."""
        if self._is_rotated(obj):
            corners = self._obb_corners(obj)
            xs = [c[0] for c in corners]
            ys = [c[1] for c in corners]
            return min(xs), min(ys), max(xs), max(ys)
        rx, ry, rw, rh = self._rect(obj)
        return rx, ry, rx + rw, ry + rh

    def _spatial_candidates(self, collidable):
        """Yield (i, j) index pairs (i < j) for objects that share at
        least one spatial-hash cell AND whose AABBs overlap — a cheap
        superset of the pairs that can possibly collide. Every truly
        overlapping pair shares a cell (their overlapping region falls
        inside one cell for both objects), so this never skips a real
        pair; it only prunes pairs too far apart to matter."""
        cell = self.broadphase_cell
        grid = {}
        aabbs = [self._aabb(o) for o in collidable]
        for i, (x0, y0, x1, y1) in enumerate(aabbs):
            for cx in range(int(x0 // cell), int(x1 // cell) + 1):
                for cy in range(int(y0 // cell), int(y1 // cell) + 1):
                    grid.setdefault((cx, cy), []).append(i)
        seen = set()
        eps = 1e-6
        for bucket in grid.values():
            for a in range(len(bucket)):
                ia = bucket[a]
                x0a, y0a, x1a, y1a = aabbs[ia]
                for b in range(a + 1, len(bucket)):
                    ib = bucket[b]
                    if ia == ib:
                        continue
                    key = (ia, ib) if ia < ib else (ib, ia)
                    if key in seen:
                        continue
                    x0b, y0b, x1b, y1b = aabbs[ib]
                    # Inclusive check with a tiny epsilon: perfectly-flush
                    # boxes land on the SAME projected floats, but a 1-ULP
                    # rounding difference would otherwise flip the strictly-
                    # equal case (exactly-touching objects ARE overlapping)
                    # and silently drop a real pair. Tolerating a hair of
                    # noise can only ever add harmless extra candidates,
                    # never skip a genuine collision.
                    if (x1a + eps >= x0b and x1b + eps >= x0a and
                            y1a + eps >= y0b and y1b + eps >= y0a):
                        seen.add(key)
                        yield key

    def _broadphase_pairs(self, collidable):
        """The set of actually-colliding pairs (as frozensets of object
        ids), found by running the exact shape-aware overlap test only on
        the candidates the spatial hash suggests."""
        pairs = set()
        for ia, ib in self._spatial_candidates(collidable):
            a, b = collidable[ia], collidable[ib]
            if not self._layers_match(a, b):
                continue
            if self._overlaps(a, b):
                pairs.add(frozenset((id(a), id(b))))
        return pairs

    def _pair_objs(self, pair, by_id):
        ids = list(pair)
        if len(ids) != 2:
            return None, None
        return by_id.get(ids[0]), by_id.get(ids[1])

    def _fire(self, runner, obj, other_obj, side, base):
        """Fire a collision callback on ALL script instances for obj — and,
        if obj belongs to a Group, on the Group's own script too, so you
        can write one collision handler for a whole multi-part object
        instead of duplicating it on every member.

        For trigger pairs the callback name is resolved PER INSTANCE:
        if the script defines the trigger-specific on_trigger_enter/stay/
        exit handler it gets that one; otherwise the classic
        on_collision_* handler fires, so every project built before
        trigger callbacks existed keeps working unchanged (coins, goals,
        checkpoints, ... listen on on_collision_enter to this day)."""
        from scripting import ObjectProxy
        is_trigger = self._is_trigger(obj) or self._is_trigger(other_obj)
        for inst in runner.get_instances(obj):
            if not inst._valid or not inst._enabled():
                continue
            fn_name = base
            if is_trigger:
                alt = self._TRIGGER_FNS.get(base, base)
                if alt in inst._globals:
                    fn_name = alt
            fn = inst._globals.get(fn_name)
            if callable(fn):
                inst._call(fn, ObjectProxy(other_obj), side)

        parent = getattr(obj, "parent", None)
        if parent is not None and getattr(parent, "object_type", None) == "Group":
            # Don't propagate a collision between two members of the SAME
            # group up to the group itself — that's an internal touch,
            # not the group touching something external.
            if getattr(other_obj, "parent", None) is parent:
                return
            for inst in runner.get_instances(parent):
                if not inst._valid or not inst._enabled():
                    continue
                fn_name = base
                if is_trigger:
                    alt = self._TRIGGER_FNS.get(base, base)
                    if alt in inst._globals:
                        fn_name = alt
                fn = inst._globals.get(fn_name)
                if callable(fn):
                    inst._call(fn, ObjectProxy(other_obj), side)

    def _side(self, a, b):
        """Which side of A is B hitting?"""
        axr = self._rect(a)
        bxr = self._rect(b)
        ax = axr[0] + axr[2] / 2;  ay = axr[1] + axr[3] / 2
        bx = bxr[0] + bxr[2] / 2;  by = bxr[1] + bxr[3] / 2
        dx = bx - ax;             dy = by - ay
        # overlap on each axis
        ox = (axr[2] / 2 + bxr[2] / 2) - abs(dx)
        oy = (axr[3] / 2 + bxr[3] / 2) - abs(dy)
        if ox < oy:
            return "right" if dx > 0 else "left"
        else:
            return "bottom" if dy > 0 else "top"

    def _collider(self, obj):
        for c in getattr(obj, "components", []):
            if c.comp_type == "Collider" and c.enabled:
                return c
        return None

    def _rect(self, obj):
        """Effective collision rect (x, y, w, h) for obj.

        Honors the Collider component's offset_x/offset_y and width/height
        overrides (a 0 override means "use the object's own size"), so the
        collision shape finally matches what the Properties panel lets you
        edit. Everything upstream — broadphase AABBs, overlap tests, push-
        out resolution, the collision side, and raycasts — reads through
        here. Objects with no Collider component keep their plain rect,
        exactly as before."""
        c = self._collider(obj)
        if c is None:
            return obj.x, obj.y, obj.width, obj.height
        w = c.col_width  if c.col_width  > 0 else obj.width
        h = c.col_height if c.col_height > 0 else obj.height
        return (obj.x + (c.offset_x or 0.0),
                obj.y + (c.offset_y or 0.0),
                w, h)

    def _layer(self, obj):
        c = self._collider(obj)
        return (c.layer or "all") if c else "all"

    def _mask(self, obj):
        """Bitmask collision gate (Collider.mask). A mask <= 0 means 'no
        restriction' (all bits set), so existing projects without a mask
        keep colliding exactly as before."""
        c = self._collider(obj)
        m = c.mask if c else -1
        return -1 if m <= 0 else m

    def _is_trigger(self, obj):
        c = self._collider(obj)
        return bool(c.is_trigger) if c else False

    def _layers_match(self, a, b):
        """Two objects collide if their string-layer rule passes AND, when
        both define bitmasks, the masks share at least one bit. The string
        rule (equal layer names, or either opting into "all") keeps every
        existing project working unchanged; the mask gate adds the classic
        layer/mask control for new work — set Collider.mask to e.g. 0b01 on
        enemy bullets and 0b10 on player bullets so they never hit each
        other while both still hitting the ground (mask -1 = everything)."""
        la, lb = self._layer(a), self._layer(b)
        if la != "all" and lb != "all" and la != lb:
            return False
        return (self._mask(a) & self._mask(b)) != 0

    # Callback names to use for a pair — trigger pairs get their own
    # on_trigger_enter/stay/exit callbacks so a zone (pressure plate, lava)
    # doesn't have to recheck is_trigger on every collision.
    _TRIGGER_FNS = {
        "on_collision_enter": "on_trigger_enter",
        "on_collision_stay":  "on_trigger_stay",
        "on_collision_exit":  "on_trigger_exit",
    }

    def _fn_for(self, a, b, base):
        """Trigger pairs get their own on_trigger_enter/stay/exit callback
        names so a zone (pressure plate, lava, checkpoint) doesn't have to
        check is_trigger on every collision. _fire performs the actual
        per-instance resolution (see its docstring): a script that defines
        the trigger handler gets it, anything older keeps getting
        on_collision_* as it always did."""
        if self._is_trigger(a) or self._is_trigger(b):
            return self._TRIGGER_FNS.get(base, base)
        return base

    def _resolve_physics(self, obj, statics):
        for s in statics:
            before_x, before_y = obj.x, obj.y
            velocity_x, velocity_y = obj.velocity_x, obj.velocity_y
            if not self._layers_match(obj, s):
                continue
            if self._is_trigger(obj) or self._is_trigger(s):
                continue   # triggers fire collision callbacks but never push
            obj_circle = self._is_circle(obj)
            s_circle   = self._is_circle(s)
            if obj_circle and s_circle:
                if not self._circle_overlap(obj, s):
                    continue
                self._resolve_circle_circle(obj, s)
                ox, oy, _ = self._circle_center_radius(obj)
                sx, sy, _ = self._circle_center_radius(s)
                length = math.hypot(ox - sx, oy - sy) or 1.0
                self._apply_contact(obj, s, (ox - sx) / length,
                                    (oy - sy) / length, velocity_x, velocity_y)
                continue
            if obj_circle or s_circle:
                circle, rect = (obj, s) if obj_circle else (s, obj)
                if not self._circle_rect_overlap(circle, rect):
                    continue
                self._resolve_circle_rect(obj, s, circle_is_obj=obj_circle)
                push_x, push_y = obj.x - before_x, obj.y - before_y
                length = math.hypot(push_x, push_y)
                if length > 1e-8:
                    self._apply_contact(obj, s, push_x / length, push_y / length,
                                        velocity_x, velocity_y)
                continue
            if self._is_rotated(obj) or self._is_rotated(s):
                self._resolve_obb(obj, s)
                push_x, push_y = obj.x - before_x, obj.y - before_y
                length = math.hypot(push_x, push_y)
                if length > 1e-8:
                    self._apply_contact(obj, s, push_x / length, push_y / length,
                                        velocity_x, velocity_y)
                continue
            if not self._aabb_overlap(obj, s):
                continue
            ox, oy, ow, oh = self._rect(obj)
            sx, sy, sw, sh = self._rect(s)
            l = (ox + ow) - sx
            r = (sx + sw) - ox
            t = (oy + oh) - sy
            b = (sy + sh) - oy
            m = min(l, r, t, b)
            if m == t:
                obj.y = sy - oh
                if obj.velocity_y > 0: obj.velocity_y = 0
            elif m == b:
                obj.y = sy + sh
                if obj.velocity_y < 0: obj.velocity_y = 0
            elif m == l:
                obj.x = sx - ow;  obj.velocity_x = 0
            elif m == r:
                obj.x = sx + sw;  obj.velocity_x = 0

            # Existing shape resolvers provide the accurate push direction.
            # Use the pre-contact velocity to apply restitution and friction.
            push_x, push_y = obj.x - before_x, obj.y - before_y
            length = math.hypot(push_x, push_y)
            if length > 1e-8:
                self._apply_contact(obj, s, push_x / length, push_y / length,
                                    velocity_x, velocity_y)

    def _body(self, obj):
        for component in getattr(obj, "components", []):
            if component.comp_type == "PhysicsBody" and component.enabled:
                return component
        return None

    def _collider_component(self, obj):
        for component in getattr(obj, "components", []):
            if component.comp_type == "Collider" and component.enabled:
                return component
        return None

    def _material(self, obj):
        body, collider = self._body(obj), self._collider_component(obj)
        friction = (body.friction if body else 1.0)
        if collider:
            friction *= collider.friction
        bounce = max(body.bounce if body else 0.0,
                     collider.bounce if collider else 0.0)
        return max(0.0, min(1.0, friction)), max(0.0, min(1.0, bounce))

    def _apply_contact(self, obj, surface, nx, ny, vx, vy):
        """Apply bounce and sliding friction using velocity before push-out."""
        friction, bounce = self._material(obj)
        _, surface_bounce = self._material(surface)
        bounce = max(bounce, surface_bounce)
        vn = vx * nx + vy * ny
        if vn < 0:
            vx -= (1.0 + bounce) * vn * nx
            vy -= (1.0 + bounce) * vn * ny
            tx, ty = -ny, nx
            tangent_speed = vx * tx + vy * ty
            surface_friction, _ = self._material(surface)
            amount = min(abs(tangent_speed), friction * surface_friction * abs(vn))
            sign = 1.0 if tangent_speed > 0 else -1.0
            vx -= sign * amount * tx
            vy -= sign * amount * ty
        obj.velocity_x, obj.velocity_y = vx, vy

    def _resolve_dynamic_pairs(self, pairs, collidable, simulated):
        by_id = {id(obj): obj for obj in collidable}
        moving_ids = {id(obj) for obj in simulated}
        for pair in pairs:
            a, b = self._pair_objs(pair, by_id)
            if not a or not b or id(a) not in moving_ids or id(b) not in moving_ids:
                continue
            if self._is_trigger(a) or self._is_trigger(b):
                continue
            body_a, body_b = self._body(a), self._body(b)
            mass_a = max(0.001, float(body_a.mass)) if body_a else 1.0
            mass_b = max(0.001, float(body_b.mass)) if body_b else 1.0
            inv_a, inv_b = 1.0 / mass_a, 1.0 / mass_b
            free_ax = not (body_a and body_a.freeze_x)
            free_ay = not (body_a and body_a.freeze_y)
            free_bx = not (body_b and body_b.freeze_x)
            free_by = not (body_b and body_b.freeze_y)

            if self._is_circle(a) and self._is_circle(b):
                ax, ay, ar = self._circle_center_radius(a)
                bx, by, br = self._circle_center_radius(b)
                dx, dy = bx - ax, by - ay
                distance = math.hypot(dx, dy)
                if distance > 1e-8:
                    nx, ny = dx / distance, dy / distance
                else:
                    nx, ny, distance = 1.0, 0.0, 0.0
                penetration = ar + br - distance
            else:
                ax, ay, aw, ah = self._rect(a)
                bx, by, bw, bh = self._rect(b)
                overlap_x = min(ax + aw, bx + bw) - max(ax, bx)
                overlap_y = min(ay + ah, by + bh) - max(ay, by)
                if overlap_x <= 0 or overlap_y <= 0:
                    continue
                if overlap_x < overlap_y:
                    nx = 1.0 if ax + aw / 2 < bx + bw / 2 else -1.0
                    ny, penetration = 0.0, overlap_x
                else:
                    ny = 1.0 if ay + ah / 2 < by + bh / 2 else -1.0
                    nx, penetration = 0.0, overlap_y

            if penetration <= 0:
                continue
            eff_a = inv_a * ((nx * nx if free_ax else 0) + (ny * ny if free_ay else 0))
            eff_b = inv_b * ((nx * nx if free_bx else 0) + (ny * ny if free_by else 0))
            total_inv = eff_a + eff_b
            if total_inv <= 1e-12:
                continue
            a.x -= nx * penetration * inv_a * (1 if free_ax else 0) / total_inv
            a.y -= ny * penetration * inv_a * (1 if free_ay else 0) / total_inv
            b.x += nx * penetration * inv_b * (1 if free_bx else 0) / total_inv
            b.y += ny * penetration * inv_b * (1 if free_by else 0) / total_inv

            rvx = b.velocity_x - a.velocity_x
            rvy = b.velocity_y - a.velocity_y
            along_normal = rvx * nx + rvy * ny
            if along_normal >= 0:
                continue
            _, bounce_a = self._material(a)
            _, bounce_b = self._material(b)
            impulse = -(1.0 + max(bounce_a, bounce_b)) * along_normal / total_inv
            ix, iy = impulse * nx, impulse * ny
            a.velocity_x -= ix * inv_a * (1 if free_ax else 0)
            a.velocity_y -= iy * inv_a * (1 if free_ay else 0)
            b.velocity_x += ix * inv_b * (1 if free_bx else 0)
            b.velocity_y += iy * inv_b * (1 if free_by else 0)

            friction_a, _ = self._material(a)
            friction_b, _ = self._material(b)
            tangent_x, tangent_y = rvx - along_normal * nx, rvy - along_normal * ny
            tangent_len = math.hypot(tangent_x, tangent_y)
            if tangent_len > 1e-8:
                tangent_x, tangent_y = tangent_x / tangent_len, tangent_y / tangent_len
                tangent_inv = (
                    inv_a * ((tangent_x ** 2 if free_ax else 0) +
                             (tangent_y ** 2 if free_ay else 0)) +
                    inv_b * ((tangent_x ** 2 if free_bx else 0) +
                             (tangent_y ** 2 if free_by else 0)))
                if tangent_inv <= 1e-12:
                    continue
                jt = -(rvx * tangent_x + rvy * tangent_y) / tangent_inv
                limit = impulse * math.sqrt(friction_a * friction_b)
                jt = max(-limit, min(limit, jt))
                a.velocity_x -= jt * tangent_x * inv_a * (1 if free_ax else 0)
                a.velocity_y -= jt * tangent_y * inv_a * (1 if free_ay else 0)
                b.velocity_x += jt * tangent_x * inv_b * (1 if free_bx else 0)
                b.velocity_y += jt * tangent_y * inv_b * (1 if free_by else 0)

    # ─── Per-tile collision (Tilemap.tile_collision) ────────────────────────
    # Solid CELLS of an opted-in tilemap are tested as raw static rects
    # against the mover — only the handful of cells overlapping its AABB
    # ever get tested, so a huge streamed world costs the same as a small
    # hand-made one.

    def _resolve_tiles(self, obj, tilemaps):
        if not tilemaps or self._is_trigger(obj):
            return
        for tm in tilemaps:
            if not tm.visible:
                continue
            ts = tm.tile_size
            if self._is_circle(obj):
                cx, cy, r = self._circle_center_radius(obj)
                bx, by, bw, bh = cx - r, cy - r, r * 2.0, r * 2.0
                circle = True
            else:
                bx, by, bw, bh = self._rect(obj)
                circle = False
            c0 = int((bx - tm.x) // ts) - 1
            r0 = int((by - tm.y) // ts) - 1
            c1 = int((bx + bw - tm.x) // ts) + 1
            r1 = int((by + bh - tm.y) // ts) + 1
            for rr in range(r0, r1 + 1):
                for cc in range(c0, c1 + 1):
                    if not tm.is_solid(tm.origin_col + cc, tm.origin_row + rr):
                        continue
                    trx, trry = tm.x + cc * ts, tm.y + rr * ts
                    before_x, before_y = obj.x, obj.y
                    velocity_x, velocity_y = obj.velocity_x, obj.velocity_y
                    if circle:
                        self._push_circle_out_of_tile(obj, trx, trry, ts)
                    else:
                        self._push_rect_out_of_tile(obj, trx, trry, ts)
                    push_x, push_y = obj.x - before_x, obj.y - before_y
                    length = math.hypot(push_x, push_y)
                    if length > 1e-8:
                        self._apply_contact(obj, tm, push_x / length, push_y / length,
                                            velocity_x, velocity_y)

    def _push_circle_out_of_tile(self, obj, trx, trry, ts):
        """Same closest-point-normal push as _resolve_circle_rect, but
        against a raw tile rect."""
        cx, cy, r = self._circle_center_radius(obj)
        closest_x = max(trx, min(cx, trx + ts))
        closest_y = max(trry, min(cy, trry + ts))
        dx, dy = cx - closest_x, cy - closest_y
        dist = math.hypot(dx, dy)
        if dist < 1e-6:
            # Center inside the tile — exit through the nearest edge,
            # pushing the circle fully clear (distance to that edge PLUS
            # the radius), so one update is enough even from deep inside.
            ox = cx - (trx + ts / 2)
            oy = cy - (trry + ts / 2)
            if abs(ox) > abs(oy):
                if ox > 0:
                    nx, ny = 1.0, 0.0
                    penetration = (trx + ts - cx) + r
                else:
                    nx, ny = -1.0, 0.0
                    penetration = (cx - trx) + r
            else:
                if oy > 0:
                    nx, ny = 0.0, 1.0
                    penetration = (trry + ts - cy) + r
                else:
                    nx, ny = 0.0, -1.0
                    penetration = (cy - trry) + r
        else:
            nx, ny = dx / dist, dy / dist
            penetration = r - dist
        if penetration <= 0:
            return
        obj.x += nx * penetration
        obj.y += ny * penetration
        vn = obj.velocity_x * nx + obj.velocity_y * ny
        if vn < 0:
            obj.velocity_x -= vn * nx
            obj.velocity_y -= vn * ny

    def _push_rect_out_of_tile(self, obj, trx, trry, ts):
        """Four-side min-overlap push (same idea as the AABB branch of
        _resolve_physics) against a raw tile rect. The overlap test is
        EXCLUSIVE — flush contact doesn't count, so an actor resting on
        the floor isn't zeroed every single frame just for touching it."""
        ox, oy, ow, oh = self._rect(obj)
        if not (ox < trx + ts and ox + ow > trx and
                oy < trry + ts and oy + oh > trry):
            return
        l = (ox + ow) - trx
        r = (trx + ts) - ox
        t = (oy + oh) - trry
        b = (trry + ts) - oy
        m = min(l, r, t, b)
        if m == t:
            obj.y = trry - oh
            if obj.velocity_y > 0: obj.velocity_y = 0
        elif m == b:
            obj.y = trry + ts
            if obj.velocity_y < 0: obj.velocity_y = 0
        elif m == l:
            obj.x = trx - ow; obj.velocity_x = 0
        elif m == r:
            obj.x = trx + ts; obj.velocity_x = 0

    # ─── Circle collision helpers ───────────────────────────────────────────

    def _is_circle(self, obj):
        """True for a Part whose shape is set to 'circle'. Everything else
        (rectangle/triangle/hexagon Parts, Sprites, Groups, ...) collides
        as a rectangle as before."""
        return getattr(obj, "shape", None) == "circle"

    def _circle_center_radius(self, obj):
        """Circle is inscribed in the object's collision rect (Collider
        overrides apply) — same box the renderer draws the circle into.
        radius is based on the smaller dimension so a non-square box still
        gives a sane circle instead of an oval poking outside its own box."""
        rx, ry, rw, rh = self._rect(obj)
        cx = rx + rw / 2
        cy = ry + rh / 2
        r  = min(rw, rh) / 2
        return cx, cy, r

    def _circle_overlap(self, a, b):
        ax, ay, ar = self._circle_center_radius(a)
        bx, by, br = self._circle_center_radius(b)
        dx, dy = bx - ax, by - ay
        rad_sum = ar + br
        # Inclusive (<=), matching _aabb_overlap's "flush counts as
        # touching" behavior, for the same on_collision_enter reasons.
        return (dx * dx + dy * dy) <= (rad_sum * rad_sum)

    def _circle_rect_overlap(self, circle, rect):
        cx, cy, r = self._circle_center_radius(circle)
        rx, ry, rw, rh = self._rect(rect)
        closest_x = max(rx, min(cx, rx + rw))
        closest_y = max(ry, min(cy, ry + rh))
        dx, dy = cx - closest_x, cy - closest_y
        return (dx * dx + dy * dy) <= (r * r)

    def _resolve_circle_circle(self, obj, s):
        """Push `obj` (the moving one — `s` is always static here) out
        along the line between the two centers, and cancel the velocity
        component driving it further into `s`."""
        ox, oy, orad = self._circle_center_radius(obj)
        sx, sy, srad = self._circle_center_radius(s)
        dx, dy = ox - sx, oy - sy
        dist = math.hypot(dx, dy)
        min_dist = orad + srad
        if dist < 1e-6:
            # Exactly coincident centers — arbitrary push direction so we
            # don't divide by zero.
            nx, ny = 0.0, -1.0
            dist = 0.0
        else:
            nx, ny = dx / dist, dy / dist
        penetration = min_dist - dist
        obj.x += nx * penetration
        obj.y += ny * penetration
        vn = obj.velocity_x * nx + obj.velocity_y * ny
        if vn < 0:
            obj.velocity_x -= vn * nx
            obj.velocity_y -= vn * ny

    def _resolve_circle_rect(self, obj, s, circle_is_obj):
        """Push the moving object (`obj`) out of the static one (`s`)
        along the circle-vs-box normal, whichever of the two is the
        circle. Falls back to a simple center-offset push if the
        circle's center is exactly on/inside the box edge (closest-point
        distance is zero, so there's no well-defined normal to use)."""
        circle = obj if circle_is_obj else s
        rect   = s   if circle_is_obj else obj
        cx, cy, r = self._circle_center_radius(circle)
        rx, ry, rw, rh = self._rect(rect)
        closest_x = max(rx, min(cx, rx + rw))
        closest_y = max(ry, min(cy, ry + rh))
        dx, dy = cx - closest_x, cy - closest_y
        dist = math.hypot(dx, dy)
        if dist < 1e-6:
            # Circle center is inside the rect — push along whichever
            # axis has the smaller overlap, same idea as the old
            # rectangle-vs-rectangle four-side method.
            rect_cx = rx + rw / 2
            rect_cy = ry + rh / 2
            ox, oy = cx - rect_cx, cy - rect_cy
            if abs(ox) > abs(oy):
                nx, ny = (1.0 if ox > 0 else -1.0), 0.0
            else:
                nx, ny = 0.0, (1.0 if oy > 0 else -1.0)
            penetration = r
        else:
            nx, ny = dx / dist, dy / dist
            penetration = r - dist

        # The normal above points from the rect's closest point toward
        # the circle's center. If the circle is the one moving, push it
        # further along that direction; if the rect is the one moving,
        # push it the opposite way.
        push = penetration if circle_is_obj else -penetration
        obj.x += nx * push
        obj.y += ny * push
        vn = obj.velocity_x * nx + obj.velocity_y * ny
        into_surface = (vn < 0) if circle_is_obj else (vn > 0)
        if into_surface:
            obj.velocity_x -= vn * nx
            obj.velocity_y -= vn * ny

    # ─── Rotated rectangle (OBB) collision — Separating Axis Theorem ───────────
    # Every other collision path here treats a Part's box as always
    # axis-aligned, ignoring `rotation` entirely — fine until the object
    # is actually rotated (e.g. with the Rotate tool), at which point the
    # VISUAL shape and the COLLISION shape would disagree. This path only
    # activates when an object's rotation is non-zero, so the plain,
    # cheaper AABB path above still handles the (overwhelmingly common)
    # unrotated case exactly as before.

    def _is_rotated(self, obj):
        return abs(getattr(obj, "rotation", 0.0)) > 0.01

    def _obb_corners(self, obj):
        """4 world-space corners of obj's rotated collision rect, matching
        the EXACT rotation the renderer draws (pygame.transform.rotate(surf,
        -obj.rotation)) — verified empirically, not just derived, so the
        collider always lines up with what's on screen. Collider
        offsets/overrides apply."""
        rx, ry, rw, rh = self._rect(obj)
        cx = rx + rw / 2
        cy = ry + rh / 2
        hw, hh = rw / 2, rh / 2
        rad = math.radians(obj.rotation)
        cos_a, sin_a = math.cos(rad), math.sin(rad)
        local = ((-hw, -hh), (hw, -hh), (hw, hh), (-hw, hh))
        return [(cx + lx * cos_a - ly * sin_a, cy + lx * sin_a + ly * cos_a)
                for lx, ly in local]

    def _obb_axes(self, corners):
        """The 2 unique perpendicular-to-edge axes for a rectangle (a
        rectangle only has 2 unique edge directions)."""
        axes = []
        for i in range(2):
            p1, p2 = corners[i], corners[i + 1]
            ex, ey = p2[0] - p1[0], p2[1] - p1[1]
            length = math.hypot(ex, ey) or 1.0
            axes.append((-ey / length, ex / length))
        return axes

    def _project_corners(self, corners, axis):
        dots = [cx * axis[0] + cy * axis[1] for cx, cy in corners]
        return min(dots), max(dots)

    def _obb_overlap_and_mtv(self, a, b):
        """SAT test for two rectangles, at least one of which is rotated.
        Returns (overlapping, mtv) — mtv is the minimum translation
        vector that pushes `a` fully clear of `b` along the axis of
        least penetration, or None if not overlapping.

        Inclusive (overlap >= 0, not strictly > 0): an object resting
        EXACTLY flush against another (zero gap — the common case the
        instant something lands) still counts as touching. Getting this
        wrong silently eats on_collision_enter/is_touching for the most
        common collision there is — see _aabb_overlap's comment for the
        identical pitfall on the unrotated path."""
        ca, cb = self._obb_corners(a), self._obb_corners(b)
        axes = self._obb_axes(ca) + self._obb_axes(cb)
        min_overlap, min_axis = None, None
        for axis in axes:
            amin, amax = self._project_corners(ca, axis)
            bmin, bmax = self._project_corners(cb, axis)
            overlap = min(amax, bmax) - max(amin, bmin)
            if overlap < 0:
                return False, None
            if min_overlap is None or overlap < min_overlap:
                min_overlap, min_axis = overlap, axis
        ar = self._rect(a)
        br = self._rect(b)
        acx, acy = ar[0] + ar[2] / 2, ar[1] + ar[3] / 2
        bcx, bcy = br[0] + br[2] / 2, br[1] + br[3] / 2
        dvec = (acx - bcx, acy - bcy)
        if dvec[0] * min_axis[0] + dvec[1] * min_axis[1] < 0:
            min_axis = (-min_axis[0], -min_axis[1])
        return True, (min_axis[0] * min_overlap, min_axis[1] * min_overlap)

    def _resolve_obb(self, obj, s):
        """Push `obj` out of static `s` along the SAT minimum translation
        vector, and cancel the velocity component driving it further in
        — the rotated-rectangle equivalent of the AABB four-side method
        above."""
        overlap, mtv = self._obb_overlap_and_mtv(obj, s)
        if not overlap:
            return
        obj.x += mtv[0]
        obj.y += mtv[1]
        length = math.hypot(mtv[0], mtv[1]) or 1.0
        nx, ny = mtv[0] / length, mtv[1] / length
        vn = obj.velocity_x * nx + obj.velocity_y * ny
        if vn < 0:
            obj.velocity_x -= vn * nx
            obj.velocity_y -= vn * ny

    def _overlaps(self, a, b):
        """True if a and b overlap OR are exactly flush/touching (zero
        gap). Dispatches to circle-circle / circle-rect / rotated-rect /
        plain-rect based on each object's shape and rotation (see module
        docstring)."""
        a_circle = self._is_circle(a)
        b_circle = self._is_circle(b)
        if a_circle and b_circle:
            return self._circle_overlap(a, b)
        if a_circle or b_circle:
            circle, rect = (a, b) if a_circle else (b, a)
            return self._circle_rect_overlap(circle, rect)
        if self._is_rotated(a) or self._is_rotated(b):
            overlap, _ = self._obb_overlap_and_mtv(a, b)
            return overlap
        return self._aabb_overlap(a, b)

    def _aabb_overlap(self, a, b):
        """Plain rectangle-vs-rectangle overlap test, inclusive (<=/ >=)
        so flush/touching objects still count as colliding. Using strict
        < / > here meant that the instant a falling physics object
        landed, _resolve_physics would push it to be perfectly flush
        with the ground (zero overlap) — and THIS check, run right
        after, would then say they're no longer touching at all. That
        silently ate on_collision_enter for the single most common case
        there is: something landing on the ground. Collider
        offsets/overrides apply."""
        ax, ay, aw, ah = self._rect(a)
        bx, by, bw, bh = self._rect(b)
        return (ax <= bx + bw and ax + aw >= bx and
                ay <= by + bh and ay + ah >= by)

    # ─── Query helpers (called from scripts via self.is_touching etc.) ─────────

    def is_touching(self, obj, name):
        """True if obj overlaps the object named 'name'."""
        if not self._world_ref:
            return False
        other = next((o for o in self._world_ref.objects if o.name == name), None)
        return other is not None and self._overlaps(obj, other)

    def is_touching_type(self, obj, obj_type):
        """True if obj overlaps any object of the given type string."""
        if not self._world_ref:
            return False
        return any(self._overlaps(obj, o)
                   for o in self._world_ref.objects
                   if o is not obj and o.object_type == obj_type)

    def raycast(self, ox, oy, dx, dy, max_distance=1000.0, exclude=None,
                layer=None, mask=None):
        """
        Cast a ray from (ox, oy) in direction (dx, dy) (need not be normalized)
        up to max_distance. Returns (hit_object, hit_x, hit_y, distance) for the
        closest collidable object hit, or (None, None, None, None) if nothing
        was hit. `exclude` is an object to ignore (usually the caster itself).

        Optional filters (both can be used together):
          layer — only hit objects whose Collider layer equals `layer`, or
                  opted into "all". None = no string-layer filter.
          mask  — only hit objects whose Collider bitmask overlaps `mask`.
                  None = no mask filter.
        Collider offsets/overrides apply to the tested shape.
        """
        length = (dx * dx + dy * dy) ** 0.5
        if length == 0:
            return None, None, None, None
        dx, dy = dx / length, dy / length

        if not self._world_ref:
            return None, None, None, None

        from ui_objects import is_ui_type
        best = None
        best_dist = max_distance

        for o in self._world_ref.objects:
            if o is exclude or not o.visible:
                continue
            if o.object_type == "Camera" or is_ui_type(o.object_type):
                continue
            if not getattr(o, "collidable", True):
                continue
            if layer is not None:
                ol = self._layer(o)
                if ol != layer and ol != "all":
                    continue
            if mask is not None and (self._mask(o) & mask) == 0:
                continue

            t = self._ray_obb(ox, oy, dx, dy, o, best_dist)
            if t is not None and t < best_dist:
                best_dist = t
                best = o

        # Solid cells of tile_collision tilemaps — sampled along the ray
        # within the map's bounds. The tilemap itself is returned as the
        # hit object (it has no per-cell collider objects).
        for o in self._world_ref.objects:
            if o is exclude or not o.visible:
                continue
            if o.object_type != "Tilemap" or not getattr(o, "tile_collision", False):
                continue
            t = self._ray_tiles(ox, oy, dx, dy, o, best_dist)
            if t is not None and t < best_dist:
                best_dist = t
                best = o

        if best is None:
            return None, None, None, None
        return best, ox + dx * best_dist, oy + dy * best_dist, best_dist

    def _ray_tiles(self, ox, oy, dx, dy, tm, max_t):
        """Nearest solid-cell hit distance along the ray, or None. Quick
        bounds reject first, then samples every ~half a tile; the hit
        distance is accurate to that step, which is fine for line-of-
        sight / projectile checks."""
        t0 = self._ray_aabb(ox, oy, dx, dy, tm.x, tm.y, tm.width, tm.height, max_t)
        if t0 is None:
            return None
        ts = tm.tile_size
        step = max(1.0, ts * 0.5)
        t = t0
        while t <= max_t:
            px = ox + dx * t
            py = oy + dy * t
            cc = int((px - tm.x) // ts)
            rr = int((py - tm.y) // ts)
            if tm.is_solid(tm.origin_col + cc, tm.origin_row + rr):
                # Binary-refine between the last clear sample and this
                # hit so the reported point sits on the cell boundary,
                # not up to half a tile past it.
                lo = max(t0, t - step)
                hi = t
                for _ in range(12):
                    mid = (lo + hi) * 0.5
                    mx = ox + dx * mid
                    my = oy + dy * mid
                    mc = int((mx - tm.x) // ts)
                    mr = int((my - tm.y) // ts)
                    if tm.is_solid(tm.origin_col + mc, tm.origin_row + mr):
                        hi = mid
                    else:
                        lo = mid
                return hi
            t += step
        return None

    def _ray_obb(self, ox, oy, dx, dy, obj, max_t):
        """Ray vs. a (possibly rotated) object's box. Rotation-aware:
        transforms the ray into the object's local, unrotated space
        (around its center, using the same rotation convention as
        _obb_corners/contains_point) and reuses the plain slab test
        there — a ray parameter t is a scalar distance along the ray, so
        it's unchanged by that rotation and can be used directly as the
        world-space hit distance. Falls back to the plain axis-aligned
        test with zero overhead when the object isn't rotated."""
        rotation = getattr(obj, "rotation", 0.0)
        if not rotation:
            rx, ry, rw, rh = self._rect(obj)
            return self._ray_aabb(ox, oy, dx, dy, rx, ry, rw, rh, max_t)
        rx, ry, rw, rh = self._rect(obj)
        cx = rx + rw / 2
        cy = ry + rh / 2
        rad = math.radians(rotation)
        cos_a, sin_a = math.cos(rad), math.sin(rad)
        relx, rely = ox - cx, oy - cy
        lox = relx * cos_a + rely * sin_a
        loy = -relx * sin_a + rely * cos_a
        ldx = dx * cos_a + dy * sin_a
        ldy = -dx * sin_a + dy * cos_a
        hw, hh = rw / 2, rh / 2
        return self._ray_aabb(lox, loy, ldx, ldy, -hw, -hh, rw, rh, max_t)

    def _ray_aabb(self, ox, oy, dx, dy, rx, ry, rw, rh, max_t):
        """Slab method ray/box intersection. Returns nearest t (>=0) or None."""
        tmin, tmax = 0.0, max_t
        for axis_o, axis_d, box_min, box_size in (
            (ox, dx, rx, rw), (oy, dy, ry, rh)
        ):
            if abs(axis_d) < 1e-9:
                if axis_o < box_min or axis_o > box_min + box_size:
                    return None
                continue
            inv = 1.0 / axis_d
            t1 = (box_min - axis_o) * inv
            t2 = (box_min + box_size - axis_o) * inv
            if t1 > t2:
                t1, t2 = t2, t1
            tmin = max(tmin, t1)
            tmax = min(tmax, t2)
            if tmin > tmax:
                return None
        return tmin if tmin >= 0 else None

    def get_touching(self, obj):
        """Return list of all object names currently overlapping obj.
        Only considers collidable objects, matching on_collision_* behavior."""
        if not self._world_ref:
            return []
        from ui_objects import is_ui_type
        return [o.name for o in self._world_ref.objects
                if o is not obj
                and o.object_type != "Camera"
                and not is_ui_type(o.object_type)
                and getattr(o, "collidable", True)
                and self._overlaps(obj, o)]


def tiles_block_rect(world, x, y, w, h):
    """True if the world-space rect overlaps any solid cell of any
    tile_collision tilemap. Shared by move_actor() and world.blocked()."""
    if world is None:
        return False
    for o in world.objects:
        if o.object_type != "Tilemap" or not getattr(o, "tile_collision", False):
            continue
        if not o.visible:
            continue
        ts = o.tile_size
        c0 = int((x - o.x) // ts)
        r0 = int((y - o.y) // ts)
        c1 = int((x + w - 1e-9 - o.x) // ts)
        r1 = int((y + h - 1e-9 - o.y) // ts)
        for rr in range(r0, r1 + 1):
            for cc in range(c0, c1 + 1):
                if o.is_solid(o.origin_col + cc, o.origin_row + rr):
                    return True
    return False


def move_actor(world, obj, dx, dy):
    """Move `obj` by (dx, dy) with slide against solid tiles — the one
    helper every top-down actor (player, enemy, NPC) needs. Axes are
    tried separately: if the X move lands in a solid cell it's rejected,
    then Y is tried from wherever X ended up, so walking diagonally into
    a wall slides along it instead of sticking.

    Only tile_collision tilemaps block; actor-vs-actor collision stays
    with the regular physics engine (these actors typically run with
    physics_enabled=False and are script-driven). Returns the final
    (x, y)."""
    if dx:
        nx = obj.x + dx
        if not tiles_block_rect(world, nx, obj.y, obj.width, obj.height):
            obj.x = nx
    if dy:
        ny = obj.y + dy
        if not tiles_block_rect(world, obj.x, ny, obj.width, obj.height):
            obj.y = ny
    return obj.x, obj.y
