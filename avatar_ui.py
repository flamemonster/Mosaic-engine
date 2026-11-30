"""avatar_ui.py — shared avatar editor overlay for the Studio and Launcher.

One editor, two entry points:
  * Studio toolbar → Avatar
  * Launcher home screen → Customize Avatar

The look is stored at the user level (see avatar.py), so saving it here
changes the avatar used by every game that opts in.
"""

import pygame

from avatar import (AvatarProfile, DIRECTIONS, FACES, HAIR_COLORS, HAIR_STYLES,
                    HATS, PANTS_COLORS, SHIRT_COLORS, SKIN_TONES,
                    load_avatar, render_avatar, save_avatar)

# Studio-ish palette
BG          = (24, 25, 28)
PANEL       = (30, 30, 42)
PANEL_DARK  = (20, 20, 28)
BORDER      = (70, 80, 105)
TEXT        = (220, 220, 230)
TEXT_DIM    = (150, 155, 175)
TEXT_WHITE  = (255, 255, 255)
ACCENT      = (64, 156, 255)
ACCENT_DARK = (0, 120, 212)
BTN         = (55, 55, 72)
BTN_HOVER   = (72, 74, 95)
GREEN       = (92, 210, 120)

COLOR_ROWS = (
    ("Skin tone", "skin", SKIN_TONES),
    ("Shirt", "shirt", SHIRT_COLORS),
    ("Pants", "pants", PANTS_COLORS),
    ("Hair color", "hair_color", HAIR_COLORS),
)

STYLE_ROWS = (
    ("Hair style", "hair_style", HAIR_STYLES),
    ("Face", "face", FACES),
    ("Hat", "hat", HATS),
)


class AvatarEditor:
    """Modal avatar customizer shared by both apps."""

    def __init__(self, profile=None):
        self.profile = profile.copy() if profile else load_avatar()
        self.visible = False
        self.name_focus = False
        self.saved = False
        self.world = None
        self.project_enabled = False
        self.on_save = None
        self._layout = None
        self._layout_size = None
        self._fonts = {}

    # ── Public API ───────────────────────────────────────────────────────────

    def open(self, profile=None, world=None, on_save=None):
        """Open the editor. `world` enables the per-project opt-in toggle;
        `on_save` is called after a successful save (e.g. to persist the
        project-level flag)."""
        if profile is not None:
            self.profile = profile.copy()
        else:
            self.profile = self.profile.copy()
        self.world = world
        self.on_save = on_save
        self.project_enabled = (getattr(world, "use_player_avatar", None) is not False
                                if world is not None else False)
        self.visible = True
        self.name_focus = False
        self.saved = False

    def close(self):
        self.visible = False
        self.name_focus = False

    def draw(self, surface):
        if not self.visible:
            return
        layout = self._get_layout(surface)
        sw, sh = surface.get_size()

        # Dim everything behind the modal.
        shade = pygame.Surface((sw, sh), pygame.SRCALPHA)
        shade.fill((0, 0, 0, 185))
        surface.blit(shade, (0, 0))

        box = layout["box"]
        shadow = box.inflate(12, 12)
        shadow_surf = pygame.Surface(shadow.size, pygame.SRCALPHA)
        pygame.draw.rect(shadow_surf, (0, 0, 0, 90), shadow_surf.get_rect(),
                         border_radius=18)
        surface.blit(shadow_surf, shadow.topleft)
        pygame.draw.rect(surface, PANEL, box, border_radius=14)
        pygame.draw.rect(surface, BORDER, box, 2, border_radius=14)

        self._draw_header(surface, box)
        self._draw_previews(surface, layout)
        self._draw_name(surface, layout)
        self._draw_colors(surface, layout)
        self._draw_styles(surface, layout)
        self._draw_project_toggle(surface, layout)
        self._draw_buttons(surface, layout)

    def handle_event(self, event):
        if not self.visible:
            return False
        surface = pygame.display.get_surface()
        if surface is None:
            return True
        layout = self._get_layout(surface)

        if event.type == pygame.KEYDOWN:
            if event.key == pygame.K_ESCAPE:
                self.close()
                return True
            if self.name_focus:
                if event.key in (pygame.K_RETURN, pygame.K_TAB):
                    self.name_focus = False
                elif event.key == pygame.K_BACKSPACE:
                    self.profile.name = self.profile.name[:-1]
                    self.saved = False
                elif (event.unicode and event.unicode.isprintable()
                      and len(self.profile.name) < 20):
                    self.profile.name += event.unicode
                    self.saved = False
                return True
            return True

        if event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
            pos = event.pos
            if not layout["box"].collidepoint(pos):
                self.close()
                return True

            if layout["name_box"].collidepoint(pos):
                self.name_focus = True
                return True
            self.name_focus = False

            for field, items in layout["swatches"].items():
                for r, color in items:
                    if r.collidepoint(pos):
                        setattr(self.profile, field, color)
                        self.saved = False
                        return True

            for field, (left, right, options) in layout["styles"].items():
                if left.collidepoint(pos) or right.collidepoint(pos):
                    current = getattr(self.profile, field)
                    idx = options.index(current) if current in options else 0
                    step = -1 if left.collidepoint(pos) else 1
                    setattr(self.profile, field, options[(idx + step) % len(options)])
                    self.saved = False
                    return True

            if (layout["project_check"] is not None
                    and layout["project_check"].collidepoint(pos)):
                self.project_enabled = not self.project_enabled
                self.saved = False
                return True

            for action, r in layout["buttons"].items():
                if r.collidepoint(pos):
                    self._run_action(action)
                    return True
            return True

        # Swallow wheel/motion while the modal is open so the viewport
        # underneath doesn't pan or zoom.
        return True

    # ── Actions ──────────────────────────────────────────────────────────────

    def _run_action(self, action):
        if action == "random":
            self.profile.randomize()
            self.saved = False
        elif action == "reset":
            self.profile.reset()
            self.saved = False
        elif action == "save":
            name = (self.profile.name or "").strip()
            self.profile.name = name[:20] or "Player"
            self.saved = save_avatar(self.profile)
            if self.world is not None:
                self.world.use_player_avatar = bool(self.project_enabled)
            if callable(self.on_save):
                self.on_save()
            self.name_focus = False
        elif action == "close":
            self.close()

    # ── Layout ───────────────────────────────────────────────────────────────

    def _font(self, size, bold=False):
        key = (int(size), bool(bold))
        font = self._fonts.get(key)
        if font is None:
            font = pygame.font.SysFont("Segoe UI", int(size), bold=bold)
            self._fonts[key] = font
        return font

    def _get_layout(self, surface):
        size = surface.get_size()
        if self._layout is None or self._layout_size != size:
            self._layout = self._compute_layout(*size)
            self._layout_size = size
        return self._layout

    def _compute_layout(self, sw, sh):
        bw = min(680, max(520, sw - 40))
        bh = min(560, max(500, sh - 40))
        box = pygame.Rect((sw - bw) // 2, (sh - bh) // 2, bw, bh)
        pad = 22

        # Four direction previews across the top.
        view_w, view_h, gap = 92, 148, 18
        total = 4 * view_w + 3 * gap
        start = box.centerx - total // 2
        views = []
        for i, direction in enumerate(DIRECTIONS):
            views.append((pygame.Rect(start + i * (view_w + gap), box.y + 70,
                                      view_w, view_h), direction))

        name_y = box.y + 246
        name_box = pygame.Rect(box.x + pad + 64, name_y,
                               box.width - 2 * pad - 64, 30)

        col_w = (box.width - 2 * pad - 18) // 2
        left_x = box.x + pad
        right_x = left_x + col_w + 18
        opt_y = box.y + 296
        row_h = 34
        swatch = 20
        swatch_gap = 4

        swatches = {}
        for i, (_label, field, options) in enumerate(COLOR_ROWS):
            y = opt_y + i * row_h + 5
            x = left_x + 84
            items = []
            for color in options:
                items.append((pygame.Rect(x, y, swatch, swatch), color))
                x += swatch + swatch_gap
            swatches[field] = items

        styles = {}
        for i, (_label, field, options) in enumerate(STYLE_ROWS):
            y = opt_y + i * row_h + 2
            left = pygame.Rect(right_x + 84, y, 24, 24)
            right = pygame.Rect(right_x + col_w - 26, y, 24, 24)
            styles[field] = (left, right, options)

        project_y = box.y + 444
        project_check = None
        if self.world is not None:
            project_check = pygame.Rect(left_x, project_y, 20, 20)

        by = box.bottom - 44
        buttons = {
            "random": pygame.Rect(left_x, by, 100, 30),
            "reset": pygame.Rect(left_x + 108, by, 82, 30),
            "save": pygame.Rect(box.right - pad - 190, by, 90, 30),
            "close": pygame.Rect(box.right - pad - 92, by, 92, 30),
        }

        return {
            "box": box,
            "views": views,
            "name_box": name_box,
            "swatches": swatches,
            "styles": styles,
            "project_check": project_check,
            "project_y": project_y,
            "buttons": buttons,
        }

    # ── Drawing helpers ──────────────────────────────────────────────────────

    def _draw_header(self, surface, box):
        surface.blit(self._font(24, True).render("My Avatar", True, TEXT_WHITE),
                     (box.x + 22, box.y + 14))
        surface.blit(self._font(13).render(
            "Saved for you — used by any game that supports player avatars.",
            True, TEXT_DIM), (box.x + 22, box.y + 45))
        pygame.draw.line(surface, BORDER, (box.x + 22, box.y + 62),
                         (box.right - 22, box.y + 62))

    def _draw_previews(self, surface, layout):
        label = self._font(11, True)
        for rect, direction in layout["views"]:
            pygame.draw.rect(surface, PANEL_DARK, rect, border_radius=8)
            pygame.draw.rect(surface, BORDER, rect, 1, border_radius=8)
            inner = rect.inflate(-14, -12)
            render_avatar(surface, self.profile, inner, direction=direction)
            caption = label.render(direction.title(), True, TEXT_DIM)
            surface.blit(caption, (rect.centerx - caption.get_width() // 2,
                                   rect.bottom + 4))

    def _draw_name(self, surface, layout):
        box = layout["box"]
        name_box = layout["name_box"]
        surface.blit(self._font(13, True).render("Name", True, TEXT),
                     (box.x + 22, name_box.y + 7))
        pygame.draw.rect(surface, PANEL_DARK, name_box, border_radius=5)
        pygame.draw.rect(surface, ACCENT if self.name_focus else BORDER,
                         name_box, 1, border_radius=5)
        text = self.profile.name or ""
        label = self._font(14).render(text, True, TEXT_WHITE)
        surface.blit(label, (name_box.x + 9, name_box.y + 7))
        if self.name_focus and (pygame.time.get_ticks() // 500) % 2 == 0:
            caret_x = name_box.x + 9 + label.get_width() + 1
            pygame.draw.line(surface, TEXT_WHITE,
                             (caret_x, name_box.y + 6),
                             (caret_x, name_box.bottom - 6), 1)

    def _draw_colors(self, surface, layout):
        label = self._font(13)
        for i, (caption, field, _options) in enumerate(COLOR_ROWS):
            y = layout["box"].y + 296 + i * 34
            surface.blit(label.render(caption, True, TEXT),
                         (layout["box"].x + 22, y + 6))
            for rect, color in layout["swatches"][field]:
                pygame.draw.rect(surface, color, rect, border_radius=4)
                selected = tuple(getattr(self.profile, field)) == tuple(color)
                pygame.draw.rect(surface, TEXT_WHITE if selected else BORDER,
                                 rect, 2 if selected else 1, border_radius=4)

    def _draw_styles(self, surface, layout):
        label = self._font(13)
        value_font = self._font(12, True)
        box = layout["box"]
        col_w = (box.width - 2 * 22 - 18) // 2
        right_x = box.x + 22 + col_w + 18
        for i, (caption, field, _options) in enumerate(STYLE_ROWS):
            y = box.y + 296 + i * 34
            surface.blit(label.render(caption, True, TEXT), (right_x, y + 6))
            left, right, _ = layout["styles"][field]
            self._arrow_button(surface, left, "‹")
            self._arrow_button(surface, right, "›")
            value = str(getattr(self.profile, field))
            value_rect = pygame.Rect(left.right + 4, left.y,
                                     right.left - left.right - 8, left.height)
            pygame.draw.rect(surface, PANEL_DARK, value_rect, border_radius=4)
            pygame.draw.rect(surface, BORDER, value_rect, 1, border_radius=4)
            txt = value_font.render(value, True, TEXT_WHITE)
            surface.blit(txt, (value_rect.centerx - txt.get_width() // 2,
                               value_rect.centery - txt.get_height() // 2))

    def _arrow_button(self, surface, rect, glyph):
        mx, my = pygame.mouse.get_pos()
        hover = rect.collidepoint(mx, my)
        pygame.draw.rect(surface, BTN_HOVER if hover else BTN, rect, border_radius=4)
        pygame.draw.rect(surface, BORDER, rect, 1, border_radius=4)
        txt = self._font(15, True).render(glyph, True, TEXT_WHITE)
        surface.blit(txt, (rect.centerx - txt.get_width() // 2,
                           rect.centery - txt.get_height() // 2))

    def _draw_project_toggle(self, surface, layout):
        y = layout["project_y"]
        if layout["project_check"] is None:
            note = self._font(12).render(
                "Open this from the Studio to choose whether a project uses it.",
                True, TEXT_DIM)
            surface.blit(note, (layout["box"].x + 22, y + 3))
            return
        check = layout["project_check"]
        pygame.draw.rect(surface, PANEL_DARK, check, border_radius=4)
        pygame.draw.rect(surface, ACCENT if self.project_enabled else BORDER,
                         check, 1, border_radius=4)
        if self.project_enabled:
            pygame.draw.line(surface, GREEN, (check.x + 4, check.centery),
                             (check.centerx - 1, check.bottom - 5), 2)
            pygame.draw.line(surface, GREEN, (check.centerx - 1, check.bottom - 5),
                             (check.right - 4, check.y + 5), 2)
        label = self._font(13).render(
            "Use my avatar in this project", True, TEXT)
        surface.blit(label, (check.right + 8, check.y + 1))
        hint = self._font(11).render("(saved with the project)", True, TEXT_DIM)
        surface.blit(hint, (check.right + 8, check.y + 19))

    def _draw_buttons(self, surface, layout):
        mx, my = pygame.mouse.get_pos()
        labels = {"random": "Randomize", "reset": "Reset",
                  "save": "Save", "close": "Close"}
        for action, rect in layout["buttons"].items():
            hover = rect.collidepoint(mx, my)
            if action == "save":
                color = ACCENT_DARK if hover else (0, 95, 170)
            else:
                color = BTN_HOVER if hover else BTN
            pygame.draw.rect(surface, color, rect, border_radius=5)
            pygame.draw.rect(surface, BORDER, rect, 1, border_radius=5)
            txt = self._font(13, True).render(labels[action], True, TEXT_WHITE)
            surface.blit(txt, (rect.centerx - txt.get_width() // 2,
                               rect.centery - txt.get_height() // 2))
        if self.saved:
            msg = self._font(12, True).render(
                "Saved — your next game will use this avatar.", True, GREEN)
            surface.blit(msg, (layout["box"].x + 22,
                               layout["buttons"]["random"].y - 20))
