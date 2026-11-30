"""
prefab_ui.py — Prefab Browser panel (F9).

A non-modal floating panel (stays open alongside the viewport, unlike
the full-screen modal editors) listing every saved prefab. Drag a card
onto the viewport to place a new instance there, or click "Place" to
drop one at the view center. Each card also has quick actions:
  🔄 Update   — re-apply the prefab's current template to every placed
                instance (see prefab_manager.PrefabManager.update_instances)
  ✏  Rename  — rename the prefab file (click the name a second time
                while it's already selected, same pattern as layer/
                terrain rename elsewhere in the engine)
  ✕  Delete   — remove the prefab file (placed instances are untouched,
                just no longer linked to anything on disk)
"""

import pygame

from ui import InputField, PANEL_DARK, BORDER, TEXT, TEXT_DIM, TEXT_WHITE, \
    ACCENT, BTN, BTN_HOVER, SCROLLBAR


class PrefabBrowserPanel:
    ROW_H = 44

    def __init__(self):
        self.visible = False
        self.rect = pygame.Rect(0, 0, 250, 260)
        self.font = None
        self.small_font = None
        self.scroll_y = 0
        self._rename_target = None
        self._rename_field = InputField((0, 0, 10, 10), "")
        self._rects = {}
        self._dragging_from = None   # card name mouse went down on, armed for drag

    def position(self, viewport_rect):
        """Anchor as a floating panel over the bottom-left of the
        viewport. Called once per frame before draw()/handle_event()."""
        h = min(300, max(140, viewport_rect.height - 40))
        self.rect = pygame.Rect(viewport_rect.x + 10, viewport_rect.bottom - h - 10, 250, h)

    def is_text_editing(self):
        return self.visible and self._rename_field.focused

    # ── Draw ─────────────────────────────────────────────────────────────────

    def draw(self, surface, prefab_manager):
        if not self.visible:
            return
        if not self.font:
            self.font = pygame.font.SysFont("Segoe UI", 12)
            self.small_font = pygame.font.SysFont("Segoe UI", 11)

        rect = self.rect
        self._rects = {}
        mx, my = pygame.mouse.get_pos()

        shadow = pygame.Surface((rect.width + 6, rect.height + 6), pygame.SRCALPHA)
        shadow.fill((0, 0, 0, 90))
        surface.blit(shadow, (rect.x + 3, rect.y + 4))
        pygame.draw.rect(surface, (24, 24, 30), rect, border_radius=6)
        pygame.draw.rect(surface, (150, 110, 255), rect, 2, border_radius=6)

        header = pygame.Rect(rect.x, rect.y, rect.width, 26)
        pygame.draw.rect(surface, (35, 30, 48), header,
                         border_top_left_radius=6, border_top_right_radius=6)
        names = prefab_manager.list_prefabs()
        title = self.font.render(f"🧩 Prefabs ({len(names)})", True, (210, 190, 255))
        surface.blit(title, (rect.x + 8, header.centery - title.get_height() // 2))

        close_r = pygame.Rect(rect.right - 24, rect.y + 3, 20, 20)
        pygame.draw.rect(surface, (180, 60, 60) if close_r.collidepoint(mx, my) else (80, 40, 40),
                         close_r, border_radius=3)
        xl = self.font.render("✕", True, TEXT_WHITE)
        surface.blit(xl, (close_r.centerx - xl.get_width() // 2, close_r.centery - xl.get_height() // 2))
        self._rects["close"] = close_r

        list_r = pygame.Rect(rect.x, header.bottom, rect.width, rect.height - header.height - 22)
        old_clip = surface.get_clip()
        surface.set_clip(list_r)

        self._rects["cards"] = {}
        self._rects["update"] = {}
        self._rects["rename"] = {}
        self._rects["delete"] = {}
        self._rects["place"] = {}

        if not names:
            hint = self.small_font.render("No prefabs yet — right-click an", True, TEXT_DIM)
            hint2 = self.small_font.render("object in the viewport and choose", True, TEXT_DIM)
            hint3 = self.small_font.render("'Save as Prefab'.", True, TEXT_DIM)
            surface.blit(hint, (list_r.x + 8, list_r.y + 8))
            surface.blit(hint2, (list_r.x + 8, list_r.y + 22))
            surface.blit(hint3, (list_r.x + 8, list_r.y + 36))

        for i, name in enumerate(names):
            ry = list_r.y + i * self.ROW_H - self.scroll_y
            if ry + self.ROW_H < list_r.y or ry > list_r.bottom:
                continue
            card_r = pygame.Rect(list_r.x + 4, ry + 2, list_r.width - 8, self.ROW_H - 4)
            hovered = card_r.collidepoint(mx, my)
            pygame.draw.rect(surface, (46, 40, 66) if hovered else (32, 30, 42), card_r, border_radius=4)
            pygame.draw.rect(surface, (90, 70, 130), card_r, 1, border_radius=4)

            if self._rename_target == name:
                self._rename_field.rect = pygame.Rect(card_r.x + 6, card_r.y + 3, card_r.width - 90, 18)
                self._rename_field.draw(surface, self.small_font)
            else:
                nl = self.font.render(name, True, TEXT_WHITE if hovered else TEXT)
                old2 = surface.get_clip()
                surface.set_clip(pygame.Rect(card_r.x + 6, card_r.y, card_r.width - 90, card_r.height))
                surface.blit(nl, (card_r.x + 6, card_r.y + 3))
                surface.set_clip(old2)
                hint = self.small_font.render("drag onto viewport, or click Place", True, TEXT_DIM)
                surface.blit(hint, (card_r.x + 6, card_r.y + 20))

            bx = card_r.right - 22
            for key, sym, col in (("delete", "✕", (255, 140, 140)),
                                  ("rename", "✏", (200, 200, 255)),
                                  ("update", "🔄", (150, 255, 170))):
                br = pygame.Rect(bx, card_r.y + 3, 18, 18)
                bh = br.collidepoint(mx, my)
                pygame.draw.rect(surface, (60, 60, 80) if bh else (40, 40, 55), br, border_radius=3)
                s = self.small_font.render(sym, True, col)
                surface.blit(s, (br.centerx - s.get_width() // 2, br.centery - s.get_height() // 2))
                self._rects[key][name] = br
                bx -= 22

            place_r = pygame.Rect(card_r.right - 90, card_r.bottom - 18, 68, 16)
            ph = place_r.collidepoint(mx, my)
            pygame.draw.rect(surface, (40, 90, 60) if ph else (30, 60, 42), place_r, border_radius=3)
            pl = self.small_font.render("+ Place", True, (150, 255, 170))
            surface.blit(pl, (place_r.centerx - pl.get_width() // 2, place_r.centery - pl.get_height() // 2))
            self._rects["place"][name] = place_r

            self._rects["cards"][name] = card_r

        surface.set_clip(old_clip)

        total_h = len(names) * self.ROW_H
        if total_h > list_r.height:
            bar_h = max(16, int(list_r.height * list_r.height / total_h))
            max_s = total_h - list_r.height
            bar_y = list_r.y + int(self.scroll_y / max(1, max_s) * (list_r.height - bar_h))
            pygame.draw.rect(surface, SCROLLBAR, (rect.right - 6, bar_y, 4, bar_h), border_radius=2)

        foot = self.small_font.render("F9 to toggle this panel", True, (100, 90, 130))
        surface.blit(foot, (rect.x + 8, rect.bottom - 16))

    # ── Events ───────────────────────────────────────────────────────────────

    def handle_event(self, event, prefab_manager):
        """Returns one of:
          None
          "close"
          ("start_drag", name)
          ("place", name)
          ("update", name)
          ("delete", name)
        Rename is handled internally (needs no engine action)."""
        if not self.visible:
            return None

        if self._rename_target is not None:
            if event.type in (pygame.MOUSEBUTTONDOWN, pygame.KEYDOWN):
                was_focused = self._rename_field.focused
                targets_field = (event.type == pygame.MOUSEBUTTONDOWN and
                                 self._rename_field.rect.collidepoint(event.pos))
                if was_focused or targets_field:
                    self._rename_field.handle_event(event)
                    if was_focused and not self._rename_field.focused:
                        self._commit_rename(prefab_manager)
                    if self._rename_field.focused:
                        return None
                else:
                    self._commit_rename(prefab_manager)

        if event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
            mx, my = event.pos
            if not self.rect.collidepoint(mx, my):
                return None

            if self._rects.get("close") and self._rects["close"].collidepoint(mx, my):
                self.visible = False
                return "close"

            for name, r in self._rects.get("delete", {}).items():
                if r.collidepoint(mx, my):
                    return ("delete", name)
            for name, r in self._rects.get("update", {}).items():
                if r.collidepoint(mx, my):
                    return ("update", name)
            for name, r in self._rects.get("rename", {}).items():
                if r.collidepoint(mx, my):
                    self._rename_target = name
                    self._rename_field.value = name
                    self._rename_field.cursor_pos = len(name)
                    self._rename_field.focused = True
                    return None
            for name, r in self._rects.get("place", {}).items():
                if r.collidepoint(mx, my):
                    return ("place", name)
            for name, r in self._rects.get("cards", {}).items():
                if r.collidepoint(mx, my):
                    self._dragging_from = name
                    return ("start_drag", name)
            return None

        if event.type in (pygame.MOUSEBUTTONDOWN, pygame.MOUSEBUTTONUP) and event.button in (4, 5):
            if self.rect.collidepoint(event.pos):
                names = prefab_manager.list_prefabs()
                total_h = len(names) * self.ROW_H
                list_h = self.rect.height - 48
                max_s = max(0, total_h - list_h)
                if event.button == 4:
                    self.scroll_y = max(0, self.scroll_y - self.ROW_H)
                else:
                    self.scroll_y = min(max_s, self.scroll_y + self.ROW_H)
                return None

        return None

    def _commit_rename(self, prefab_manager):
        if self._rename_target is not None:
            new_name = self._rename_field.value.strip()
            if new_name and new_name != self._rename_target:
                prefab_manager.rename_prefab(self._rename_target, new_name)
        self._rename_target = None
        self._rename_field.focused = False
