"""
screen_fx.py — full-screen visual effects for Play mode.

The engine previously only had per-object feedback (camera shake, particles).
Games had no way to flash the screen white on a hit, fade to black between
scenes, or darken the edges when the player is hurt. This module provides a
tiny overlay stack the scripts drive through ``world.flash(...)``,
``world.fade(...)``, ``world.tint(...)`` and ``world.vignette(...)``.

It is deliberately self-contained: an FxStack holds a handful of animated
overlays, ``update(dt)`` ages them, and ``draw(surface, rect)`` blits them on
top of the finished frame. The launcher/Studio call update+draw each frame;
scripts only ever queue effects.
"""

import pygame


class _Flash:
    """A one-shot colour wash that fades out over its duration."""

    __slots__ = ("color", "duration", "peak", "t", "on_done")

    def __init__(self, color, duration, peak, on_done):
        self.color = color
        self.duration = max(0.001, float(duration))
        self.peak = peak
        self.t = 0.0
        self.on_done = on_done

    @property
    def done(self):
        return self.t >= self.duration

    def alpha(self):
        k = 1.0 - (self.t / self.duration)
        return max(0, min(255, int(self.peak * k)))

    def update(self, dt):
        self.t += dt


class _Fade:
    """Ramps a full-screen colour in (to) or out (from); can hold, then call
    on_done. Used for scene transitions and death curtains."""

    __slots__ = ("color", "duration", "target", "hold", "t", "on_done",
                 "called", "start", "current")

    def __init__(self, color, duration, target, hold, on_done, start):
        self.color = color
        self.duration = max(0.0, float(duration))
        self.target = target          # 0 (transparent) .. 255 (opaque)
        self.hold = max(0.0, float(hold))
        self.t = 0.0
        self.on_done = on_done
        self.called = False
        self.start = float(start)
        self.current = float(start)

    def update(self, dt):
        self.t += dt
        if self.duration <= 0:
            k = 1.0
        else:
            k = min(1.0, self.t / self.duration)
        self.current = self.start + (self.target - self.start) * k
        if self.t >= self.duration + self.hold and not self.called:
            self.called = True
            if self.on_done is not None:
                try:
                    self.on_done()
                except Exception:
                    pass

    @property
    def finished(self):
        return self.t >= self.duration + self.hold and self.called


class FxStack:
    """Ordered list of active screen effects, drawn over the finished frame."""

    def __init__(self):
        self.flashes = []
        self.fades = []
        self.tint = None            # (color, alpha) or None
        self.vignette = None        # (color, strength) or None
        self._vignette_cache = None
        self._vignette_key = None

    # ── Queueing (called from scripts via WorldProxy) ─────────────────────────

    def flash(self, color=(255, 255, 255), duration=0.18, alpha=200, on_done=None):
        self.flashes.append(_Flash(tuple(color), duration, int(alpha), on_done))

    def fade(self, color=(0, 0, 0), duration=0.5, hold=0.0, on_done=None):
        start = self._current_fade_alpha()
        self.fades = []                     # supersede any earlier curtain
        self.fades.append(_Fade(tuple(color), duration, 255, hold, on_done, start))

    def fade_in(self, duration=0.5, color=(0, 0, 0), on_done=None):
        start = self._current_fade_alpha()
        self.fades = []
        self.fades.append(_Fade(tuple(color), duration, 0, 0.0, on_done, start))

    def set_tint(self, color=(255, 0, 0), alpha=40):
        if alpha <= 0:
            self.tint = None
        else:
            self.tint = (tuple(color), int(alpha))

    def set_vignette(self, strength=0.0, color=(0, 0, 0)):
        if strength <= 0:
            self.vignette = None
        else:
            self.vignette = (tuple(color), float(min(1.0, strength)))

    def clear(self):
        self.flashes.clear()
        self.fades.clear()
        self.tint = None
        self.vignette = None

    # ── Per-frame ─────────────────────────────────────────────────────────────

    def _current_fade_alpha(self):
        return self.fades[-1].current if self.fades else 0.0

    def update(self, dt):
        for f in self.flashes:
            f.update(dt)
        self.flashes = [f for f in self.flashes if not f.done]
        for f in self.fades:
            f.update(dt)
        # A fade TO a colour is a persistent curtain (stays opaque until
        # cleared or faded back in). A fade BACK to transparent is spent once
        # it finishes, so drop it to keep the list clean.
        self.fades = [f for f in self.fades
                      if not (f.target == 0 and f.finished)]

    def draw(self, surface, rect):
        # Persistent tint first (behind the one-shots).
        if self.tint is not None:
            color, alpha = self.tint
            self._blit_wash(surface, rect, color, alpha)

        if self.vignette is not None:
            color, strength = self.vignette
            self._blit_vignette(surface, rect, color, strength)

        for f in self.flashes:
            self._blit_wash(surface, rect, f.color, f.alpha())

        if self.fades:
            f = self.fades[-1]
            if f.current > 0.5:
                self._blit_wash(surface, rect, f.color, int(f.current))

    # ── Helpers ───────────────────────────────────────────────────────────────

    @staticmethod
    def _blit_wash(surface, rect, color, alpha):
        alpha = max(0, min(255, int(alpha)))
        if alpha <= 0:
            return
        wash = pygame.Surface((rect.width, rect.height), pygame.SRCALPHA)
        wash.fill((color[0], color[1], color[2], alpha))
        surface.blit(wash, (rect.x, rect.y))

    def _blit_vignette(self, surface, rect, color, strength):
        key = (rect.width, rect.height, color)
        if self._vignette_cache is None or self._vignette_key != key:
            self._vignette_cache = self._build_vignette(rect.width, rect.height, color)
            self._vignette_key = key
        if self._vignette_cache is None:
            return
        vig = self._vignette_cache.copy()
        vig.set_alpha(int(255 * strength))
        surface.blit(vig, (rect.x, rect.y))

    @staticmethod
    def _build_vignette(w, h, color):
        """A radial darkening mask (opaque at the edges, clear in the middle).
        Built at low resolution and smoothly scaled — cheap and good enough."""
        w = max(2, int(w)); h = max(2, int(h))
        sw = max(2, w // 8); sh = max(2, h // 8)
        small = pygame.Surface((sw, sh), pygame.SRCALPHA)
        cx, cy = (sw - 1) / 2.0, (sh - 1) / 2.0
        max_d = (cx * cx + cy * cy) ** 0.5
        for y in range(sh):
            for x in range(sw):
                d = ((x - cx) ** 2 + (y - cy) ** 2) ** 0.5
                k = (d / max_d) ** 2 if max_d > 0 else 0.0
                a = int(max(0.0, min(1.0, k)) * 255)
                small.set_at((x, y), (color[0], color[1], color[2], a))
        return pygame.transform.smoothscale(small, (w, h))
