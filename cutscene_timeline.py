"""A small event timeline for scripted cutscenes.

Add callbacks at times in seconds, call start(), then update(dt) once per
frame. skip() runs every remaining cue in order, which is useful for skipping
to a scene transition or the end of a dialogue sequence.
"""


class CutsceneTimeline:
    def __init__(self):
        self._events = []
        self._next_order = 0
        self._cursor = 0
        self.elapsed = 0.0
        self.duration = 0.0
        self.is_playing = False
        self.finished = False

    def at(self, seconds, callback):
        """Schedule a no-argument callback at a time in the cutscene."""
        if self.is_playing:
            raise RuntimeError("stop the cutscene before editing its timeline")
        if not callable(callback):
            raise TypeError("cutscene cue must be a function")
        time = max(0.0, float(seconds))
        self._events.append((time, self._next_order, callback))
        self._next_order += 1
        self.duration = max(self.duration, time)
        return self

    def start(self):
        """Start from the beginning and immediately fire time-zero cues."""
        self._events.sort(key=lambda event: (event[0], event[1]))
        self.elapsed = 0.0
        self._cursor = 0
        self.finished = False
        self.is_playing = True
        self._fire_due()
        self._finish_if_done()
        return self

    def update(self, dt):
        """Advance the timeline. Call once per frame from on_update(dt)."""
        if not self.is_playing:
            return self.finished
        self.elapsed += max(0.0, float(dt))
        self._fire_due()
        self._finish_if_done()
        return self.finished

    def skip(self):
        """Fire all remaining cues immediately and finish the timeline."""
        if not self.is_playing:
            return False
        while self._cursor < len(self._events):
            _, _, callback = self._events[self._cursor]
            self._cursor += 1
            callback()
        self.elapsed = self.duration
        self._finish_if_done()
        return True

    def stop(self):
        """Stop without firing the remaining cues."""
        self.is_playing = False
        self.finished = False
        self._cursor = len(self._events)

    def reset(self):
        """Prepare the same timeline to play again from the beginning."""
        self.elapsed = 0.0
        self._cursor = 0
        self.is_playing = False
        self.finished = False

    def _fire_due(self):
        while (self._cursor < len(self._events)
               and self._events[self._cursor][0] <= self.elapsed):
            _, _, callback = self._events[self._cursor]
            self._cursor += 1
            callback()

    def _finish_if_done(self):
        if self._cursor >= len(self._events):
            self.is_playing = False
            self.finished = True
