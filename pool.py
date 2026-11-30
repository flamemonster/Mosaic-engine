"""
pool.py — Reuse objects instead of spawning/destroying every time.

Injected as the global `ObjectPool` class into every script. Essential for
bullet-hell shooters, particle-heavy effects, or anything spawning a lot
of short-lived copies — creating/destroying real objects every frame is
wasteful; a pool pre-creates them once (hidden) and just shows/hides +
repositions them.

Usage:
    pool = ObjectPool("BulletTemplate", size=20)

    def on_update(dt):
        if input.key("space"):
            b = pool.get(self.x, self.y)   # returns an ObjectProxy
            if b:
                b.velocity_x = 400

    def on_collision_enter(other, side):
        if other.name.startswith("BulletTemplate"):
            pool.release(other)   # hide it, ready for reuse
"""


class ObjectPool:
    def __init__(self, template_name, size=10):
        self.template_name = template_name
        self.size = size
        self._all = []      # raw objects belonging to this pool
        self._free = []      # raw objects currently available
        self._built = False

    def _ensure_built(self):
        if self._built:
            return
        import builtins as _bt
        world = getattr(_bt, "_engine_world", None)
        scripts = getattr(_bt, "_engine_scripts", None)
        if world is None:
            return
        template = next((o for o in world.objects if o.name == self.template_name), None)
        if template is None:
            print(f"[ObjectPool] No object named '{self.template_name}' to use as a template")
            return

        existing = {o.name for o in world.objects}
        for i in range(self.size):
            copy = template.copy()
            base = f"{template.name}_pool{i + 1}"
            name = base
            n = 0
            while name in existing:
                n += 1
                name = f"{base}_{n}"
            copy.name = name
            copy.visible = False
            existing.add(copy.name)
            world.objects.append(copy)
            if scripts:
                scripts.start_for_object(copy)
            self._all.append(copy)
            self._free.append(copy)
        self._built = True

    def get(self, x=None, y=None):
        """Return a free pooled object (made visible, repositioned), or
        recycle the oldest active one if the pool is exhausted. Returns an
        ObjectProxy, or None if the template couldn't be found."""
        self._ensure_built()
        from scripting import ObjectProxy
        if not self._all:
            return None
        if self._free:
            raw = self._free.pop(0)
        else:
            raw = self._all.pop(0)
            self._all.append(raw)
        raw.visible = True
        if x is not None:
            raw.x = float(x)
        if y is not None:
            raw.y = float(y)
        raw.velocity_x = 0.0
        raw.velocity_y = 0.0
        return ObjectProxy(raw)

    def release(self, obj_proxy):
        """Hide an object and return it to the pool for reuse."""
        from scripting import ObjectProxy
        if isinstance(obj_proxy, ObjectProxy):
            raw = object.__getattribute__(obj_proxy, "_obj")
        else:
            raw = obj_proxy
        raw.visible = False
        if raw in self._all and raw not in self._free:
            self._free.append(raw)

    def release_all(self):
        """Hide every object belonging to this pool."""
        for raw in self._all:
            raw.visible = False
        self._free = list(self._all)

    @property
    def active_count(self):
        return len(self._all) - len(self._free)
