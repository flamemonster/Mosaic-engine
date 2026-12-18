"""
game_config.py — Shared fixed game canvas resolution.

THE PROBLEM THIS SOLVES:
  The Studio (engine.py) has side/bottom panels (Explorer, Properties,
  Console) that eat into the available editing space, so the "viewport"
  you place objects in is smaller than the full window. The Launcher
  (launcher.py) has NO panels — it uses the entire window as the game
  view. If UI/world positions were placed relative to "whatever space is
  left over", they'd land in completely different places depending on
  which app is showing them, and even depending on how big the Studio
  window happens to be at the time (since panels eat a FIXED number of
  pixels, not a percentage).

THE FIX:
  Both apps render the actual game (world + UI) into an offscreen
  surface of this FIXED size — GAME_WIDTH x GAME_HEIGHT — every frame.
  That offscreen surface is then smoothly scaled (preserving aspect ratio,
  with letterbox bars if needed) to fit whatever space is actually available.
  Smooth scaling reduces the harsh nearest-neighbour/pixelated appearance
  when the fixed canvas is enlarged, although it cannot create detail that
  was never rendered at the source resolution.
  — the Studio's panel-constrained viewport, or the Launcher's full
  window. Mouse coordinates get translated back through the same scale
  factor before any hit-testing happens.

  Net effect: an object placed at canvas position (100, 50) in the
  Studio will be at EXACTLY that same canvas position when played in
  the Launcher — it just might appear bigger/smaller on screen depending
  on the actual window size, the same way a video keeps its composition
  whether you watch it on a phone or a TV.

These numbers match the Studio's default viewport size at the default
1280x800 window size, so existing projects don't need any repositioning.
"""

GAME_WIDTH: int = 1020
GAME_HEIGHT: int = 628

# Supersampling factor for the game viewport. World coordinates and project
# data remain at GAME_WIDTH x GAME_HEIGHT; only the render target is larger.
# 2x gives noticeably cleaner text, curves, borders and sprites without the
# memory/performance cost of a full 4x render.
GAME_RENDER_SCALE: int = 2