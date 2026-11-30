"""
avatar.py — Persistent user avatar (Roblox-style, blocky character).

The avatar belongs to the *person using the engine*, not to any one
project. It is stored as a small JSON file in the user's home directory
so the same look follows them into every game that opts in.

A project opts in by setting ``world.use_player_avatar = True`` (saved
with the project). When enabled, ``Renderer.draw_objects`` draws this
avatar in place of whichever object is the player — the first object
tagged ``"player"``, else the first Part/Sprite named ``"Player"``.
The object's position, size, physics and collision box are untouched:
only its visuals are replaced.

Rendering supports four directions (front/right/back/left) and an
optional 15-part animation pose driven by the project-level animation editor.
Older six-part animation clips remain supported.
"""

from __future__ import annotations

import json
import math
import os
from typing import Any, Dict, List, Optional, Tuple


Color = Tuple[int, int, int]

# ─── Customization options ────────────────────────────────────────────────────

SKIN_TONES: List[Color] = [
    (255, 224, 196),
    (241, 194, 157),
    (224, 172, 105),
    (198, 134, 66),
    (141, 85, 36),
    (255, 205, 148),
    (180, 120, 80),
    (110, 70, 45),
]

SHIRT_COLORS: List[Color] = [
    (230, 80, 80),
    (80, 160, 230),
    (90, 200, 120),
    (240, 190, 60),
    (170, 100, 220),
    (240, 140, 60),
    (240, 240, 240),
    (60, 70, 90),
]

PANTS_COLORS: List[Color] = [
    (50, 60, 90),
    (40, 40, 48),
    (80, 100, 140),
    (120, 90, 60),
    (60, 120, 90),
    (200, 200, 210),
]

HAIR_COLORS: List[Color] = [
    (40, 30, 25),
    (90, 60, 35),
    (160, 110, 60),
    (225, 200, 120),
    (200, 60, 50),
    (240, 240, 240),
    (120, 70, 180),
]

HAIR_STYLES: Tuple[str, ...] = ("Short", "Spiky", "Bowl", "Long", "None")
FACES: Tuple[str, ...] = ("Smile", "Happy", "Neutral", "Wink", "Cool")
HATS: Tuple[str, ...] = ("None", "Cap", "Top Hat", "Crown", "Beanie")

DIRECTIONS: Tuple[str, ...] = ("front", "right", "back", "left")

DEFAULT_NAME = "Player"


# ─── Profile ──────────────────────────────────────────────────────────────────

def _clamp_color(value: Any, fallback: Color) -> Color:
    """Coerce anything JSON might hold into a safe 0–255 RGB triple."""
    try:
        seq = list(value)
        if len(seq) < 3:
            return fallback
        return tuple(max(0, min(255, int(round(float(c))))) for c in seq[:3])  # type: ignore[return-value]
    except (TypeError, ValueError):
        return fallback


def _choice(value: Any, options: Tuple[str, ...], fallback: str) -> str:
    text = str(value) if value is not None else ""
    return text if text in options else fallback


class AvatarProfile:
    """One user's avatar look. Cheap to copy and JSON-serializable."""

    def __init__(
        self,
        name: str = DEFAULT_NAME,
        skin: Color = SKIN_TONES[1],
        shirt: Color = SHIRT_COLORS[1],
        pants: Color = PANTS_COLORS[0],
        hair_color: Color = HAIR_COLORS[1],
        hair_style: str = "Short",
        face: str = "Smile",
        hat: str = "None",
    ) -> None:
        self.name: str = (str(name).strip() or DEFAULT_NAME)[:20]
        self.skin: Color = _clamp_color(skin, SKIN_TONES[1])
        self.shirt: Color = _clamp_color(shirt, SHIRT_COLORS[1])
        self.pants: Color = _clamp_color(pants, PANTS_COLORS[0])
        self.hair_color: Color = _clamp_color(hair_color, HAIR_COLORS[1])
        self.hair_style: str = _choice(hair_style, HAIR_STYLES, "Short")
        self.face: str = _choice(face, FACES, "Smile")
        self.hat: str = _choice(hat, HATS, "None")

    # ── Serialization ────────────────────────────────────────────────────────

    def to_dict(self) -> Dict[str, Any]:
        return {
            "name": self.name,
            "skin": list(self.skin),
            "shirt": list(self.shirt),
            "pants": list(self.pants),
            "hair_color": list(self.hair_color),
            "hair_style": self.hair_style,
            "face": self.face,
            "hat": self.hat,
        }

    @classmethod
    def from_dict(cls, data: Any) -> "AvatarProfile":
        if not isinstance(data, dict):
            return cls()
        default = cls()
        return cls(
            name=data.get("name", DEFAULT_NAME),
            skin=_clamp_color(data.get("skin", default.skin), default.skin),
            shirt=_clamp_color(data.get("shirt", default.shirt), default.shirt),
            pants=_clamp_color(data.get("pants", default.pants), default.pants),
            hair_color=_clamp_color(
                data.get("hair_color", default.hair_color), default.hair_color),
            hair_style=_choice(data.get("hair_style"), HAIR_STYLES, "Short"),
            face=_choice(data.get("face"), FACES, "Smile"),
            hat=_choice(data.get("hat"), HATS, "None"),
        )

    def copy(self) -> "AvatarProfile":
        return AvatarProfile.from_dict(self.to_dict())

    # ── Editing helpers ──────────────────────────────────────────────────────

    def randomize(self) -> None:
        """Give the avatar a brand-new random look (keeps the name)."""
        import random
        self.skin = random.choice(SKIN_TONES)
        self.shirt = random.choice(SHIRT_COLORS)
        self.pants = random.choice(PANTS_COLORS)
        self.hair_color = random.choice(HAIR_COLORS)
        self.hair_style = random.choice(HAIR_STYLES)
        self.face = random.choice(FACES)
        self.hat = random.choice(HATS)

    def reset(self) -> None:
        """Restore the default look (keeps the name)."""
        default = AvatarProfile(name=self.name)
        self.skin = default.skin
        self.shirt = default.shirt
        self.pants = default.pants
        self.hair_color = default.hair_color
        self.hair_style = default.hair_style
        self.face = default.face
        self.hat = default.hat


# ─── Persistence ──────────────────────────────────────────────────────────────

def default_avatar_path() -> str:
    """User-level location — deliberately outside any project folder so
    the avatar follows the user between games and checkouts."""
    return os.path.join(os.path.expanduser("~"), ".gameengine", "avatar.json")


def load_avatar(path: Optional[str] = None) -> AvatarProfile:
    """Load the user's saved avatar, or a default one if none exists."""
    path = path or default_avatar_path()
    try:
        with open(path, "r", encoding="utf-8") as f:
            return AvatarProfile.from_dict(json.load(f))
    except Exception:
        return AvatarProfile()


def save_avatar(profile: AvatarProfile, path: Optional[str] = None) -> bool:
    """Persist the avatar. Writes atomically so a crash can't corrupt it."""
    path = path or default_avatar_path()
    try:
        parent = os.path.dirname(path)
        if parent:
            os.makedirs(parent, exist_ok=True)
        tmp = path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(profile.to_dict(), f, indent=2)
        os.replace(tmp, path)
        return True
    except Exception:
        return False


# ─── Player detection ─────────────────────────────────────────────────────────

def find_player_object(world: Any) -> Any:
    """Return the object the avatar should stand in for.

    Convention (already used by the bundled templates):
      1. the first Part/Sprite tagged ``"player"``
      2. otherwise the first Part/Sprite named ``"Player"`` (case-insensitive)
    Returns None when the scene has no recognizable player.
    """
    if world is None:
        return None
    try:
        tagged = world.find_by_tag("player")
    except Exception:
        tagged = []
    for obj in tagged:
        if getattr(obj, "object_type", "") in ("Part", "Sprite"):
            return obj
    for obj in getattr(world, "objects", []):
        if getattr(obj, "object_type", "") not in ("Part", "Sprite"):
            continue
        if str(getattr(obj, "name", "")).strip().lower() == "player":
            return obj
    return None


def is_avatar_player(world: Any, obj: Any) -> bool:
    """True when `obj` is the player and player avatars are in use.

    The project flag is tri-state:
      * ``None``  -> automatic — an avatar is used whenever a player object
                     (named/tagged ``"player"``) exists in the scene;
      * ``True``  -> explicit opt-in for the project;
      * ``False`` -> explicit opt-out for the project.
    """
    flag = getattr(world, "use_player_avatar", None)
    return (flag is not False) and obj is not None \
        and obj is find_player_object(world)


# ─── Rendering ────────────────────────────────────────────────────────────────

_FONT_CACHE: Dict[int, Any] = {}


def _font(size: int):
    size = max(8, int(size))
    font = _FONT_CACHE.get(size)
    if font is None:
        import pygame
        font = pygame.font.SysFont("Segoe UI", size, bold=True)
        _FONT_CACHE[size] = font
    return font


def _darken(color: Color, factor: float = 0.72) -> Color:
    return tuple(max(0, min(255, int(c * factor))) for c in color[:3])  # type: ignore[return-value]


def _lighten(color: Color, factor: float = 0.22) -> Color:
    return tuple(max(0, min(255, int(c + (255 - c) * factor))) for c in color[:3])  # type: ignore[return-value]


def _rect(surface, color, r, radius=0, width=0):
    """Draw a rectangle with consistent, safely-clamped rounding."""
    import pygame
    if r.width < 1 or r.height < 1:
        return
    pygame.draw.rect(surface, color, r, width,
                     border_radius=max(0, int(radius)))


def _make_part(part_w: float, part_h: float, draw, angle: float = 0.0,
               extra_top: float = 0.0):
    """Render one body part on a square canvas whose CENTER is the joint.

    `draw(surface, cx, cy)` receives the pivot position, so rotating the
    whole canvas with ``pygame.transform.rotate`` rotates the part around
    its joint instead of its visual center.
    """
    import pygame

    side = int(max(part_w, 2.0 * (part_h + extra_top)) + 12)
    side = max(8, side)
    surf = pygame.Surface((side, side), pygame.SRCALPHA)
    draw(surf, side / 2.0, side / 2.0)
    if angle:
        surf = pygame.transform.rotate(surf, -float(angle))
    return surf


def _blit_pivot(surface, part_surf, pivot: Tuple[float, float]) -> None:
    surface.blit(part_surf, (int(pivot[0] - part_surf.get_width() / 2),
                             int(pivot[1] - part_surf.get_height() / 2)))


def render_avatar(surface, profile: AvatarProfile, rect, facing: int = 1,
                  walk_phase: float = 0.0, walking: bool = False,
                  pose: Optional[Dict[str, float]] = None,
                  direction: Optional[str] = None, run: bool = False) -> None:
    """Draw a segmented, R15-inspired avatar fitted into ``rect``.

    Pose values are joint rotations in degrees. Older clips using torso/arm/
    leg keys are still accepted and drive the matching upper body segments.
    """
    if profile is None:
        return

    w = max(2, int(rect.width))
    h = max(2, int(rect.height))
    x = int(rect.x)
    y = int(rect.y)
    cx = x + w / 2.0

    direction = direction if direction in DIRECTIONS else "front"
    if direction == "right":
        facing = 1
    elif direction == "left":
        facing = -1
    else:
        facing = 1 if facing >= 0 else -1
    side_view = direction in ("left", "right")

    shirt = profile.shirt
    pants = profile.pants
    outline = (26, 26, 34)

    head_w, head_h = w * (0.52 if side_view else 0.58), h * 0.26
    torso_w = w * (0.38 if side_view else 0.48)
    upper_h, lower_h = h * 0.19, h * 0.16
    upper_arm_h, lower_arm_h = h * 0.18, h * 0.15
    upper_leg_h, lower_leg_h = h * 0.19, h * 0.17
    arm_w = w * (0.12 if side_view else 0.14)
    leg_w = w * (0.15 if side_view else 0.18)
    neck_y = y + h * 0.025 + head_h
    top_y = neck_y
    shoulder_y = top_y + upper_h * 0.12
    hip_y = top_y + upper_h + lower_h

    p = pose or {}
    def angle(new, old=None):
        return float(p.get(new, p.get(old, 0.0) if old else 0.0))
    head_a = angle("head")
    torso_a = angle("upper_torso", "torso")
    lower_torso_a = torso_a + angle("lower_torso")
    la, ra = angle("left_upper_arm", "left_arm"), angle("right_upper_arm", "right_arm")
    ll, rl = angle("left_lower_arm"), angle("right_lower_arm")
    lhand, rhand = angle("left_hand"), angle("right_hand")
    lleg, rleg = angle("left_upper_leg", "left_leg"), angle("right_upper_leg", "right_leg")
    lknee, rknee = angle("left_lower_leg"), angle("right_lower_leg")
    if pose is None:
        swing = math.sin(walk_phase) * (48.0 if run else 30.0) if walking else 0.0
        # A relaxed gait keeps the arms opposite the legs and lets the elbows
        # bend as each arm swings through. Smaller angles read as a walk;
        # running adds stride length and a modest forward brace.
        la, ra, lleg, rleg = -swing * 0.82, swing * 0.82, swing, -swing
        if walking:
            lknee, rknee = max(0, -swing) * (0.72 if run else 0.62), max(0, swing) * (0.72 if run else 0.62)
            ll, rl = 10.0 + max(0, -swing) * 0.18, 10.0 + max(0, swing) * 0.18
            lhand, rhand = -la * 0.12, -ra * 0.12
            torso_a = 5.0 if run else 1.5
            lower_torso_a = torso_a - 1.0
        else:
            head_a = math.sin(walk_phase * 1.5) * 1.2
            torso_a = math.sin(walk_phase) * 0.8
            lower_torso_a = torso_a * 0.5

    def joint(side, y_pos, spread):
        offset = spread * (0.32 if side_view else 0.55)
        return (cx + (offset if side == "right" else -offset), y_pos)

    def endpoint(point, length, rotation):
        r = math.radians(rotation)
        return (point[0] + math.sin(r) * length, point[1] + math.cos(r) * length)

    def segment(point, width, length, rotation, color, far=False):
        draw_color = _darken(color, 0.78) if far else color
        def draw(s, px, py):
            import pygame
            # Extend a couple of pixels past the joint. The next segment is
            # drawn over this cap, hiding the dark seams that used to make
            # elbows and knees look disconnected at game scale.
            overlap = max(2.0, h * 0.018)
            rect_part = pygame.Rect(int(px - width / 2), int(py - overlap),
                                    max(1, int(width)), max(1, int(length + overlap)))
            _rect(s, draw_color, rect_part, radius=max(2, int(width * 0.46)))
        part = _make_part(width, length, draw, rotation)
        _blit_pivot(surface, part, point)
        return endpoint(point, length, rotation)

    far_left = side_view and facing > 0
    limb_order = ("left", "right") if far_left or not side_view else ("right", "left")
    hips = {s: joint(s, hip_y, leg_w) for s in ("left", "right")}
    shoulders = {s: joint(s, shoulder_y, torso_w + arm_w * 0.55) for s in ("left", "right")}
    upper_angles = {"left": lleg, "right": rleg}
    knee_angles = {"left": lknee, "right": rknee}
    arm_angles = {"left": la, "right": ra}
    elbow_angles = {"left": ll, "right": rl}
    hand_angles = {"left": lhand, "right": rhand}

    def draw_leg(side, far=False):
        hip = hips[side]
        knee = segment(hip, leg_w, upper_leg_h, upper_angles[side], pants, far=far)
        ankle = segment(knee, leg_w * 0.92, lower_leg_h,
                        upper_angles[side] + knee_angles[side], pants, far=far)
        # Foot extends forward in profile and remains visible from the front.
        import pygame
        foot_w, foot_h = leg_w * 1.18, max(3, h * 0.055)
        def draw_foot(s, px, py):
            fx = px + (facing * foot_w * 0.18 if side_view else 0)
            shoe = pygame.Rect(int(fx - foot_w / 2), int(py), int(foot_w), int(foot_h))
            _rect(s, (35, 35, 42), shoe, radius=max(2, int(foot_h * 0.35)))
        foot_part = _make_part(foot_w, foot_h, draw_foot, angle(side + "_foot"))
        _blit_pivot(surface, foot_part, ankle)

    def draw_arm(side, far=False):
        shoulder = shoulders[side]
        elbow = segment(shoulder, arm_w, upper_arm_h, arm_angles[side], shirt, far=far)
        forearm_angle = arm_angles[side] + elbow_angles[side]
        wrist = segment(elbow, arm_w * 0.9, lower_arm_h,
                        forearm_angle, shirt, far=far)
        segment(wrist, arm_w * 0.76, arm_w * 0.66,
                forearm_angle + hand_angles[side], profile.skin, far=far)
        # Soft joint caps overlap both adjoining pieces so tiny antialiasing
        # gaps do not show when the arm bends.
        import pygame
        pygame.draw.circle(surface, _darken(shirt, 0.78) if far else shirt,
                           (int(elbow[0]), int(elbow[1])), max(1, int(arm_w * 0.43)))
        pygame.draw.circle(surface, _darken(profile.skin, 0.78) if far else profile.skin,
                           (int(wrist[0]), int(wrist[1])), max(1, int(arm_w * 0.34)))

    # Far arm and legs sit behind the body; near arm is drawn on top below.
    if side_view:
        draw_arm("left" if far_left else "right", far=True)
    for side in limb_order:
        draw_leg(side, side_view and side == ("left" if far_left else "right"))

    # A short neck sits behind both the head and shirt. The overlap keeps the
    # silhouette continuous while preserving a visible human neck shape.
    import pygame
    neck_w = max(2.0, torso_w * 0.24)
    neck_h = max(3.0, h * 0.055)
    neck = pygame.Rect(int(cx - neck_w / 2), int(top_y - neck_h * 0.55),
                       max(2, int(neck_w)), max(3, int(neck_h)))
    _rect(surface, _darken(profile.skin, 0.9), neck,
          radius=max(1, int(neck_w * 0.25)))

    # Two articulated torso sections retain the original clothing details.
    upper_torso = _make_part(torso_w, upper_h, lambda s, px, py: _draw_torso(
        s, profile, px, py, torso_w, upper_h, direction, outline), torso_a)
    lower_torso = _make_part(torso_w * 0.96, lower_h, lambda s, px, py: _draw_torso(
        s, profile, px, py, torso_w * 0.96, lower_h, direction, outline), lower_torso_a)
    _blit_pivot(surface, upper_torso, (cx, top_y))
    lower_pivot = endpoint((cx, top_y), upper_h, torso_a)
    _blit_pivot(surface, lower_torso, lower_pivot)

    if side_view:
        draw_arm("right" if far_left else "left")
    else:
        for side in ("left", "right"):
            draw_arm(side)

    head = _make_part(head_w, head_h, lambda s, px, py: _draw_head(
        s, profile, px, py, head_w, head_h, direction, outline), head_a,
        extra_top=head_h * 0.6)
    _blit_pivot(surface, head, (cx, neck_y))


def _shade_part(part_surf):
    """Darken a rendered limb for the far side of a profile view."""
    import pygame
    shaded = part_surf.copy()
    overlay = pygame.Surface(shaded.get_size(), pygame.SRCALPHA)
    overlay.fill((0, 0, 0, 55))
    shaded.blit(overlay, (0, 0))
    return shaded


# ── Individual body parts ─────────────────────────────────────────────────────

def _draw_leg(surface, profile, cx, cy, lw, lh, outline, far=False,
              direction="front"):
    import pygame
    pants = _darken(profile.pants, 0.78) if far else profile.pants
    rect = pygame.Rect(int(cx - lw / 2), int(cy), max(1, int(lw)), max(1, int(lh)))
    _rect(surface, pants, rect, radius=max(1, int(lw * 0.20)))
    _rect(surface, outline, rect, radius=max(1, int(lw * 0.20)), width=1)
    shoe_h = max(1, int(lh * 0.22))
    if direction in ("left", "right"):
        facing = -1 if direction == "left" else 1
        toe = facing * int(lw * 0.42)
        shoe = pygame.Rect(rect.x + min(0, toe), rect.bottom - shoe_h,
                           rect.width + abs(toe), shoe_h)
        _rect(surface, (35, 35, 42), shoe, radius=max(1, int(lw * 0.14)))
        pygame.draw.line(surface, (105, 108, 120),
                         (shoe.left + 1, shoe.bottom - 1),
                         (shoe.right - 1, shoe.bottom - 1), 1)
    else:
        shoe = pygame.Rect(rect.x, rect.bottom - shoe_h, rect.width, shoe_h)
        _rect(surface, (35, 35, 42), shoe, radius=max(1, int(lw * 0.14)))


def _draw_arm(surface, profile, cx, cy, aw, ah, outline, far=False):
    import pygame
    shirt = _darken(profile.shirt, 0.78) if far else profile.shirt
    rect = pygame.Rect(int(cx - aw / 2), int(cy), max(1, int(aw)), max(1, int(ah)))
    _rect(surface, shirt, rect, radius=max(1, int(aw * 0.24)))
    _rect(surface, outline, rect, radius=max(1, int(aw * 0.24)), width=1)
    hand_h = max(1, int(ah * 0.20))
    hand = pygame.Rect(rect.x, rect.bottom - hand_h, rect.width, hand_h)
    _rect(surface, profile.skin, hand, radius=max(1, int(aw * 0.18)))


def _draw_torso(surface, profile, cx, cy, tw, th, direction, outline):
    import pygame
    rect = pygame.Rect(int(cx - tw / 2), int(cy), max(1, int(tw)), max(1, int(th)))
    radius = max(1, int(min(tw, th) * 0.16))
    _rect(surface, profile.shirt, rect, radius=radius)
    _rect(surface, outline, rect, radius=radius, width=1)

    if direction == "front":
        chest = rect.inflate(-rect.width * 0.30, -rect.height * 0.24)
        _rect(surface, _lighten(profile.shirt, 0.10), chest,
              radius=max(1, int(radius * 0.7)))
    elif direction == "back":
        seam = pygame.Rect(rect.centerx - max(1, int(tw * 0.03)), rect.y + int(th * 0.12),
                           max(1, int(tw * 0.06)), int(th * 0.70))
        _rect(surface, _darken(profile.shirt, 0.80), seam)
    else:
        seam_x = rect.centerx + (-1 if direction == "left" else 1) * int(tw * 0.16)
        seam = pygame.Rect(seam_x, rect.y + int(th * 0.14),
                           max(1, int(tw * 0.05)), int(th * 0.62))
        _rect(surface, _darken(profile.shirt, 0.82), seam)
        front_x = rect.right - max(2, int(tw * 0.10)) if direction == "right" else rect.x
        edge = pygame.Rect(front_x, rect.y + int(th * 0.13),
                           max(1, int(tw * 0.035)), int(th * 0.56))
        _rect(surface, _lighten(profile.shirt, 0.20), edge)
        pygame.draw.circle(surface, _darken(profile.shirt, 0.68),
                           (rect.centerx, rect.y + int(th * 0.22)),
                           max(1, int(tw * 0.025)))


def _draw_head(surface, profile, cx, cy, hw, hh, direction, outline):
    import pygame
    rect = pygame.Rect(int(cx - hw / 2), int(cy - hh), max(1, int(hw)), max(1, int(hh)))
    radius = max(1, int(min(hw, hh) * 0.22))
    _rect(surface, profile.skin, rect, radius=radius)
    _rect(surface, outline, rect, radius=radius, width=1)

    _draw_hair(surface, profile, rect, direction, outline)
    if direction in ("left", "right"):
        facing = -1 if direction == "left" else 1
        ear_x = rect.centerx - facing * hw * 0.28
        ear_y = rect.y + hh * 0.58
        ear = pygame.Rect(int(ear_x - hw * 0.055), int(ear_y - hh * 0.075),
                          max(2, int(hw * 0.11)), max(3, int(hh * 0.15)))
        _rect(surface, _darken(profile.skin, 0.78), ear,
              radius=max(1, ear.width // 2))
        inner_ear = ear.inflate(-max(1, ear.width // 3),
                                -max(1, ear.height // 4))
        _rect(surface, profile.skin, inner_ear,
              radius=max(1, inner_ear.width // 2))
        pygame.draw.line(surface, _darken(profile.skin, 0.72),
                         (ear.centerx, ear.y + 1),
                         (ear.centerx, ear.bottom - 1), 1)
    _draw_face(surface, profile, rect, direction)
    _draw_hat(surface, profile, rect, direction, outline)


# ── Hair ──────────────────────────────────────────────────────────────────────

def _draw_hair(surface, profile, head, direction, outline):
    import pygame

    style = profile.hair_style
    if style == "None":
        return
    hair = profile.hair_color
    hair_dark = _darken(hair, 0.72)
    hw, hh = head.width, head.height

    if direction == "back":
        # The back of the head is mostly hair; leave a small neck strip.
        cap = pygame.Rect(head.x, head.y, head.width, max(2, int(hh * 0.88)))
        radius = max(1, int(min(hw, hh) * 0.22))
        _rect(surface, hair, cap, radius=radius)
        _rect(surface, hair_dark, cap, radius=radius, width=1)
        if style == "Long":
            panel = pygame.Rect(head.x, head.y + int(hh * 0.55),
                                head.width, max(2, int(hh * 0.45)))
            _rect(surface, hair, panel, radius=max(1, int(hw * 0.12)))
        return

    if style == "Short":
        cap = pygame.Rect(head.x, head.y - int(hh * 0.04),
                          head.width, max(2, int(hh * 0.36)))
        _rect(surface, hair, cap, radius=max(1, int(hw * 0.10)))
        _rect(surface, hair_dark, cap, radius=max(1, int(hw * 0.10)), width=1)
        for sx in (head.x, head.right - max(1, int(hw * 0.10))):
            side = pygame.Rect(int(sx), head.y + int(hh * 0.20),
                               max(1, int(hw * 0.10)), max(2, int(hh * 0.34)))
            _rect(surface, hair, side, radius=max(1, int(hw * 0.03)))

    elif style == "Spiky":
        base = pygame.Rect(head.x, head.y - int(hh * 0.02),
                           head.width, max(2, int(hh * 0.24)))
        _rect(surface, hair, base, radius=max(1, int(hw * 0.06)))
        spikes = 5
        for i in range(spikes):
            sx = head.x + hw * (i + 0.15) / spikes
            sw = hw * 0.55 / spikes
            pts = [(sx, head.y + hh * 0.02),
                   (sx + sw / 2, head.y - hh * 0.24),
                   (sx + sw, head.y + hh * 0.02)]
            pygame.draw.polygon(surface, hair, pts)
        pygame.draw.line(surface, hair_dark, (head.x, head.y + hh * 0.02),
                         (head.right, head.y + hh * 0.02), 1)

    elif style == "Bowl":
        cap = pygame.Rect(head.x - int(hw * 0.06), head.y - int(hh * 0.06),
                          head.width + int(hw * 0.12), max(2, int(hh * 0.44)))
        _rect(surface, hair, cap, radius=max(1, int(hw * 0.16)))
        _rect(surface, hair_dark, cap, radius=max(1, int(hw * 0.16)), width=1)
        fringe = pygame.Rect(head.x, head.y + int(hh * 0.18),
                             head.width, max(2, int(hh * 0.16)))
        _rect(surface, hair, fringe, radius=max(1, int(hw * 0.08)))

    elif style == "Long":
        cap = pygame.Rect(head.x - int(hw * 0.04), head.y - int(hh * 0.04),
                          head.width + int(hw * 0.08), max(2, int(hh * 0.34)))
        _rect(surface, hair, cap, radius=max(1, int(hw * 0.10)))
        _rect(surface, hair_dark, cap, radius=max(1, int(hw * 0.10)), width=1)
        panel_w = max(2, int(hw * 0.16))
        panel_h = max(2, int(hh * 0.72))
        for px in (head.x - panel_w // 2, head.right - panel_w // 2):
            panel = pygame.Rect(int(px), head.y + int(hh * 0.22),
                                panel_w, panel_h)
            _rect(surface, hair, panel, radius=max(1, int(hw * 0.05)))
            _rect(surface, hair_dark, panel, radius=max(1, int(hw * 0.05)), width=1)


# ── Face ──────────────────────────────────────────────────────────────────────

def _draw_face(surface, profile, head, direction):
    import pygame

    if direction == "back":
        return

    hw, hh = head.width, head.height
    face = profile.face
    eye_col = (36, 34, 44)
    mouth_col = (120, 50, 55)
    facing = 1 if direction in ("front", "right") else -1

    eye_w = max(1, int(hw * 0.10))
    eye_h = max(1, int(hh * 0.17))
    eye_y = head.y + int(hh * 0.40)
    eye_sep = hw * 0.24
    eye_shift = facing * hw * (0.035 if direction == "front" else 0.19)

    if direction == "front":
        left_eye = pygame.Rect(int(head.centerx - eye_sep / 2 - eye_w / 2 + eye_shift),
                               eye_y, eye_w, eye_h)
        right_eye = pygame.Rect(int(head.centerx + eye_sep / 2 - eye_w / 2 + eye_shift),
                                eye_y, eye_w, eye_h)
    else:
        # Profile: one visible eye, pushed toward the facing side.
        left_eye = pygame.Rect(int(head.centerx + eye_shift - eye_w / 2),
                               eye_y, eye_w, eye_h)
        right_eye = None

    if face == "Cool":
        if direction == "front":
            glasses = pygame.Rect(int(head.x + hw * 0.12), eye_y - int(hh * 0.03),
                                  int(hw * 0.76), max(2, int(hh * 0.20)))
        else:
            glasses = pygame.Rect(int(head.centerx + eye_shift - hw * 0.16),
                                  eye_y - int(hh * 0.03),
                                  int(hw * 0.32), max(2, int(hh * 0.20)))
        _rect(surface, (28, 28, 36), glasses, radius=max(1, int(hw * 0.04)))
        _rect(surface, (150, 200, 255), glasses, radius=max(1, int(hw * 0.04)), width=1)
    else:
        if face == "Wink":
            _rect(surface, eye_col, left_eye)
            if right_eye is not None:
                pygame.draw.line(surface, eye_col,
                                 (right_eye.left, right_eye.centery),
                                 (right_eye.right, right_eye.centery),
                                 max(1, int(hh * 0.04)))
        else:
            _rect(surface, eye_col, left_eye)
            if right_eye is not None:
                _rect(surface, eye_col, right_eye)

    if direction in ("left", "right") and face != "Cool":
        # A small projecting nose makes the side silhouette read as a face
        # instead of a front-facing square with one eye removed.
        nose_y = head.y + int(hh * 0.56)
        front_x = head.right - 1 if facing > 0 else head.x + 1
        tip_x = front_x + facing * max(2, int(hw * 0.085))
        nose = [(front_x, nose_y - max(1, int(hh * 0.045))),
                (tip_x, nose_y + max(1, int(hh * 0.015))),
                (front_x, nose_y + max(1, int(hh * 0.08)))]
        pygame.draw.polygon(surface, profile.skin, nose)
        pygame.draw.line(surface, _darken(profile.skin, 0.78), nose[0], nose[1], 1)

    mouth_w = max(2, int(hw * (0.14 if direction in ("left", "right") else 0.30)))
    mouth_x = int(head.centerx + eye_shift - mouth_w / 2)
    mouth_y = head.y + int(hh * 0.70)

    if face in ("Smile", "Cool", "Wink"):
        pygame.draw.arc(surface, mouth_col,
                        pygame.Rect(mouth_x, mouth_y - int(hh * 0.06),
                                    mouth_w, max(2, int(hh * 0.22))),
                        0.0, math.pi, max(1, int(hh * 0.05)))
    elif face == "Happy":
        pygame.draw.arc(surface, mouth_col,
                        pygame.Rect(mouth_x, mouth_y - int(hh * 0.08),
                                    mouth_w, max(2, int(hh * 0.30))),
                        0.0, math.pi, max(1, int(hh * 0.06)))
    else:  # Neutral
        pygame.draw.line(surface, mouth_col,
                         (mouth_x, mouth_y + int(hh * 0.06)),
                         (mouth_x + mouth_w, mouth_y + int(hh * 0.06)),
                         max(1, int(hh * 0.05)))


# ── Hat ───────────────────────────────────────────────────────────────────────

def _draw_hat(surface, profile, head, direction, outline):
    import pygame

    hat = profile.hat
    if hat == "None":
        return
    hw, hh = head.width, head.height
    facing = -1 if direction == "left" else 1

    if hat == "Cap":
        dome = pygame.Rect(head.x - int(hw * 0.02), head.y - int(hh * 0.24),
                           head.width + int(hw * 0.04), max(2, int(hh * 0.30)))
        _rect(surface, (200, 55, 65), dome, radius=max(1, int(hw * 0.12)))
        _rect(surface, outline, dome, radius=max(1, int(hw * 0.12)), width=1)
        brim_w = int(hw * 0.70)
        brim_x = int(head.centerx + facing * hw * 0.10 - brim_w / 2)
        brim = pygame.Rect(brim_x, head.y + int(hh * 0.02), brim_w,
                           max(2, int(hh * 0.08)))
        _rect(surface, (160, 40, 50), brim, radius=max(1, int(hw * 0.04)))

    elif hat == "Top Hat":
        brim = pygame.Rect(head.x - int(hw * 0.12), head.y - int(hh * 0.06),
                           head.width + int(hw * 0.24), max(2, int(hh * 0.10)))
        _rect(surface, (30, 30, 38), brim, radius=max(1, int(hw * 0.03)))
        top = pygame.Rect(head.x + int(hw * 0.16), head.y - int(hh * 0.48),
                          int(hw * 0.68), max(2, int(hh * 0.44)))
        _rect(surface, (38, 38, 48), top, radius=max(1, int(hw * 0.05)))
        _rect(surface, (200, 60, 70), pygame.Rect(top.x, top.y + int(top.height * 0.68),
                                                  top.width, max(2, int(top.height * 0.16))))

    elif hat == "Crown":
        base_y = head.y - int(hh * 0.05)
        pts = [
            (head.x + hw * 0.12, base_y),
            (head.x + hw * 0.20, base_y - hh * 0.26),
            (head.x + hw * 0.34, base_y - hh * 0.06),
            (head.x + hw * 0.50, base_y - hh * 0.34),
            (head.x + hw * 0.66, base_y - hh * 0.06),
            (head.x + hw * 0.80, base_y - hh * 0.26),
            (head.x + hw * 0.88, base_y),
        ]
        pygame.draw.polygon(surface, (245, 200, 60), pts)
        pygame.draw.polygon(surface, (150, 110, 20), pts, 1)
        pygame.draw.circle(surface, (255, 80, 90),
                           (int(head.x + hw * 0.50), int(base_y - hh * 0.14)),
                           max(1, int(hw * 0.05)))

    elif hat == "Beanie":
        dome = pygame.Rect(head.x - int(hw * 0.03), head.y - int(hh * 0.28),
                           head.width + int(hw * 0.06), max(2, int(hh * 0.36)))
        _rect(surface, (80, 160, 200), dome, radius=max(1, int(hw * 0.20)))
        _rect(surface, outline, dome, radius=max(1, int(hw * 0.20)), width=1)
        band = pygame.Rect(dome.x, dome.bottom - int(hh * 0.10),
                           dome.width, max(2, int(hh * 0.10)))
        _rect(surface, (50, 120, 160), band, radius=max(1, int(hw * 0.05)))
        pygame.draw.circle(surface, (240, 240, 240),
                           (dome.centerx, dome.y + int(hh * 0.02)),
                           max(1, int(hw * 0.07)))


def render_name_tag(surface, name: str, center_x: float, top_y: float,
                    vp_rect=None, zoom: float = 1.0) -> None:
    """Draw a small Roblox-style name tag above the avatar."""
    import pygame

    text = (name or "").strip()
    if not text:
        return
    font = _font(max(9, int(12 * max(0.7, min(2.0, zoom)))))
    label = font.render(text, True, (255, 255, 255))
    pad = 4
    r = pygame.Rect(int(center_x - label.get_width() / 2 - pad),
                    int(top_y - label.get_height() - 8 - pad),
                    label.get_width() + pad * 2,
                    label.get_height() + pad * 2)
    if vp_rect is not None:
        if r.top < vp_rect.top + 2:
            r.top = vp_rect.top + 2
        if r.left < vp_rect.left + 2:
            r.left = vp_rect.left + 2
        if r.right > vp_rect.right - 2:
            r.right = vp_rect.right - 2
    bg = pygame.Surface(r.size, pygame.SRCALPHA)
    bg.fill((18, 18, 26, 185))
    surface.blit(bg, r.topleft)
    pygame.draw.rect(surface, (90, 150, 230), r, 1, border_radius=4)
    surface.blit(label, (r.x + pad, r.y + pad))
