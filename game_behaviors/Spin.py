"""Reusable behavior: rotate an object using its per-object Spin Speed prop."""

spin_speed = prop("spin_speed", 60.0, "float", "Spin Speed (deg/s)")


def on_update(dt):
    self.rotation = (self.rotation + spin_speed * dt) % 360
