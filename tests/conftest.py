"""Shared test setup.

The engine is a Pygame app, but the core systems (world, physics,
scripting, serialization) are pure Python given a display. This module
makes Pygame run in headless "dummy video" mode so tests never open a
real window, and puts the project root on sys.path so tests can import
engine modules directly.

Run the suite with:  python -m pytest  (from the project root)
"""

import os
import sys

# Must be set before pygame is imported (it is, immediately below).
os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import pygame
import pytest


@pytest.fixture(scope="session", autouse=True)
def _pygame_headless():
    """Initialise Pygame once per session with a dummy video driver so
    display/font/key state calls work everywhere without a real window."""
    pygame.init()
    pygame.display.set_mode((64, 64))
    yield
    pygame.quit()


@pytest.fixture(autouse=True)
def _pin_ai_provider(monkeypatch):
    """Pin the AI backend to Gemini so tests don't depend on the ambient
    ai_config choice (the app itself may be configured for Mistral/Groq/...).
    Provider-specific tests override this inside their own body."""
    try:
        import gemini_ai
    except Exception:
        return
    monkeypatch.setattr(gemini_ai, "AI_PROVIDER", "gemini")


@pytest.fixture
def world():
    """A fresh World with its default Camera, ready for tests."""
    from world import World
    return World()


@pytest.fixture
def physics():
    """A started (enabled) PhysicsEngine, not yet attached to a world."""
    from physics import PhysicsEngine
    eng = PhysicsEngine()
    eng.start()
    return eng


def _part(world, x, y, w=50, h=50, name=None, physics_enabled=False):
    """Add a Part to `world` and return it. Skips the default Camera so
    naming stays predictable."""
    from objects import Part
    obj = Part(x=x, y=y, width=w, height=h)
    if name:
        obj.name = name
    obj.physics_enabled = physics_enabled
    world.objects.append(obj)
    world.select(obj)
    return obj


@pytest.fixture
def part_in(world):
    """Factory-bound helper to add Parts to a world."""
    return lambda x=0, y=0, w=50, h=50, name=None, physics_enabled=False: (
        _part(world, x, y, w, h, name, physics_enabled))