"""
time_tracker.py — Tracks total play-session elapsed time, frame count,
and a global timescale multiplier. Injected as the global `time` object
into every script (NOT the stdlib `time` module — this file is
deliberately not named time.py so it can never shadow that import
anywhere else in the engine).

Usage from scripts:
    time.elapsed   — total seconds since Play was pressed (scaled by time.scale)
    time.frame     — current frame count since Play was pressed
    time.delta     — last frame's dt, AFTER time.scale was applied
                     (same value on_update(dt) received)
    time.scale     — global time multiplier: 0 = paused, 0.5 = slow-mo,
                     2.0 = double speed. Affects on_update dt, physics,
                     tweens, and timers engine-wide.

Example — pause menu:
    def on_pause_pressed():
        time.scale = 0.0

    def on_resume_pressed():
        time.scale = 1.0
"""


class TimeTracker:
    def __init__(self):
        self.elapsed = 0.0
        self.frame = 0
        self.delta = 0.0
        self.scale = 1.0

    def reset(self):
        self.elapsed = 0.0
        self.frame = 0
        self.delta = 0.0
        self.scale = 1.0

    def tick(self, dt):
        """Advance by one real frame of `dt` seconds. Returns the
        scaled dt that every other subsystem (scripts, physics, tweens,
        timers) should use this frame."""
        scaled = dt * max(0.0, self.scale)
        self.delta = scaled
        self.elapsed += scaled
        self.frame += 1
        return scaled

    def __repr__(self):
        return f"<time elapsed={self.elapsed:.2f} frame={self.frame} scale={self.scale}>"
