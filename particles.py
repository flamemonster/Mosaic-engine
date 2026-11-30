"""
particles.py — Particle emitter component (fire, smoke, sparkles, explosions,
rain, dust trails — anything made of lots of small fading dots/squares).

Attach a "Particles" component to any object in the Properties panel and it
becomes an emitter positioned at that object.

Fields:
  auto_play       — start emitting immediately on Play
  emit_rate       — particles spawned per second while playing (0 = off,
                    use burst() instead for one-shot effects)
  max_particles   — pool cap, oldest are recycled past this
  lifetime         — seconds each particle lives
  lifetime_var    — +/- random variance on lifetime (0-1, fraction)
  start_size      — particle size in px at birth
  end_size        — particle size in px at death (0 = shrinks to nothing)
  start_color     — RGB at birth
  end_color       — RGB at death (particle fades/crossfades toward this)
  speed           — initial particle speed (px/sec)
  speed_var       — +/- random variance on speed (0-1, fraction)
  spread_deg      — cone angle in degrees around `direction_deg` particles
                    fire in (360 = emit in all directions)
  direction_deg   — center direction, 0 = right, 90 = down (screen space)
  gravity_scale   — how much world gravity affects particles (0 = none)
  fade_out        — alpha fades to 0 over lifetime

Script usage:
    fx = self.get_component("Particles")
    fx.play()                 # resume continuous emission (emit_rate)
    fx.stop()                 # pause continuous emission
    fx.burst(30)              # instantly spawn 30 particles right now
    fx.clear()                # remove all live particles instantly

Example — explosion on death:
    def on_collision_enter(other, side):
        if other.name == "Player":
            fx = self.get_component("Particles")
            fx.burst(40)
            self.visible = False
"""

import random
import math


class Particle:
    __slots__ = ("x", "y", "vx", "vy", "age", "lifetime",
                 "start_size", "end_size", "start_color", "end_color")

    def __init__(self, x, y, vx, vy, lifetime, start_size, end_size,
                 start_color, end_color):
        self.x = x; self.y = y
        self.vx = vx; self.vy = vy
        self.age = 0.0
        self.lifetime = lifetime
        self.start_size = start_size
        self.end_size = end_size
        self.start_color = start_color
        self.end_color = end_color

    @property
    def t(self):
        """Normalized life progress 0 (birth) → 1 (death)."""
        return min(1.0, self.age / self.lifetime) if self.lifetime > 0 else 1.0

    @property
    def dead(self):
        return self.age >= self.lifetime


class ParticleComponent:
    """Not a BaseComponent subclass here to avoid a circular import at module
    load time — components.py imports THIS class instead."""

    FIELDS = [
        ("auto_play",     "bool",  True,             "Auto Play"),
        ("emit_rate",     "float", 20.0,              "Emit Rate (per sec)"),
        ("max_particles", "int",   200,               "Max Particles"),
        ("lifetime",      "float", 1.0,               "Lifetime (s)"),
        ("lifetime_var",  "float", 0.2,               "Lifetime Variance"),
        ("start_size",    "float", 8.0,               "Start Size"),
        ("end_size",      "float", 0.0,               "End Size"),
        ("start_color",   "color", (255, 200, 80),    "Start Color"),
        ("end_color",     "color", (255, 60, 20),     "End Color"),
        ("speed",         "float", 60.0,              "Speed"),
        ("speed_var",     "float", 0.4,               "Speed Variance"),
        ("spread_deg",    "float", 360.0,             "Spread (deg)"),
        ("direction_deg", "float", 0.0,                "Direction (deg)"),
        ("gravity_scale", "float", 0.0,                "Gravity Scale"),
        ("fade_out",      "bool",  True,               "Fade Out"),
    ]

    def __init__(self, name="Particles"):
        self.comp_type = "Particles"
        self.name = name
        self.enabled = True
        self.auto_play = True
        self.emit_rate = 20.0
        self.max_particles = 200
        self.lifetime = 1.0
        self.lifetime_var = 0.2
        self.start_size = 8.0
        self.end_size = 0.0
        self.start_color = (255, 200, 80)
        self.end_color = (255, 60, 20)
        self.speed = 60.0
        self.speed_var = 0.4
        self.spread_deg = 360.0
        self.direction_deg = 0.0
        self.gravity_scale = 0.0
        self.fade_out = True

        # Runtime state
        self._particles = []
        self._playing = True
        self._emit_accum = 0.0

    # ─── Script-facing controls ─────────────────────────────────────────────

    def play(self):
        self._playing = True

    def stop(self):
        self._playing = False

    def clear(self):
        self._particles = []

    def burst(self, count, obj=None):
        """Spawn `count` particles right now, ignoring emit_rate."""
        x, y = self._origin(obj)
        for _ in range(int(count)):
            self._spawn_one(x, y)

    # ─── Lifecycle ───────────────────────────────────────────────────────────

    def reset(self):
        self._particles = []
        self._emit_accum = 0.0
        self._playing = self.auto_play

    def _origin(self, obj):
        if obj is None:
            return 0.0, 0.0
        return obj.x + obj.width / 2, obj.y + obj.height / 2

    def _spawn_one(self, x, y):
        if len(self._particles) >= self.max_particles:
            self._particles.pop(0)   # recycle oldest
        ang = math.radians(
            self.direction_deg + (random.random() - 0.5) * self.spread_deg)
        spd = self.speed * (1.0 + (random.random() - 0.5) * 2 * self.speed_var)
        life = max(0.05, self.lifetime * (1.0 + (random.random() - 0.5) * 2 * self.lifetime_var))
        p = Particle(
            x, y,
            math.cos(ang) * spd, math.sin(ang) * spd,
            life, self.start_size, self.end_size,
            tuple(self.start_color), tuple(self.end_color),
        )
        self._particles.append(p)

    def update(self, dt, obj, world=None):
        """Call every frame during play."""
        if not self.enabled:
            return
        if self._playing and self.emit_rate > 0:
            self._emit_accum += self.emit_rate * dt
            x, y = self._origin(obj)
            while self._emit_accum >= 1.0:
                self._spawn_one(x, y)
                self._emit_accum -= 1.0

        gravity = 800.0 * self.gravity_scale
        for p in self._particles:
            p.age += dt
            p.vy += gravity * dt
            p.x += p.vx * dt
            p.y += p.vy * dt

        if self._particles:
            self._particles = [p for p in self._particles if not p.dead]

    # ─── Drawing ─────────────────────────────────────────────────────────────

    def draw(self, surface, world_to_screen, zoom):
        """world_to_screen(wx, wy) -> (sx, sy). Called from the renderer."""
        if not self.enabled or not self._particles:
            return
        import pygame
        for p in self._particles:
            t = p.t
            size = p.start_size + (p.end_size - p.start_size) * t
            size = max(0.5, size) * zoom
            color = tuple(
                int(p.start_color[i] + (p.end_color[i] - p.start_color[i]) * t)
                for i in range(3)
            )
            alpha = int(255 * (1.0 - t)) if self.fade_out else 255
            sx, sy = world_to_screen(p.x, p.y)
            r = max(1, int(size / 2))
            surf = pygame.Surface((r * 2, r * 2), pygame.SRCALPHA)
            pygame.draw.circle(surf, (*color, max(0, min(255, alpha))), (r, r), r)
            surface.blit(surf, (int(sx) - r, int(sy) - r))

    # ─── Serialization ───────────────────────────────────────────────────────

    def to_dict(self):
        d = {"comp_type": self.comp_type, "name": self.name, "enabled": self.enabled}
        for f, t, default, _ in self.FIELDS:
            val = getattr(self, f)
            d[f] = list(val) if isinstance(val, tuple) else val
        return d

    @classmethod
    def from_dict(cls, d):
        c = cls(name=d.get("name", "Particles"))
        c.enabled = d.get("enabled", True)
        for f, t, default, _ in cls.FIELDS:
            val = d.get(f, default)
            if t == "color" and isinstance(val, list):
                val = tuple(val)
            setattr(c, f, val)
        return c

    def copy(self):
        import copy as _copy
        return _copy.deepcopy(self)


class ParticlesProxy:
    """Safe script-facing wrapper returned by self.get_component('Particles')."""

    def __init__(self, comp, obj):
        object.__setattr__(self, "_comp", comp)
        object.__setattr__(self, "_obj", obj)

    def play(self):
        object.__getattribute__(self, "_comp").play()

    def stop(self):
        object.__getattribute__(self, "_comp").stop()

    def clear(self):
        object.__getattribute__(self, "_comp").clear()

    def burst(self, count):
        comp = object.__getattribute__(self, "_comp")
        obj  = object.__getattribute__(self, "_obj")
        comp.burst(count, obj)

    def __getattr__(self, name):
        comp = object.__getattribute__(self, "_comp")
        readable = {"emit_rate", "max_particles", "lifetime", "start_size",
                    "end_size", "speed", "spread_deg", "direction_deg",
                    "gravity_scale", "enabled"}
        if name in readable:
            return getattr(comp, name)
        raise AttributeError(f"Script cannot read Particles attribute '{name}'")

    def __setattr__(self, name, value):
        comp = object.__getattribute__(self, "_comp")
        writable = {"emit_rate", "max_particles", "lifetime", "start_size",
                    "end_size", "speed", "spread_deg", "direction_deg",
                    "gravity_scale", "enabled"}
        if name in writable:
            setattr(comp, name, value)
        else:
            raise AttributeError(f"Script cannot write Particles attribute '{name}'")
