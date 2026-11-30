"""
tween.py — Animate any numeric property over time (Defold/Roblox style)

Usage from scripts:
    tween(self, "x", 400, 0.5)                      # move x to 400 in 0.5s
    tween(self, "x", 400, 0.5, "ease_out")          # with easing
    tween(self, "alpha", 0, 1.0, "linear", on_done) # fade out, callback when done

    # Chain tweens
    def on_done():
        tween(self, "y", 300, 0.3, "ease_in")

    # Cancel
    tween_cancel(self, "x")   # cancel any tween on self.x
    tween_cancel_all(self)    # cancel all tweens on self

Easing functions:
    "linear"     — constant speed
    "ease_in"    — starts slow, ends fast
    "ease_out"   — starts fast, ends slow  (default)
    "ease_inout" — slow at both ends
    "bounce"     — bounces at the end
    "elastic"    — overshoots and springs back
    "back"       — slight backwards wind-up then forward
"""

import math


# ─── Easing functions ─────────────────────────────────────────────────────────

def _linear(t):    return t
def _ease_in(t):   return t * t
def _ease_out(t):  return t * (2 - t)
def _ease_inout(t):return 2*t*t if t < 0.5 else -1+(4-2*t)*t
def _bounce(t):
    if t < 1/2.75:   return 7.5625*t*t
    elif t < 2/2.75: t -= 1.5/2.75;   return 7.5625*t*t + 0.75
    elif t < 2.5/2.75: t -= 2.25/2.75; return 7.5625*t*t + 0.9375
    else:            t -= 2.625/2.75;  return 7.5625*t*t + 0.984375
def _elastic(t):
    if t == 0 or t == 1: return t
    return -(2**(10*(t-1))) * math.sin((t-1.1)*5*math.pi)
def _back(t):
    c = 1.70158
    return t*t*((c+1)*t - c)

EASINGS = {
    "linear":     _linear,
    "ease_in":    _ease_in,
    "ease_out":   _ease_out,
    "ease_inout": _ease_inout,
    "bounce":     _bounce,
    "elastic":    _elastic,
    "back":       _back,
}


# ─── Tween ────────────────────────────────────────────────────────────────────

class Tween:
    def __init__(self, target, prop, end_val, duration, easing, on_done):
        self.target   = target     # raw object (not proxy)
        self.prop     = prop
        self.end_val  = end_val
        self.duration = max(0.001, duration)
        self.easing   = EASINGS.get(easing, _ease_out)
        self.on_done  = on_done
        self.elapsed  = 0.0
        self.done     = False
        # Capture start value at creation time
        try:
            self.start_val = float(getattr(target, prop))
        except (AttributeError, TypeError, ValueError):
            self.start_val = 0.0

    def update(self, dt):
        if self.done:
            return
        self.elapsed += dt
        t = min(1.0, self.elapsed / self.duration)
        eased = self.easing(t)
        val = self.start_val + (self.end_val - self.start_val) * eased
        try:
            setattr(self.target, self.prop, val)
        except (AttributeError, TypeError):
            pass
        if t >= 1.0:
            self.done = True
            if callable(self.on_done):
                try:
                    self.on_done()
                except Exception as e:
                    print(f"[tween] on_done error: {e}")


# ─── Tween Manager ────────────────────────────────────────────────────────────

class TweenManager:
    """
    Runs all active tweens. One instance per play session.
    Exposed to scripts via the global tween() and tween_cancel() functions.
    """

    def __init__(self):
        self._tweens = []   # list of Tween

    def start(self):
        self._tweens = []

    def stop(self):
        self._tweens = []

    def add(self, target, prop, end_val, duration, easing="ease_out", on_done=None):
        # Cancel existing tween on same target+prop
        self._tweens = [t for t in self._tweens
                        if not (t.target is target and t.prop == prop)]
        tw = Tween(target, prop, end_val, duration, easing, on_done)
        self._tweens.append(tw)
        return tw

    def cancel(self, target, prop):
        self._tweens = [t for t in self._tweens
                        if not (t.target is target and t.prop == prop)]

    def cancel_all(self, target):
        self._tweens = [t for t in self._tweens if t.target is not target]

    def update(self, dt):
        for tw in self._tweens:
            tw.update(dt)
        self._tweens = [t for t in self._tweens if not t.done]

    def make_script_fns(self, raw_obj):
        """
        Return tween() and tween_cancel() callables bound to raw_obj.
        Injected into every script's globals.
        """
        mgr = self

        def _tween(obj_proxy_or_name, prop, end_val, duration,
                   easing="ease_out", on_done=None):
            # Resolve target: accept "self" proxy, name string, or raw object
            from scripting import ObjectProxy
            if isinstance(obj_proxy_or_name, str):
                # find by name — need world ref
                import builtins
                world = getattr(builtins, "_engine_world", None)
                if world:
                    target = next((o for o in world.objects
                                   if o.name == obj_proxy_or_name), None)
                else:
                    target = None
            elif isinstance(obj_proxy_or_name, ObjectProxy):
                target = object.__getattribute__(obj_proxy_or_name, "_obj")
            else:
                target = obj_proxy_or_name
            if target is None:
                return
            mgr.add(target, prop, float(end_val), float(duration), easing, on_done)

        def _tween_cancel(obj_proxy_or_name, prop=None):
            from scripting import ObjectProxy
            if isinstance(obj_proxy_or_name, ObjectProxy):
                target = object.__getattribute__(obj_proxy_or_name, "_obj")
            else:
                target = raw_obj
            if prop:
                mgr.cancel(target, prop)
            else:
                mgr.cancel_all(target)

        return _tween, _tween_cancel
