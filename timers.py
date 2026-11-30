"""
timers.py — Delayed / repeating callbacks for scripts (Defold/Roblox style).

Usage from scripts:
    after(1.5, lambda: print("1.5 seconds later"))

    def spawn_wave():
        world.find("Spawner").props["active"] = True

    after(3.0, spawn_wave)

    # Repeat every 2 seconds forever
    every(2.0, lambda: print("tick"))

    # Repeat 5 times only
    every(1.0, lambda: print("hit"), times=5)

    # Cancel a timer
    h = after(5.0, do_thing)
    cancel_timer(h)

    # Getting a value OUT of a timer callback
    # after()/every() are fire-and-forget — there's no caller waiting
    # around for a return value the instant the callback runs. The
    # simplest fix is to have the callback store its result somewhere
    # you read separately, e.g. the shared `game` global:
    #
    #     def check_status():
    #         game.set("last_status", compute_something())
    #     every(1.0, check_status)
    #     ... later ...
    #     status = game.get("last_status")
    #
    # For quick one-off cases, timer_result(handle) also works: it holds
    # onto whatever the callback most recently returned.
    #
    #     h = after(1.0, lambda: 42)
    #     ...
    #     value = timer_result(h)   # None until the timer has actually fired

Timers are per-play-session: they're all cleared automatically when Play
is stopped, so scripts never need to clean them up manually.
"""


class _Timer:
    __slots__ = ("delay", "fn", "repeat", "times_left", "elapsed", "dead", "handle")

    def __init__(self, delay, fn, repeat, times_left, handle):
        self.delay      = max(0.0, delay)
        self.fn         = fn
        self.repeat     = repeat
        self.times_left = times_left   # None = infinite
        self.elapsed    = 0.0
        self.dead       = False
        self.handle     = handle


class TimerManager:
    """Runs all active timers. One instance per play session."""

    def __init__(self):
        self._timers = []
        self._next_handle = 1
        self._log = None   # optional console log fn, set by engine
        self._results = {}  # handle -> most recent return value

    def start(self):
        self._timers = []
        self._next_handle = 1
        self._results = {}

    def stop(self):
        self._timers = []
        self._results = {}

    def update(self, dt):
        if not self._timers:
            return
        for t in self._timers:
            if t.dead:
                continue
            t.elapsed += dt
            if t.elapsed < t.delay:
                continue
            t.elapsed = 0.0
            try:
                result = t.fn()
                self._results[t.handle] = result
            except Exception as e:
                if self._log:
                    self._log(f"[timer] error: {e}", "error")
                t.dead = True
                continue
            if t.repeat:
                if t.times_left is not None:
                    t.times_left -= 1
                    if t.times_left <= 0:
                        t.dead = True
            else:
                t.dead = True
        self._timers = [t for t in self._timers if not t.dead]

    def after(self, delay, fn):
        h = self._next_handle
        self._next_handle += 1
        self._timers.append(_Timer(delay, fn, repeat=False, times_left=1, handle=h))
        return h

    def every(self, delay, fn, times=0):
        """times=0 means repeat forever."""
        h = self._next_handle
        self._next_handle += 1
        times_left = None if times <= 0 else times
        self._timers.append(_Timer(delay, fn, repeat=True, times_left=times_left, handle=h))
        return h

    def cancel(self, handle):
        for t in self._timers:
            if t.handle == handle:
                t.dead = True
                return True
        return False

    def result(self, handle):
        """Whatever the timer's callback most recently returned, or None
        if it hasn't fired yet (or didn't return anything)."""
        return self._results.get(handle)

    def make_script_fns(self):
        """Return (after, every, cancel_timer, timer_result) callables for
        script globals."""
        mgr = self

        def _after(delay, fn):
            return mgr.after(float(delay), fn)

        def _every(delay, fn, times=0):
            return mgr.every(float(delay), fn, int(times))

        def _cancel(handle):
            return mgr.cancel(handle)

        def _result(handle):
            return mgr.result(handle)

        return _after, _every, _cancel, _result
