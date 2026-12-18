"""
ui_objects.py — Screen-space UI system (Roblox/Defold style)

All UI objects render in screen space, always on top of the world.
They support:
  - Parent/child hierarchy (children move/hide with their panel)
  - Anchor system (pin to screen edges, auto-resize)
  - Tween animation (animate any property over time)

Types:
  UIPanel      — container with title bar, drag, children, layout
  UIButton     — clickable button
  UILabel      — text display with word-wrap
  UIBar        — health/progress bar with color zones
  UIImage      — display an image/sprite in screen space
  UISlider     — draggable value input

Anchor values (anchor_x / anchor_y):
  "left","center","right"   /   "top","center","bottom"
  When set, x/y become OFFSETS from that anchor point.
  e.g. anchor_x="right", x=-10  →  10px from right edge

Script API:
  world.find("PanelName").visible = False     # hide panel + all children
  world.find("HealthBar").value = 50          # set bar value
  world.find("ScoreLabel").text = "100"       # set label text
  world.find("Slider1").value                 # read slider value
  tween(self, "x", 400, 0.5, "ease_out")     # animate x to 400 in 0.5s
"""

import pygame
import math
import os


# ─── Anchor helpers ───────────────────────────────────────────────────────────

ANCHOR_X = {"left": 0.0, "center": 0.5, "right": 1.0}
ANCHOR_Y = {"top":  0.0, "center": 0.5, "bottom": 1.0}


def resolve_pos(obj, vp_rect_or_w, vp_h=None, parent_rect=None):
    """
    Resolve absolute screen position with anchors.
    Can pass either (obj, vp_rect, None, parent_rect) or (obj, vp_w, vp_h, parent_rect).
    """
    if isinstance(vp_rect_or_w, pygame.Rect):
        vp_rect = vp_rect_or_w
        pw, ph = vp_rect.width, vp_rect.height
        ox  = vp_rect.x
        oy  = vp_rect.y
    else:
        pw, ph = vp_rect_or_w, vp_h
        ox, oy = 0, 0

    if parent_rect:
        pw, ph = parent_rect.width, parent_rect.height
        ox, oy = parent_rect.x, parent_rect.y

    ax = ANCHOR_X.get(getattr(obj, "anchor_x", "left"), 0.0)
    ay = ANCHOR_Y.get(getattr(obj, "anchor_y", "top"),  0.0)

    sx = ox + int(ax * pw) + int(obj.x)
    sy = oy + int(ay * ph) + int(obj.y)
    return sx, sy


# ─── Font faces ───────────────────────────────────────────────────────────────

# Windows font matching returns the LIGHT face for a family name: match_font
# ("Segoe UI") is seguili.ttf and match_font("Calibri") is calibril.ttf. Those
# are ~10% ink coverage at UI sizes, which is why default text looked faint and
# washed out. When that happens, prefer the family's regular file instead.
_LIGHT_SUFFIXES = ("li", "l", "light", "thin", "hairline",
                   "ultralight", "extralight", "semilight")


def _looks_light(stem):
    lowered = stem.lower()
    return any(lowered.endswith(sfx) and len(lowered) > len(sfx)
               for sfx in _LIGHT_SUFFIXES)


def _regular_face_for(font_path, family=None):
    """Given a light font file, find the regular-weight file beside it.

    The naming is inconsistent, so more than one spelling is tried: the
    requested family name slugged ("Segoe UI" -> segoeui.ttf, which is how
    Windows actually names it), then the matched stem with a trailing light
    marker removed ("calibril" -> calibri... no, -> calibri), then the spelled
    out forms ("arial_light" -> arial). Returns None when there is nothing
    better to switch to, in which case the caller keeps what it had."""
    folder, filename = os.path.split(font_path)
    stem, ext = os.path.splitext(filename)
    if not _looks_light(stem):
        return None

    candidates = []
    if family:
        slug = "".join(c for c in family.lower() if c.isalnum())
        if slug:
            candidates.append(slug)
    for suffix in _LIGHT_SUFFIXES:
        if stem.lower().endswith(suffix) and len(stem) > len(suffix):
            candidates.append(stem[: -len(suffix)].lower())
            break

    for candidate in candidates:
        for ext_try in (ext, ".ttf", ".ttc"):
            path = os.path.join(folder, candidate + ext_try)
            if os.path.exists(path) and path.lower() != font_path.lower():
                return path
    return None


# The game viewport can be rendered into a supersampled surface while the
# editor chrome remains at native window resolution. Renderer temporarily
# changes this value around in-game UI drawing so fonts match that surface.
_UI_RENDER_SCALE = 1

def set_ui_render_scale(scale):
    global _UI_RENDER_SCALE
    _UI_RENDER_SCALE = max(1, int(scale))

def get_ui_render_scale():
    """Return the active supersampling factor for UI drawing."""
    return _UI_RENDER_SCALE

def load_ui_font(font_name, size, bold=False):
    """Resolve a UI font by family name, without the thin-face surprise.

    An explicit file path is always used as-is. Otherwise the family is
    matched against the installed fonts, and if that lands on a light weight
    the regular file next to it is used instead - which is what makes
    "Segoe UI" and "Calibri" legible at 14-18px. Pass bold=True to ask for the
    bold face of the family.
    """
    size = max(1, int(round(size * _UI_RENDER_SCALE)))
    if font_name and os.path.splitext(font_name)[1].lower() in (".ttf", ".otf", ".ttc"):
        return pygame.font.Font(font_name, size)
    if font_name and os.path.isfile(font_name):
        return pygame.font.Font(font_name, size)

    matched = pygame.font.match_font(font_name) if font_name else None
    if matched and not bold:
        regular = _regular_face_for(matched, font_name)
        if regular:
            return pygame.font.Font(regular, size)
    try:
        return pygame.font.SysFont(font_name, size, bold=bold)
    except Exception:
        return pygame.font.Font(None, size)


# ─── Base UI Object ───────────────────────────────────────────────────────────

class UIObject:
    _id_counter = 0

    def __init__(self, name="UI", x=10, y=10, width=120, height=36):
        UIObject._id_counter += 1
        self.id           = UIObject._id_counter
        self.name         = name
        self.x            = float(x)
        self.y            = float(y)
        self.width        = float(width)
        self.height       = float(height)
        self.visible      = True
        self.z_index      = 100
        self.locked       = False
        self.script       = ""
        self.object_type  = "UI"
        self.color        = (66, 135, 245)
        self.bg_color     = (40, 40, 50)
        self.text_color   = (255, 255, 255)
        self.text         = ""
        self.font_size    = 14
        self.font_name    = "Segoe UI"
        self.border_radius = 4
        self.border_color  = (80, 80, 100)
        self.border_width  = 1
        self.alpha         = 255
        # Hierarchy
        self.parent_panel  = ""    # name of parent UIPanel ("" = root)
        # Anchoring (Roblox/Defold style)
        self.anchor_x      = "left"    # "left"|"center"|"right"
        self.anchor_y      = "top"     # "top"|"center"|"bottom"
        # World-object attachment — lets a UI widget "stick" to a world
        # object's screen position every frame: health bars over enemies,
        # name tags, dialogue boxes over NPCs, etc. Leave follow_target
        # empty for ordinary screen-space UI (the default, unchanged
        # behavior). See update_follow() below and World.attach_ui().
        self.follow_target   = ""          # name of a world object to track
        self.follow_anchor   = "above"     # "above"|"center"|"below" the target's box
        self.follow_offset_x = 0.0
        self.follow_offset_y = 0.0
        self.hide_when_target_hidden = True
        self._follow_rect    = None      # set per frame by update_follow()
        # Custom UI style — import a texture as this widget's background
        # instead of a flat color (buttons/panels: think "skin" or
        # "theme" image, e.g. a fantasy-UI frame graphic). Leave empty
        # for the default flat-color look. bg_image_slice > 0 uses
        # 9-slice scaling (keeps the image's corners crisp instead of
        # smearing them) — 0 just stretches the whole image to fit.
        self.bg_image_path  = ""
        self.bg_image_slice = 0
        self._bg_surface = None
        self._bg_path_loaded = ""
        # Runtime
        self._hovered      = False
        self._pressed      = False
        self._font_cache   = {}
        # Text weight and contrast. bold picks the family's bold face; the
        # default is heavier than before because the light face Windows hands
        # back for "Segoe UI"/"Calibri" is nearly unreadable at UI sizes.
        # text_shadow adds a 1px dark offset behind every glyph, which is the
        # cheapest way to keep a label legible over a busy scene.
        self.bold          = False
        self.text_shadow   = False
        self.shadow_color  = (0, 0, 0)
        self.props         = {}
        # UI elements can carry reusable Behavior components just like world
        # objects. Keep the full component container so serialization and the
        # shared ScriptRunner lifecycle work without a parallel UI-only path.
        from components import ComponentList
        self.components    = ComponentList()

    def get_screen_rect(self, vp_rect=None, parent_rect=None):
        """Return absolute screen rect, resolving anchors."""
        # A widget following a world object draws wherever update_follow last
        # put it, not at its authored x/y. This is deliberately kept out of
        # x/y itself: overwriting them every frame meant a Play session (or
        # even just the editor drawing a frame) rewrote the object's stored
        # position with camera-space coordinates, and saving the project then
        # baked those in - so a saved file came back with its name tags and
        # health bars in the wrong place.
        if self.follow_target and self._follow_rect is not None:
            r = self._follow_rect
            if parent_rect is not None:
                return r.move(-parent_rect.x, -parent_rect.y)
            return r
        if vp_rect is None:
            vp_rect = pygame.Rect(0, 0, 960, 600)
        sx, sy = resolve_pos(self, vp_rect, parent_rect=parent_rect)
        return pygame.Rect(sx, sy, max(1, int(self.width)), max(1, int(self.height)))

    def update_follow(self, world, renderer, canvas_rect):
        """If follow_target is set, work out where this widget should be drawn
        so it tracks that world object's current screen position. Called once
        per frame by the renderer, BEFORE drawing, so this works the same in
        the editor and in Play — health bars/name tags/dialogue boxes stick to
        their target as it moves and the camera pans or zooms. A no-op if
        follow_target is empty or not found.

        The result lands in _follow_rect, which get_screen_rect() prefers.
        This widget's own x/y/anchor_x/anchor_y are left exactly as authored,
        so following never rewrites what gets saved to the project file."""
        self._follow_rect = None
        if not self.follow_target:
            return
        target = next((o for o in world.objects if o.name == self.follow_target), None)
        if target is None:
            return
        if self.hide_when_target_hidden:
            self.visible = target.visible

        cx = target.x + target.width / 2
        if self.follow_anchor == "below":
            wy = target.y + target.height
        elif self.follow_anchor == "center":
            wy = target.y + target.height / 2
        else:  # "above" (default) — e.g. a health bar over an enemy's head
            wy = target.y

        sx, sy = renderer.world_to_screen(cx, wy, canvas_rect)
        w, h = max(1, int(self.width)), max(1, int(self.height))
        fx = sx - w / 2 + self.follow_offset_x
        if self.follow_anchor == "below":
            fy = sy + self.follow_offset_y
        elif self.follow_anchor == "center":
            fy = sy - h / 2 + self.follow_offset_y
        else:
            fy = sy - h + self.follow_offset_y
        self._follow_rect = pygame.Rect(int(fx), int(fy), w, h)

    def contains_point(self, px, py):
        return self.get_screen_rect().collidepoint(px, py)

    def _shape_radius(self, rect):
        """The border radius actually used for drawing.

        Clamped to half the shorter side: past that point the shape is
        already a pill (or a circle when width == height), and a larger
        value would just be clipped by pygame anyway. Keeping the clamp in
        one place means the fill, shadow, gloss and border all agree on the
        same silhouette.
        """
        try:
            radius = int(self.border_radius)
        except (TypeError, ValueError):
            radius = 0
        return max(0, min(radius, min(rect.width, rect.height) // 2))

    def _draw_bg_texture(self, surface, rect):
        """Draw bg_image_path into rect instead of a flat color — stretch
        if bg_image_slice is 0, otherwise 9-slice (corners stay crisp,
        only the edges/middle stretch — the standard trick for a custom
        UI skin image to look good at any button/panel size). Returns
        True if it drew something, False if there's no image to use (so
        the caller can fall back to its normal flat-color drawing)."""
        if not self.bg_image_path:
            return False
        if self._bg_path_loaded != self.bg_image_path:
            from animation import ASSETS
            self._bg_surface = ASSETS.load(self.bg_image_path)
            self._bg_path_loaded = self.bg_image_path
        img = self._bg_surface
        if img is None:
            return False

        dw, dh = max(1, rect.width), max(1, rect.height)
        m = self.bg_image_slice
        if m <= 0:
            try:
                scaled = pygame.transform.smoothscale(img, (dw, dh))
                surface.blit(scaled, rect.topleft)
            except Exception:
                pass
            return True

        iw, ih = img.get_size()
        m = max(1, min(m, iw // 2 - 1, ih // 2 - 1, dw // 2 - 1, dh // 2 - 1))
        if m <= 0:
            try:
                scaled = pygame.transform.smoothscale(img, (dw, dh))
                surface.blit(scaled, rect.topleft)
            except Exception:
                pass
            return True

        src = {
            'tl': pygame.Rect(0, 0, m, m), 'tm': pygame.Rect(m, 0, iw - 2*m, m),
            'tr': pygame.Rect(iw - m, 0, m, m),
            'ml': pygame.Rect(0, m, m, ih - 2*m), 'mm': pygame.Rect(m, m, iw - 2*m, ih - 2*m),
            'mr': pygame.Rect(iw - m, m, m, ih - 2*m),
            'bl': pygame.Rect(0, ih - m, m, m), 'bm': pygame.Rect(m, ih - m, iw - 2*m, m),
            'br': pygame.Rect(iw - m, ih - m, m, m),
        }
        dst = {
            'tl': pygame.Rect(rect.x, rect.y, m, m), 'tr': pygame.Rect(rect.right - m, rect.y, m, m),
            'bl': pygame.Rect(rect.x, rect.bottom - m, m, m),
            'br': pygame.Rect(rect.right - m, rect.bottom - m, m, m),
            'tm': pygame.Rect(rect.x + m, rect.y, dw - 2*m, m),
            'bm': pygame.Rect(rect.x + m, rect.bottom - m, dw - 2*m, m),
            'ml': pygame.Rect(rect.x, rect.y + m, m, dh - 2*m),
            'mr': pygame.Rect(rect.right - m, rect.y + m, m, dh - 2*m),
            'mm': pygame.Rect(rect.x + m, rect.y + m, dw - 2*m, dh - 2*m),
        }
        old_clip = surface.get_clip()
        surface.set_clip(rect)
        for key in ('tl', 'tm', 'tr', 'ml', 'mm', 'mr', 'bl', 'bm', 'br'):
            sr, dr = src[key], dst[key]
            if sr.width <= 0 or sr.height <= 0 or dr.width <= 0 or dr.height <= 0:
                continue
            try:
                piece = img.subsurface(sr)
                if dr.size != sr.size:
                    piece = pygame.transform.smoothscale(piece, dr.size)
                surface.blit(piece, dr.topleft)
            except Exception:
                pass
        surface.set_clip(old_clip)
        return True

    def get_font(self, size=None):
        size = size or self.font_size
        key = (self.font_name, size, self.bold, _UI_RENDER_SCALE)
        if key not in self._font_cache:
            self._font_cache[key] = load_ui_font(self.font_name, size, self.bold)
        return self._font_cache[key]

    def render_text(self, text, color=None, size=None, antialias=True):
        """Render a line of this widget's text, honouring bold and the optional
        1px drop shadow. The shadow is what makes a small label stay readable
        when it sits on top of a busy, colourful scene."""
        color = self.text_color if color is None else color
        font = self.get_font(size)
        surface = font.render(str(text), antialias, color)
        if self.text_shadow:
            padded = pygame.Surface((surface.get_width() + 2,
                                     surface.get_height() + 2),
                                    pygame.SRCALPHA)
            shadow = font.render(str(text), antialias, self.shadow_color)
            padded.blit(shadow, (1, 1))
            padded.blit(surface, (0, 0))
            surface = padded
        return surface

    def draw(self, surface, rect):
        """rect = absolute screen rect to draw into (pre-resolved)."""
        pass

    def handle_play_event(self, event, rect, script_runner):
        """rect = pre-resolved screen rect."""
        return None

    def reset_state(self):
        self._hovered = False
        self._pressed = False

    def to_dict(self):
        return {
            "type": self.object_type, "id": self.id,
            "name": self.name, "x": self.x, "y": self.y,
            "width": self.width, "height": self.height,
            "visible": self.visible, "z_index": self.z_index,
            "locked": self.locked, "script": self.script,
            "color": list(self.color), "bg_color": list(self.bg_color),
            "text_color": list(self.text_color), "text": self.text,
            "font_size": self.font_size, "font_name": self.font_name,
            "bold": self.bold, "text_shadow": self.text_shadow,
            "shadow_color": list(self.shadow_color),
            "border_radius": self.border_radius,
            "border_color": list(self.border_color),
            "border_width": self.border_width, "alpha": self.alpha,
            "parent_panel": self.parent_panel,
            "anchor_x": self.anchor_x, "anchor_y": self.anchor_y,
            "props": self.props,
            "follow_target": self.follow_target,
            "follow_anchor": self.follow_anchor,
            "follow_offset_x": self.follow_offset_x,
            "follow_offset_y": self.follow_offset_y,
            "hide_when_target_hidden": self.hide_when_target_hidden,
            "bg_image_path": self.bg_image_path,
            "bg_image_slice": self.bg_image_slice,
            "components": [c.to_dict() for c in self.components],
        }

    @classmethod
    def _load_base(cls, obj, data):
        obj.visible      = data.get("visible", True)
        obj.z_index      = data.get("z_index", 100)
        obj.locked       = data.get("locked", False)
        obj.script       = data.get("script", "")
        obj.color        = tuple(data.get("color",       [66,135,245]))
        obj.bg_color     = tuple(data.get("bg_color",    [40,40,50]))
        obj.text_color   = tuple(data.get("text_color",  [255,255,255]))
        obj.text         = data.get("text", "")
        obj.font_size    = data.get("font_size", 14)
        obj.font_name    = data.get("font_name", "Segoe UI")
        obj.bold         = bool(data.get("bold", False))
        obj.text_shadow  = bool(data.get("text_shadow", False))
        obj.shadow_color = tuple(data.get("shadow_color", [0, 0, 0]))
        obj.border_radius= data.get("border_radius", 4)
        obj.border_color = tuple(data.get("border_color",[80,80,100]))
        obj.border_width = data.get("border_width", 1)
        obj.alpha        = data.get("alpha", 255)
        obj.parent_panel = data.get("parent_panel", "")
        obj.anchor_x     = data.get("anchor_x", "left")
        obj.anchor_y     = data.get("anchor_y", "top")
        obj.props        = data.get("props", {})
        obj.follow_target   = data.get("follow_target", "")
        obj.follow_anchor   = data.get("follow_anchor", "above")
        obj.follow_offset_x = data.get("follow_offset_x", 0.0)
        obj.follow_offset_y = data.get("follow_offset_y", 0.0)
        obj.hide_when_target_hidden = data.get("hide_when_target_hidden", True)
        obj.bg_image_path  = data.get("bg_image_path", "")
        obj.bg_image_slice = data.get("bg_image_slice", 0)
        from components import ComponentList, component_from_dict
        obj.components = ComponentList()
        for component_data in data.get("components", []):
            obj.components.add(component_from_dict(component_data))
        return obj

    def copy(self):
        d = self.to_dict()
        d["name"] = self.name + "_copy"
        return ui_object_from_dict(d)

    # Stubs so engine code doesn't crash
    @property
    def rotation(self):       return 0.0
    @property
    def physics_enabled(self):return False
    @property
    def velocity_x(self):     return 0.0
    @property
    def velocity_y(self):     return 0.0


class _DummyComponentList:
    """Stub so UI objects don't crash code that iterates obj.components."""
    def __iter__(self): return iter([])
    def __len__(self):  return 0


# ─── UI Panel ─────────────────────────────────────────────────────────────────

class UIPanel(UIObject):
    """
    Container panel. Children are drawn inside it, clipped to its bounds.
    Children move, show, and hide with the panel.

    Layout modes:
      "free"    — children at their own x,y relative to panel top-left
      "vbox"    — stack children vertically with gap
      "hbox"    — stack children horizontally with gap

    Adding children:
      In Properties panel → click "+ Add Child Button/Label/Bar/etc."
      Or from script: world.find("Panel1").add_child("Button1")
    """

    LAYOUT_MODES = ["free", "vbox", "hbox"]

    def __init__(self, name="Panel", x=10, y=10, width=260, height=180):
        super().__init__(name, x, y, width, height)
        self.object_type   = "UIPanel"
        self.bg_color      = (22, 22, 30)
        self.alpha         = 230
        self.border_color  = (70, 70, 100)
        self.border_width  = 1
        self.border_radius = 6
        self.title         = ""
        self.title_color   = (35, 35, 55)
        self.draggable     = True
        self.closeable     = False
        self.padding       = 8
        self.gap           = 6          # spacing between children in layout
        self.layout        = "free"     # "free"|"vbox"|"hbox"
        self.show_shadow   = True
        self.clip_children = True       # clip children to panel bounds
        # Child names (ordered list)
        self.children      = []         # list of child UIObject names
        # Runtime
        self._dragging     = False
        self._drag_ox      = 0
        self._drag_oy      = 0
        self._title_font   = None

    @property
    def title_h(self):
        return 26 if self.title else 0

    def get_inner_rect(self, panel_screen_rect):
        """Content area rect (below title bar, inside padding)."""
        r = panel_screen_rect
        return pygame.Rect(
            r.x + self.padding,
            r.y + self.title_h + self.padding,
            r.width  - self.padding * 2,
            r.height - self.title_h - self.padding * 2,
        )

    def add_child(self, child_name):
        if child_name not in self.children:
            self.children.append(child_name)

    def remove_child(self, child_name):
        if child_name in self.children:
            self.children.remove(child_name)

    def layout_children(self, world_ui_objs, panel_rect):
        """
        Apply auto-layout to children.
        Returns dict {name: pygame.Rect} of resolved child rects.
        """
        inner = self.get_inner_rect(panel_rect)
        child_objs = [o for o in world_ui_objs
                      if o.name in self.children and o.visible]
        rects = {}

        if self.layout == "free":
            for c in child_objs:
                sx = inner.x + c.x
                sy = inner.y + c.y
                rects[c.name] = pygame.Rect(sx, sy, max(1,int(c.width)), max(1,int(c.height)))

        elif self.layout == "vbox":
            cy = inner.y
            for c in child_objs:
                rects[c.name] = pygame.Rect(inner.x, cy, inner.width, max(1,int(c.height)))
                cy += int(c.height) + self.gap

        elif self.layout == "hbox":
            cx = inner.x
            for c in child_objs:
                rects[c.name] = pygame.Rect(cx, inner.y, max(1,int(c.width)), inner.height)
                cx += int(c.width) + self.gap

        return rects

    def draw(self, surface, rect):
        """rect = absolute screen rect of the panel."""
        if not self.visible: return
        scale = _UI_RENDER_SCALE
        border_radius = int(round(self.border_radius * scale))
        border_width = max(1, int(round(self.border_width * scale))) if self.border_width else 0
        title_h = int(round(self.title_h * scale))

        # Shadow — rounded to match the panel, so a large border_radius
        # doesn't leave a square block peeking out behind the corners.
        if self.show_shadow:
            sh = rect.move(4 * scale, 5 * scale)
            ss = pygame.Surface((max(1, sh.width), max(1, sh.height)),
                                pygame.SRCALPHA)
            radius = self._shape_radius(ss.get_rect())
            if radius > 0:
                pygame.draw.rect(ss, (0, 0, 0, 70), ss.get_rect(),
                                 border_radius=radius)
            else:
                ss.fill((0, 0, 0, 70))
            surface.blit(ss, sh.topleft)

        # Background
        used_texture = self._draw_bg_texture(surface, rect)
        if not used_texture:
            if self.alpha < 255:
                ps = pygame.Surface((max(1, rect.width), max(1, rect.height)),
                                    pygame.SRCALPHA)
                pygame.draw.rect(ps, (*self.bg_color[:3], self.alpha),
                                 ps.get_rect(),
                                 border_radius=self._shape_radius(ps.get_rect()))
                surface.blit(ps, rect.topleft)
            else:
                pygame.draw.rect(surface, self.bg_color, rect, border_radius=border_radius)

        # Title bar
        if self.title:
            tkey = (self.font_name, self.font_size, self.bold, _UI_RENDER_SCALE)
            if not self._title_font or getattr(self, "_title_font_key", None) != tkey:
                self._title_font = load_ui_font(self.font_name, self.font_size,
                                                self.bold)
                self._title_font_key = tkey
            tr = pygame.Rect(rect.x, rect.y, rect.width, title_h)
            pygame.draw.rect(surface, self.title_color, tr,
                             border_top_left_radius=border_radius,
                             border_top_right_radius=border_radius)
            pygame.draw.line(surface, self.border_color,
                             (rect.x, rect.y+title_h),
                             (rect.right, rect.y+title_h))
            tl = self._title_font.render(str(self.title), True, self.text_color)
            surface.blit(tl, (rect.x+8*scale, tr.centery-tl.get_height()//2))
            # Close button
            if self.closeable:
                cr = pygame.Rect(rect.right-22*scale, rect.y+4*scale, 18*scale, 18*scale)
                mx,my = pygame.mouse.get_pos()
                cc = (180,60,60) if cr.collidepoint(mx,my) else (80,40,40)
                pygame.draw.rect(surface, cc, cr, border_radius=3*scale)
                clf = pygame.font.SysFont("Segoe UI",10 * scale)
                xl = clf.render("✕", True, (255,255,255))
                surface.blit(xl,(cr.centerx-xl.get_width()//2, cr.centery-xl.get_height()//2))
                # Input events are in logical canvas coordinates, not supersampled
                # surface coordinates. Store the close hitbox in logical space.
                self._close_btn = pygame.Rect(
                    int(round(cr.x / scale)), int(round(cr.y / scale)),
                    max(1, int(round(cr.width / scale))),
                    max(1, int(round(cr.height / scale))))
            else:
                self._close_btn = None

        # Border
        if border_width > 0:
            pygame.draw.rect(surface, self.border_color, rect,
                             border_width, border_radius=border_radius)

    def handle_play_event(self, event, rect, script_runner):
        if not self.visible: return None
        title_rect = pygame.Rect(rect.x, rect.y, rect.width, max(self.title_h, 1))

        if event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
            if self.closeable and hasattr(self,"_close_btn") and \
               self._close_btn and self._close_btn.collidepoint(event.pos):
                self.visible = False
                if script_runner:
                    script_runner.call_fn("on_panel_close", self.name)
                return "close"
            if self.draggable and self.title and title_rect.collidepoint(event.pos):
                self._dragging = True
                self._drag_ox  = event.pos[0] - rect.x
                self._drag_oy  = event.pos[1] - rect.y

        if event.type == pygame.MOUSEMOTION and self._dragging:
            self.x = event.pos[0] - self._drag_ox
            self.y = event.pos[1] - self._drag_oy

        if event.type == pygame.MOUSEBUTTONUP and event.button == 1:
            self._dragging = False
        return None

    def reset_state(self):
        self._dragging = False

    def to_dict(self):
        d = super().to_dict()
        d.update({
            "type": "UIPanel", "title": self.title,
            "title_color": list(self.title_color),
            "draggable": self.draggable, "closeable": self.closeable,
            "padding": self.padding, "gap": self.gap,
            "layout": self.layout, "show_shadow": self.show_shadow,
            "clip_children": self.clip_children,
            "children": list(self.children),
        })
        return d

    @classmethod
    def from_dict(cls, data):
        obj = cls(data.get("name","Panel"), data.get("x",10), data.get("y",10),
                  data.get("width",260), data.get("height",180))
        UIObject._load_base(obj, data)
        obj.title        = data.get("title","")
        obj.title_color  = tuple(data.get("title_color",[35,35,55]))
        obj.draggable    = data.get("draggable",True)
        obj.closeable    = data.get("closeable",False)
        obj.padding      = data.get("padding",8)
        obj.gap          = data.get("gap",6)
        obj.layout       = data.get("layout","free")
        obj.show_shadow  = data.get("show_shadow",True)
        obj.clip_children= data.get("clip_children",True)
        obj.children     = data.get("children",[])
        return obj

    def copy(self):
        d = self.to_dict(); d["name"] = self.name+"_copy"; d["children"]=[]
        return UIPanel.from_dict(d)


# ─── UI Label ─────────────────────────────────────────────────────────────────

class UILabel(UIObject):
    def __init__(self, name="Label", x=10, y=10, width=180, height=28):
        super().__init__(name, x, y, width, height)
        self.object_type = "UILabel"
        self.text        = "Label"
        self.align       = "left"
        self.bg_color    = (0,0,0)
        self.alpha       = 0
        self.border_width= 0
        self.wrap        = False
        self.text_key    = ""
        self.default_text = self.text

    def draw(self, surface, rect):
        if not self.visible: return
        if self.alpha > 0:
            s = pygame.Surface((rect.width, rect.height), pygame.SRCALPHA)
            s.fill((*self.bg_color[:3], self.alpha))
            surface.blit(s, rect.topleft)
        font = self.get_font()
        if self.wrap:
            words = str(self.text).split()
            lines = []; line = ""
            for w in words:
                test = (line+" "+w).strip()
                if font.size(test)[0] <= rect.width-8: line=test
                else:
                    if line: lines.append(line)
                    line=w
            if line: lines.append(line)
            lh = font.get_linesize()
            old = surface.get_clip(); surface.set_clip(rect)
            for i,l in enumerate(lines):
                ls = self.render_text(l)
                surface.blit(ls,(rect.x+4, rect.y+4+i*lh))
            surface.set_clip(old)
        else:
            lbl = self.render_text(self.text)
            if self.align == "center":   tx = rect.centerx - lbl.get_width()//2
            elif self.align == "right":  tx = rect.right - lbl.get_width() - 4
            else:                        tx = rect.x + 4
            ty = rect.centery - lbl.get_height()//2
            old = surface.get_clip(); surface.set_clip(rect)
            surface.blit(lbl,(tx,ty))
            surface.set_clip(old)

    def to_dict(self):
        d = super().to_dict(); d["type"]="UILabel"; d["align"]=self.align; d["wrap"]=self.wrap
        d["text_key"] = self.text_key; d["default_text"] = self.default_text
        return d

    @classmethod
    def from_dict(cls, data):
        obj = cls(data.get("name","Label"),data.get("x",10),data.get("y",10),
                  data.get("width",180),data.get("height",28))
        UIObject._load_base(obj,data)
        obj.align=data.get("align","left"); obj.wrap=data.get("wrap",False)
        obj.text_key=data.get("text_key",""); obj.default_text=data.get("default_text",obj.text)
        return obj

    def copy(self):
        d=self.to_dict(); d["name"]=self.name+"_copy"; return UILabel.from_dict(d)


# ─── UI Button ────────────────────────────────────────────────────────────────

class UIButton(UIObject):
    def __init__(self, name="Button", x=10, y=10, width=120, height=36):
        super().__init__(name, x, y, width, height)
        self.object_type = "UIButton"
        self.text        = "Button"
        self.color       = (50,120,220)
        self.hover_color = (70,150,255)
        self.press_color = (30,90,170)
        self.on_click_fn = "on_button_click"
        self.align       = "center"
        self.text_key    = ""
        self.default_text = self.text

    def reset_state(self):
        self._hovered = False; self._pressed = False

    def draw(self, surface, rect):
        if not self.visible: return
        bg = self.press_color if self._pressed else \
             self.hover_color if self._hovered else self.color
        w, h = max(1, int(rect.width)), max(1, int(rect.height))
        shape = pygame.Rect(0, 0, w, h)
        radius = self._shape_radius(shape)

        # Shadow in the SAME silhouette as the button. Previously this was a
        # solid rectangle offset behind the face, so a round/pill button
        # looked like a circle sitting on top of a square.
        shadow_alpha = int(55 * max(0, min(255, int(self.alpha))) / 255)
        shadow = pygame.Surface((w, h), pygame.SRCALPHA)
        if radius > 0:
            pygame.draw.rect(shadow, (0, 0, 0, shadow_alpha), shape,
                             border_radius=radius)
        else:
            shadow.fill((0, 0, 0, shadow_alpha))
        surface.blit(shadow, rect.move(2, 3).topleft)

        # Compose the face on its own transparent surface so the texture,
        # gloss and press tint can all be clipped to the same silhouette.
        face = pygame.Surface((w, h), pygame.SRCALPHA)
        used_texture = self._draw_bg_texture(face, shape)
        if not used_texture:
            pygame.draw.rect(face, bg, shape, border_radius=radius)
            if not self._pressed:
                # Top gloss: a soft band that gets rounded off by the mask
                # below, instead of a hard rectangle across the button.
                gh = max(2, h // 3)
                gloss = pygame.Surface((max(1, w - 4), gh), pygame.SRCALPHA)
                gloss.fill((255, 255, 255, 35))
                face.blit(gloss, (2, 2))
        elif self._pressed or self._hovered:
            # Still show a subtle press/hover tint over a custom texture
            tint = pygame.Surface((w, h), pygame.SRCALPHA)
            tint.fill((0, 0, 0, 60) if self._pressed else (255, 255, 255, 25))
            face.blit(tint, (0, 0))

        # Keep everything (custom skin included) inside the rounded shape.
        if radius > 0:
            mask = pygame.Surface((w, h), pygame.SRCALPHA)
            pygame.draw.rect(mask, (255, 255, 255, 255), shape,
                             border_radius=radius)
            face.blit(mask, (0, 0), special_flags=pygame.BLEND_RGBA_MULT)

        if self.border_width > 0:
            pygame.draw.rect(face, self.border_color, shape,
                             self.border_width, border_radius=radius)

        font = self.get_font()
        lbl  = self.render_text(self.text)
        if self.align == "left":    tx = 8
        elif self.align == "right": tx = w - lbl.get_width() - 8
        else:                       tx = (w - lbl.get_width()) // 2
        ty   = (h - lbl.get_height()) // 2 + (1 if self._pressed else 0)
        face.blit(lbl, (tx, ty))

        # Honour the alpha property every other UI widget already supports.
        # Applied last so the border and label fade with the face.
        if self.alpha < 255:
            fade = pygame.Surface((w, h), pygame.SRCALPHA)
            fade.fill((255, 255, 255, max(0, min(255, int(self.alpha)))))
            face.blit(fade, (0, 0), special_flags=pygame.BLEND_RGBA_MULT)

        surface.blit(face, rect.topleft)

    def handle_play_event(self, event, rect, script_runner):
        if event.type == pygame.MOUSEMOTION:
            self._hovered = rect.collidepoint(event.pos)
        if event.type == pygame.MOUSEBUTTONDOWN and event.button==1:
            if rect.collidepoint(event.pos):
                self._pressed=True; self._hovered=True
        if event.type == pygame.MOUSEBUTTONUP and event.button==1:
            was = self._pressed; self._pressed=False
            if was and rect.collidepoint(event.pos):
                if script_runner:
                    # Fire on_click() on THIS button's own script
                    script_runner.call_fn_on_obj(self, "on_click")
                    # Fire on_button_click(name) globally on all scripts
                    script_runner.call_fn(self.on_click_fn, self.name)
                return "click"
        return None

    def to_dict(self):
        d=super().to_dict(); d.update({"type":"UIButton",
            "hover_color":list(self.hover_color),"press_color":list(self.press_color),
            "on_click_fn":self.on_click_fn,"align":self.align,
            "text_key":self.text_key,"default_text":self.default_text}); return d

    @classmethod
    def from_dict(cls, data):
        obj=cls(data.get("name","Button"),data.get("x",10),data.get("y",10),
                data.get("width",120),data.get("height",36))
        UIObject._load_base(obj,data)
        obj.hover_color=tuple(data.get("hover_color",[70,150,255]))
        obj.press_color=tuple(data.get("press_color",[30,90,170]))
        obj.on_click_fn=data.get("on_click_fn","on_button_click")
        obj.align=data.get("align","center")
        obj.text_key=data.get("text_key",""); obj.default_text=data.get("default_text",obj.text)
        return obj

    def copy(self):
        d=self.to_dict(); d["name"]=self.name+"_copy"; return UIButton.from_dict(d)


# ─── UI Bar ───────────────────────────────────────────────────────────────────

class UIBar(UIObject):
    def __init__(self, name="Bar", x=10, y=10, width=200, height=20):
        super().__init__(name, x, y, width, height)
        self.object_type = "UIBar"
        self.value       = 75.0
        self.max_value   = 100.0
        self.color       = (80,200,80)
        self.bg_color    = (30,30,40)
        self.low_color   = (220,60,60)
        self.mid_color   = (220,180,40)
        self.show_text   = False
        self.direction   = "horizontal"
        self.border_radius=4
        self.border_width = 1
        self.border_color = (60,60,80)

    @property
    def fraction(self):
        return max(0.0, min(1.0, self.value/max(1,self.max_value)))

    def _fill_color(self):
        f=self.fraction
        if f<0.25: return self.low_color
        if f<0.50: return self.mid_color
        return self.color

    def draw(self, surface, rect):
        if not self.visible: return
        pygame.draw.rect(surface, self.bg_color, rect, border_radius=self.border_radius)
        f=self.fraction; fc=self._fill_color()
        if self.direction=="vertical":
            fh=max(0,int(rect.height*f))
            fill=pygame.Rect(rect.x,rect.bottom-fh,rect.width,fh)
        else:
            fw=max(0,int(rect.width*f))
            fill=pygame.Rect(rect.x,rect.y,fw,rect.height)
        if fill.width>0 and fill.height>0:
            old=surface.get_clip(); surface.set_clip(rect)
            pygame.draw.rect(surface,fc,fill,border_radius=self.border_radius)
            surface.set_clip(old)
        if self.border_width>0:
            pygame.draw.rect(surface,self.border_color,rect,self.border_width,border_radius=self.border_radius)
        if self.show_text:
            font=self.get_font(max(10,self.font_size))
            lbl=self.render_text(f"{int(self.value)}/{int(self.max_value)}", size=max(10, self.font_size))
            old=surface.get_clip(); surface.set_clip(rect)
            surface.blit(lbl,(rect.centerx-lbl.get_width()//2, rect.centery-lbl.get_height()//2))
            surface.set_clip(old)

    def to_dict(self):
        d=super().to_dict(); d.update({"type":"UIBar","value":self.value,"max_value":self.max_value,
            "low_color":list(self.low_color),"mid_color":list(self.mid_color),
            "show_text":self.show_text,"direction":self.direction}); return d

    @classmethod
    def from_dict(cls, data):
        obj=cls(data.get("name","Bar"),data.get("x",10),data.get("y",10),
                data.get("width",200),data.get("height",20))
        UIObject._load_base(obj,data)
        obj.value=data.get("value",75.0); obj.max_value=data.get("max_value",100.0)
        obj.low_color=tuple(data.get("low_color",[220,60,60]))
        obj.mid_color=tuple(data.get("mid_color",[220,180,40]))
        obj.show_text=data.get("show_text",False)
        obj.direction=data.get("direction","horizontal"); return obj

    def copy(self):
        d=self.to_dict(); d["name"]=self.name+"_copy"; return UIBar.from_dict(d)


# ─── UI Image ─────────────────────────────────────────────────────────────────

class UIImage(UIObject):
    """Display an image in screen space. Supports scaling modes."""

    SCALE_MODES = ["stretch", "fit", "fill", "tile", "none"]

    def __init__(self, name="Image", x=10, y=10, width=100, height=100):
        super().__init__(name, x, y, width, height)
        self.object_type = "UIImage"
        self.image_path  = ""
        self.scale_mode  = "stretch"   # stretch|fit|fill|tile|none
        self.tint        = (255,255,255)   # multiply tint
        self.bg_color    = (40,40,50)
        self.border_width= 0
        self._surface    = None
        self._path_loaded= ""

    def _load(self):
        if self.image_path and self.image_path != self._path_loaded:
            try:
                from animation import ASSETS
                s = ASSETS.load(self.image_path)
                self._surface = s
                self._path_loaded = self.image_path
            except Exception:
                self._surface = None

    def draw(self, surface, rect):
        if not self.visible: return
        self._load()
        if not self._surface:
            pygame.draw.rect(surface, self.bg_color, rect, border_radius=self.border_radius)
            if self.border_width > 0:
                pygame.draw.rect(surface, self.border_color, rect,
                                 self.border_width, border_radius=self.border_radius)
            font = pygame.font.SysFont("Segoe UI", 11)
            lbl  = font.render("No Image", True, (100,100,100))
            surface.blit(lbl,(rect.centerx-lbl.get_width()//2, rect.centery-lbl.get_height()//2))
            return

        sw, sh = self._surface.get_size()

        if self.scale_mode == "stretch":
            img = pygame.transform.scale(self._surface,(rect.width,rect.height))
            surface.blit(img, rect.topleft)

        elif self.scale_mode == "fit":
            scale = min(rect.width/sw, rect.height/sh)
            nw,nh = int(sw*scale), int(sh*scale)
            img = pygame.transform.scale(self._surface,(nw,nh))
            bx = rect.x+(rect.width-nw)//2
            by = rect.y+(rect.height-nh)//2
            old=surface.get_clip(); surface.set_clip(rect)
            surface.blit(img,(bx,by)); surface.set_clip(old)

        elif self.scale_mode == "fill":
            scale = max(rect.width/sw, rect.height/sh)
            nw,nh = int(sw*scale), int(sh*scale)
            img = pygame.transform.scale(self._surface,(nw,nh))
            bx = rect.x+(rect.width-nw)//2
            by = rect.y+(rect.height-nh)//2
            old=surface.get_clip(); surface.set_clip(rect)
            surface.blit(img,(bx,by)); surface.set_clip(old)

        elif self.scale_mode == "tile":
            old=surface.get_clip(); surface.set_clip(rect)
            for ty in range(rect.y, rect.bottom, sh):
                for tx in range(rect.x, rect.right, sw):
                    surface.blit(self._surface,(tx,ty))
            surface.set_clip(old)

        else:  # none
            old=surface.get_clip(); surface.set_clip(rect)
            surface.blit(self._surface, rect.topleft)
            surface.set_clip(old)

        if self.border_width > 0:
            pygame.draw.rect(surface, self.border_color, rect,
                             self.border_width, border_radius=self.border_radius)

    def to_dict(self):
        d=super().to_dict(); d.update({"type":"UIImage","image_path":self.image_path,
            "scale_mode":self.scale_mode,"tint":list(self.tint)}); return d

    @classmethod
    def from_dict(cls, data):
        obj=cls(data.get("name","Image"),data.get("x",10),data.get("y",10),
                data.get("width",100),data.get("height",100))
        UIObject._load_base(obj,data)
        obj.image_path=data.get("image_path","")
        obj.scale_mode=data.get("scale_mode","stretch")
        obj.tint=tuple(data.get("tint",[255,255,255])); return obj

    def copy(self):
        d=self.to_dict(); d["name"]=self.name+"_copy"; return UIImage.from_dict(d)


# ─── UI Slider ────────────────────────────────────────────────────────────────

class UISlider(UIObject):
    """
    Draggable slider input.

    Script usage:
      val = world.find("VolumeSlider").value    # 0.0 – 1.0 (or min–max)
      world.find("SpeedSlider").value = 0.5
    """

    def __init__(self, name="Slider", x=10, y=10, width=200, height=24):
        super().__init__(name, x, y, width, height)
        self.object_type  = "UISlider"
        self.value        = 0.5      # current value (0–1 unless min/max set)
        self.min_value    = 0.0
        self.max_value    = 1.0
        self.step         = 0.0      # 0 = continuous, >0 = snaps to steps
        self.track_color  = (50,50,60)
        self.fill_color   = (60,120,220)
        self.handle_color = (200,220,255)
        self.on_change_fn = "on_slider_change"
        self._dragging    = False

    @property
    def fraction(self):
        r = self.max_value - self.min_value
        if r == 0: return 0.0
        return max(0.0, min(1.0, (self.value - self.min_value) / r))

    def draw(self, surface, rect):
        if not self.visible: return
        # Track
        track_h = max(4, rect.height // 3)
        track_r = pygame.Rect(rect.x, rect.centery - track_h//2, rect.width, track_h)
        pygame.draw.rect(surface, self.track_color, track_r, border_radius=track_h//2)
        # Fill
        fill_w = int(rect.width * self.fraction)
        if fill_w > 0:
            fill_r = pygame.Rect(rect.x, track_r.y, fill_w, track_h)
            pygame.draw.rect(surface, self.fill_color, fill_r, border_radius=track_h//2)
        # Handle
        hx = rect.x + int(rect.width * self.fraction)
        hh = rect.height
        hw = max(8, hh)
        handle_r = pygame.Rect(hx - hw//2, rect.y, hw, hh)
        pygame.draw.rect(surface, self.handle_color, handle_r, border_radius=hw//2)
        pygame.draw.rect(surface, (100,140,200), handle_r, 1, border_radius=hw//2)
        # Value label
        font = self.get_font(max(10, self.font_size - 2))
        lbl  = self.render_text(f"{self.value:.2f}", size=max(10, self.font_size - 2))
        surface.blit(lbl, (rect.x + rect.width + 4, rect.centery - lbl.get_height()//2))

    def handle_play_event(self, event, rect, script_runner):
        if event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
            if rect.collidepoint(event.pos):
                self._dragging = True
                self._update_value(event.pos[0], rect, script_runner)
        if event.type == pygame.MOUSEMOTION and self._dragging:
            self._update_value(event.pos[0], rect, script_runner)
        if event.type == pygame.MOUSEBUTTONUP and event.button == 1:
            self._dragging = False
        return None

    def _update_value(self, mx, rect, script_runner):
        frac = max(0.0, min(1.0, (mx - rect.x) / max(1, rect.width)))
        raw  = self.min_value + frac * (self.max_value - self.min_value)
        if self.step > 0:
            raw = round(raw / self.step) * self.step
        self.value = raw
        if script_runner:
            script_runner.call_fn(self.on_change_fn, self.name, self.value)

    def reset_state(self):
        self._dragging = False

    def to_dict(self):
        d=super().to_dict(); d.update({"type":"UISlider","value":self.value,
            "min_value":self.min_value,"max_value":self.max_value,"step":self.step,
            "track_color":list(self.track_color),"fill_color":list(self.fill_color),
            "handle_color":list(self.handle_color),"on_change_fn":self.on_change_fn}); return d

    @classmethod
    def from_dict(cls, data):
        obj=cls(data.get("name","Slider"),data.get("x",10),data.get("y",10),
                data.get("width",200),data.get("height",24))
        UIObject._load_base(obj,data)
        obj.value=data.get("value",0.5); obj.min_value=data.get("min_value",0.0)
        obj.max_value=data.get("max_value",1.0); obj.step=data.get("step",0.0)
        obj.track_color=tuple(data.get("track_color",[50,50,60]))
        obj.fill_color=tuple(data.get("fill_color",[60,120,220]))
        obj.handle_color=tuple(data.get("handle_color",[200,220,255]))
        obj.on_change_fn=data.get("on_change_fn","on_slider_change"); return obj

    def copy(self):
        d=self.to_dict(); d["name"]=self.name+"_copy"; return UISlider.from_dict(d)


# ─── UI Input ─────────────────────────────────────────────────────────────────

class UIInput(UIObject):
    """
    A clickable text/number entry field players can type into during Play
    — name entry, chat boxes, cheat codes, numeric settings, etc.

    input_type = "text"   — free text, up to max_length characters
    input_type = "number" — digits/decimal only while typing; clamped to
                             [min_value, max_value] once focus is lost or
                             Enter is pressed

    Script usage:
        world.find("NameInput").value            # current text (str)
        world.find("ScoreInput").value = "10"
        world.find("ScoreInput").numeric_value    # float, 0.0 if not a number

    Fires (if you define matching functions somewhere):
        on_input_change(name, value)   — every keystroke
        on_input_submit(name, value)   — Enter pressed
        (or directly on THIS object's own script: on_change(value), on_submit(value))
    """

    def __init__(self, name="Input", x=10, y=10, width=200, height=32):
        super().__init__(name, x, y, width, height)
        self.object_type  = "UIInput"
        self.input_type   = "text"          # "text" | "number"
        self.value        = ""
        self.placeholder  = "Enter text..."
        self.max_length   = 64
        self.min_value    = 0.0
        self.max_value    = 100.0
        self.bg_color     = (30, 30, 40)
        self.border_color = (80, 80, 100)
        self.focus_color  = (0, 120, 212)
        self.text_color   = (255, 255, 255)
        self.on_change_fn = "on_input_change"
        self.on_submit_fn = "on_input_submit"
        self._focused     = False
        self._cursor_pos  = 0

    @property
    def numeric_value(self):
        try:
            return float(self.value)
        except (TypeError, ValueError):
            return 0.0

    def _clamp_numeric(self):
        if self.input_type != "number":
            return
        try:
            v = float(self.value) if str(self.value).strip() not in ("", "-", ".") else 0.0
        except ValueError:
            v = 0.0
        v = max(self.min_value, min(self.max_value, v))
        self.value = str(int(v)) if v == int(v) else str(v)
        self._cursor_pos = len(self.value)

    def draw(self, surface, rect):
        if not self.visible:
            return
        bg = tuple(min(255, c + 15) for c in self.bg_color[:3]) if self._focused else self.bg_color
        pygame.draw.rect(surface, bg, rect, border_radius=self.border_radius)
        border = self.focus_color if self._focused else self.border_color
        pygame.draw.rect(surface, border, rect, max(1, self.border_width),
                         border_radius=self.border_radius)

        font = self.get_font()
        old = surface.get_clip()
        surface.set_clip(rect)

        if not self.value and not self._focused:
            label = self.render_text(self.placeholder, color=(120, 120, 130))
            surface.blit(label, (rect.x + 8, rect.centery - label.get_height() // 2))
        else:
            label = self.render_text(self.value)
            surface.blit(label, (rect.x + 8, rect.centery - label.get_height() // 2))
            if self._focused and (pygame.time.get_ticks() // 500) % 2 == 0:
                cpos = max(0, min(self._cursor_pos, len(self.value)))
                cx = rect.x + 8 + font.size(self.value[:cpos])[0]
                pygame.draw.line(surface, self.text_color,
                                 (cx, rect.y + 6), (cx, rect.bottom - 6), 1)

        surface.set_clip(old)

    def handle_play_event(self, event, rect, script_runner):
        """Mouse focus only — actual typing is routed in separately via
        handle_key_event() since UIObject.handle_play_event never sees
        keyboard events (see engine.py's KEYDOWN routing)."""
        if event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
            was = self._focused
            self._focused = rect.collidepoint(event.pos)
            if self._focused:
                self._cursor_pos = len(self.value)
            elif was:
                self._clamp_numeric()
        return None

    def handle_key_event(self, event, script_runner):
        """Called directly by the engine each frame this field has
        keyboard focus (see Engine._find_focused_ui_input)."""
        if not self._focused:
            return
        self._cursor_pos = max(0, min(self._cursor_pos, len(self.value)))
        changed = False

        if event.key == pygame.K_BACKSPACE:
            if self._cursor_pos > 0:
                self.value = self.value[:self._cursor_pos - 1] + self.value[self._cursor_pos:]
                self._cursor_pos -= 1
                changed = True
        elif event.key == pygame.K_DELETE:
            if self._cursor_pos < len(self.value):
                self.value = self.value[:self._cursor_pos] + self.value[self._cursor_pos + 1:]
                changed = True
        elif event.key == pygame.K_LEFT:
            self._cursor_pos = max(0, self._cursor_pos - 1)
        elif event.key == pygame.K_RIGHT:
            self._cursor_pos = min(len(self.value), self._cursor_pos + 1)
        elif event.key == pygame.K_HOME:
            self._cursor_pos = 0
        elif event.key == pygame.K_END:
            self._cursor_pos = len(self.value)
        elif event.key in (pygame.K_RETURN, pygame.K_KP_ENTER):
            self._clamp_numeric()
            self._focused = False
            if script_runner:
                script_runner.call_fn_on_obj(self, "on_submit", self.value)
                script_runner.call_fn(self.on_submit_fn, self.name, self.value)
            return
        elif event.key in (pygame.K_TAB, pygame.K_ESCAPE):
            self._clamp_numeric()
            self._focused = False
            return
        elif event.unicode and event.unicode.isprintable():
            ch = event.unicode
            if self.input_type == "number" and ch not in "0123456789.-":
                pass
            elif len(self.value) < self.max_length:
                self.value = self.value[:self._cursor_pos] + ch + self.value[self._cursor_pos:]
                self._cursor_pos += 1
                changed = True

        if changed and script_runner:
            script_runner.call_fn_on_obj(self, "on_change", self.value)
            script_runner.call_fn(self.on_change_fn, self.name, self.value)

    def reset_state(self):
        self._focused = False
        self._cursor_pos = 0

    def to_dict(self):
        d = super().to_dict()
        d.update({
            "type": "UIInput",
            "input_type": self.input_type,
            "value": self.value,
            "placeholder": self.placeholder,
            "max_length": self.max_length,
            "min_value": self.min_value,
            "max_value": self.max_value,
            "focus_color": list(self.focus_color),
            "on_change_fn": self.on_change_fn,
            "on_submit_fn": self.on_submit_fn,
        })
        return d

    @classmethod
    def from_dict(cls, data):
        obj = cls(data.get("name", "Input"), data.get("x", 10), data.get("y", 10),
                  data.get("width", 200), data.get("height", 32))
        UIObject._load_base(obj, data)
        obj.input_type   = data.get("input_type", "text")
        obj.value        = data.get("value", "")
        obj.placeholder  = data.get("placeholder", "Enter text...")
        obj.max_length   = data.get("max_length", 64)
        obj.min_value    = data.get("min_value", 0.0)
        obj.max_value    = data.get("max_value", 100.0)
        obj.focus_color  = tuple(data.get("focus_color", [0, 120, 212]))
        obj.on_change_fn = data.get("on_change_fn", "on_input_change")
        obj.on_submit_fn = data.get("on_submit_fn", "on_input_submit")
        return obj

    def copy(self):
        d = self.to_dict()
        d["name"] = self.name + "_copy"
        return UIInput.from_dict(d)


# ─── UI Checkbox ──────────────────────────────────────────────────────────────

class UICheckbox(UIObject):
    """A clickable boolean input. Read or set ``value`` from scripts."""

    def __init__(self, name="Checkbox", x=10, y=10, width=180, height=28):
        super().__init__(name, x, y, width, height)
        self.object_type = "UICheckbox"
        self.text = "Checkbox"
        self.value = False
        self.on_change_fn = "on_checkbox_change"
        self._pressed = False

    def draw(self, surface, rect):
        if not self.visible:
            return
        box = pygame.Rect(rect.x, rect.y + max(0, (rect.height - 18) // 2), 18, 18)
        pygame.draw.rect(surface, self.bg_color, box, border_radius=3)
        pygame.draw.rect(surface, self.border_color, box, max(1, self.border_width), border_radius=3)
        if self.value:
            pygame.draw.line(surface, self.color, (box.x + 4, box.y + 9),
                             (box.x + 8, box.y + 13), 3)
            pygame.draw.line(surface, self.color, (box.x + 8, box.y + 13),
                             (box.x + 15, box.y + 4), 3)
        label = self.render_text(self.text)
        surface.blit(label, (box.right + 7, rect.centery - label.get_height() // 2))

    def handle_play_event(self, event, rect, script_runner):
        if event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
            self._pressed = rect.collidepoint(event.pos)
        elif event.type == pygame.MOUSEBUTTONUP and event.button == 1:
            clicked = self._pressed and rect.collidepoint(event.pos)
            self._pressed = False
            if clicked:
                self.value = not self.value
                if script_runner:
                    script_runner.call_fn_on_obj(self, "on_change", self.value)
                    script_runner.call_fn(self.on_change_fn, self.name, self.value)
                return "change"
        return None

    def reset_state(self):
        self._pressed = False

    def to_dict(self):
        d = super().to_dict()
        d.update({"type": "UICheckbox", "value": bool(self.value),
                  "on_change_fn": self.on_change_fn})
        return d

    @classmethod
    def from_dict(cls, data):
        obj = cls(data.get("name", "Checkbox"), data.get("x", 10),
                  data.get("y", 10), data.get("width", 180),
                  data.get("height", 28))
        UIObject._load_base(obj, data)
        obj.value = bool(data.get("value", False))
        obj.on_change_fn = data.get("on_change_fn", "on_checkbox_change")
        return obj

    def copy(self):
        d = self.to_dict(); d["name"] = self.name + "_copy"
        return UICheckbox.from_dict(d)


# ─── UI Dropdown ─────────────────────────────────────────────────────────────

class UIDropdown(UIObject):
    """A compact option picker with a script-readable string ``value``."""

    OPTION_H = 28
    MAX_VISIBLE = 5

    def __init__(self, name="Dropdown", x=10, y=10, width=180, height=32):
        super().__init__(name, x, y, width, height)
        self.object_type = "UIDropdown"
        self.options = ["Option 1", "Option 2", "Option 3"]
        self.selected_index = 0
        self.on_change_fn = "on_dropdown_change"
        self._open = False
        self._option_rects = []

    @property
    def value(self):
        if not self.options:
            return ""
        self.selected_index = max(0, min(self.selected_index, len(self.options) - 1))
        return str(self.options[self.selected_index])

    @value.setter
    def value(self, value):
        value = str(value)
        if value in self.options:
            self.selected_index = self.options.index(value)

    @property
    def options_text(self):
        return " | ".join(self.options)

    @options_text.setter
    def options_text(self, text):
        self.options = [part.strip() for part in str(text).split("|") if part.strip()]
        self.selected_index = max(0, min(self.selected_index, max(0, len(self.options) - 1)))

    def draw(self, surface, rect):
        if not self.visible:
            return
        pygame.draw.rect(surface, self.bg_color, rect, border_radius=self.border_radius)
        pygame.draw.rect(surface, self.border_color, rect, max(1, self.border_width),
                         border_radius=self.border_radius)
        label = self.render_text(self.value or "Select…")
        surface.blit(label, (rect.x + 8, rect.centery - label.get_height() // 2))
        pygame.draw.polygon(surface, self.text_color,
                            [(rect.right - 18, rect.centery - 3),
                             (rect.right - 8, rect.centery - 3),
                             (rect.right - 13, rect.centery + 3)])
        self._option_rects = []
        if self._open:
            for i, option in enumerate(self.options[:self.MAX_VISIBLE]):
                row = pygame.Rect(rect.x, rect.bottom + i * self.OPTION_H,
                                  rect.width, self.OPTION_H)
                self._option_rects.append(row)
                pygame.draw.rect(surface, self.bg_color, row)
                pygame.draw.rect(surface, self.border_color, row, 1)
                text = self.render_text(str(option))
                surface.blit(text, (row.x + 8, row.centery - text.get_height() // 2))

    def handle_play_event(self, event, rect, script_runner):
        if event.type != pygame.MOUSEBUTTONDOWN or event.button != 1:
            return None
        if self._open:
            for i, row in enumerate(self._option_rects):
                if row.collidepoint(event.pos):
                    if i < len(self.options):
                        self.selected_index = i
                        if script_runner:
                            script_runner.call_fn_on_obj(self, "on_change", self.value)
                            script_runner.call_fn(self.on_change_fn, self.name, self.value)
                    self._open = False
                    return "select"
            if not rect.collidepoint(event.pos):
                self._open = False
                return "close"
        if rect.collidepoint(event.pos):
            self._open = not self._open
            return "toggle"
        return None

    def reset_state(self):
        self._open = False

    def to_dict(self):
        d = super().to_dict()
        d.update({"type": "UIDropdown", "options": list(self.options),
                  "selected_index": self.selected_index,
                  "on_change_fn": self.on_change_fn})
        return d

    @classmethod
    def from_dict(cls, data):
        obj = cls(data.get("name", "Dropdown"), data.get("x", 10),
                  data.get("y", 10), data.get("width", 180),
                  data.get("height", 32))
        UIObject._load_base(obj, data)
        obj.options = [str(v) for v in data.get("options", obj.options)]
        obj.selected_index = max(0, min(int(data.get("selected_index", 0)),
                                        max(0, len(obj.options) - 1)))
        obj.on_change_fn = data.get("on_change_fn", "on_dropdown_change")
        return obj

    def copy(self):
        d = self.to_dict(); d["name"] = self.name + "_copy"
        return UIDropdown.from_dict(d)


# ─── Registry ─────────────────────────────────────────────────────────────────

UI_REGISTRY = {
    "UIPanel":  UIPanel,
    "UILabel":  UILabel,
    "UIButton": UIButton,
    "UIBar":    UIBar,
    "UIImage":  UIImage,
    "UISlider": UISlider,
    "UIInput":  UIInput,
    "UICheckbox": UICheckbox,
    "UIDropdown": UIDropdown,
}

UI_TYPES = set(UI_REGISTRY.keys())

UI_ICONS = {
    "UIPanel":  "▭",
    "UILabel":  "Ａ",
    "UIButton": "⬜",
    "UIBar":    "▬",
    "UIImage":  "🖼",
    "UISlider": "⊟",
    "UIInput":  "⌨",
    "UICheckbox": "☑",
    "UIDropdown": "▾",
}


def ui_object_from_dict(data):
    t = data.get("type","UILabel")
    cls = UI_REGISTRY.get(t)
    return cls.from_dict(data) if cls else None


def is_ui_type(obj_type):
    return obj_type in UI_TYPES
