"""Tests for the TurboRoad top-down arcade car game (build_car.py)."""

import os

import build_car
from objects import Part
from world import World


PROJECT_NAME = "TurboRoad"


def test_car_project_file_exists():
    path = os.path.join("projects", PROJECT_NAME + ".json")
    assert os.path.exists(path)


def test_car_world_has_car_ground_and_no_avatar_player():
    world = build_car.build_world()
    assert world.gravity == 0.0

    car = next((o for o in world.objects if o.name == "Car"), None)
    assert car is not None
    assert car.object_type == "Part"
    assert car.physics_enabled
    assert car.collidable
    assert car.script  # the driving script

    ground = next((o for o in world.objects if o.name == "Ground"), None)
    assert ground is not None
    assert ground.collidable

    # The car is a vehicle, not the avatar player — no player object here.
    from avatar import find_player_object
    assert find_player_object(world) is None


def test_car_script_has_steering_and_speed_logic():
    script = build_car.CAR_SCRIPT
    for token in ("steer", "CAR_TURN_RATE", "CAR_MAX_SPEED", "throttle",
                  "speed", "velocity_x", "velocity_y"):
        assert token in script, token
