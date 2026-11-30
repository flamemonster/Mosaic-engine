"""
statemachine.py — Tiny state machine helper.

Injected as the global `StateMachine` class into every script — no import
needed, just use it directly.

Usage:
    sm = StateMachine("idle")
    sm.add("idle",   on_enter=enter_idle,   on_update=update_idle)
    sm.add("attack", on_enter=enter_attack, on_update=update_attack, on_exit=exit_attack)

    def on_update(dt):
        sm.update(dt)
        if input.key("space"):
            sm.transition("attack")

    def enter_idle():
        self.animator.play("idle")

    def update_idle(dt):
        if self.velocity_x != 0:
            sm.transition("run")
"""


class StateMachine:
    def __init__(self, initial=None):
        self._states = {}          # name -> {"on_enter","on_update","on_exit"}
        self.current = initial
        self._entered_initial = False

    def add(self, name, on_enter=None, on_update=None, on_exit=None):
        """Register a state and its callbacks (all optional)."""
        self._states[name] = {
            "on_enter": on_enter,
            "on_update": on_update,
            "on_exit": on_exit,
        }

    def transition(self, name):
        """Switch to a different state, firing on_exit of the old state and
        on_enter of the new one. No-op if already in that state or the
        state hasn't been add()-ed."""
        if name not in self._states or name == self.current:
            return
        old = self._states.get(self.current)
        if old and old.get("on_exit"):
            try:
                old["on_exit"]()
            except Exception as e:
                print(f"[StateMachine] on_exit error: {e}")
        self.current = name
        self._entered_initial = True
        new = self._states.get(name)
        if new and new.get("on_enter"):
            try:
                new["on_enter"]()
            except Exception as e:
                print(f"[StateMachine] on_enter error: {e}")

    def update(self, dt):
        """Call once per frame (e.g. from on_update). Fires the initial
        state's on_enter the first time this runs, then the current
        state's on_update every frame."""
        if not self._entered_initial and self.current in self._states:
            enter = self._states[self.current].get("on_enter")
            if enter:
                try:
                    enter()
                except Exception as e:
                    print(f"[StateMachine] on_enter error: {e}")
            self._entered_initial = True
        st = self._states.get(self.current)
        if st and st.get("on_update"):
            try:
                st["on_update"](dt)
            except Exception as e:
                print(f"[StateMachine] on_update error: {e}")

    def is_state(self, name):
        return self.current == name

    def __repr__(self):
        return f"<StateMachine current={self.current!r}>"
