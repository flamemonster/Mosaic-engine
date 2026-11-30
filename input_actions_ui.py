"""
input_actions_ui.py — Input Actions editor (F10).

Full-screen modal (same pattern as the Script/Animation/Tilemap editors)
for managing input_actions.InputActionMap: profiles, actions, and their
bindings. "Listen" mode captures the very next key press, mouse click, or
gamepad button press as a new binding — no manual typing needed.

Axis bindings (analog sticks/triggers used as a directional action, e.g.
"move_right" on the left stick) don't have a discrete "press" event to
capture, so they're added via a small inline picker instead (choose axis
number + direction, then Add).
"""

import pygame

from ui import InputField, PANEL_DARK, BORDER, TEXT, TEXT_DIM, TEXT_WHITE, \
    ACCENT, BTN, BTN_HOVER, SCROLLBAR
from input_actions import InputActionMap


class InputActionsPanel:

    def __init__(self):
        self.visible = False
        self.action_map = None   # InputActionMap, injected via open()
        self._on_change = None
        self.font = None
        self.small_font = None
        self._rect = None

        self.selected_action = None
        self._listening = False       # True while capturing the next physical input
        self._axis_picker_open = False
        self._axis_num = 0
        self._axis_dir = 1

        self._action_scroll = 0
        self._binding_scroll = 0

        self._renaming_action = None
        self._action_rename_field = InputField((0, 0, 10, 10), "")
        self._renaming_profile = None
        self._profile_rename_field = InputField((0, 0, 10, 10), "")
        self._new_action_field = InputField((0, 0, 10, 10), "")
        self._adding_action = False

        self._rects = {}

    # ── Open / close ─────────────────────────────────────────────────────────

    def open(self, action_map, on_change=None):
        self.action_map = action_map
        self._on_change = on_change
        self.visible = True
        actions = action_map.list_actions()
        self.selected_action = actions[0] if actions else None
        self._listening = False
        self._axis_picker_open = False
        self._adding_action = False
        self._renaming_action = None
        self._renaming_profile = None

    def close(self):
        self.visible = False
        self._listening = False
        self._action_rename_field.focused = False
        self._profile_rename_field.focused = False
        self._new_action_field.focused = False
        if self.action_map is not None:
            self.action_map.save()
            if self._on_change:
                self._on_change(self.action_map)

    def is_text_editing(self):
        return self.visible and (self._action_rename_field.focused or
                                  self._profile_rename_field.focused or
                                  self._new_action_field.focused)

    # ── Draw ─────────────────────────────────────────────────────────────────

    def draw(self, surface):
        if not self.visible or not self.action_map:
            return
        if not self.font:
            self.font = pygame.font.SysFont("Segoe UI", 13)
            self.small_font = pygame.font.SysFont("Segoe UI", 11)

        sw, sh = surface.get_size()
        pad = 60
        rect = pygame.Rect(pad, pad, sw - pad * 2, sh - pad * 2)
        self._rect = rect
        mx, my = pygame.mouse.get_pos()
        self._rects = {}

        ov = pygame.Surface((sw, sh), pygame.SRCALPHA)
        ov.fill((0, 0, 0, 190))
        surface.blit(ov, (0, 0))
        pygame.draw.rect(surface, (24, 24, 30), rect, border_radius=6)
        pygame.draw.rect(surface, ACCENT, rect, 2, border_radius=6)

        # Title bar
        tb = pygame.Rect(rect.x, rect.y, rect.width, 32)
        pygame.draw.rect(surface, (35, 35, 50), tb,
                         border_top_left_radius=6, border_top_right_radius=6)
        title = self.font.render("  🎮 Input Actions  |  Esc to close (auto-saves)", True, TEXT_DIM)
        surface.blit(title, (rect.x + 6, tb.centery - title.get_height() // 2))
        close_r = pygame.Rect(rect.right - 30, rect.y + 6, 20, 20)
        pygame.draw.rect(surface, (180, 60, 60) if close_r.collidepoint(mx, my) else (80, 40, 40),
                         close_r, border_radius=3)
        xl = self.font.render("✕", True, TEXT_WHITE)
        surface.blit(xl, (close_r.centerx - xl.get_width() // 2, close_r.centery - xl.get_height() // 2))
        self._rects["close"] = close_r

        # Profile row
        py = tb.bottom + 6
        self._draw_profile_row(surface, rect, py, mx, my)

        body_y = py + 28
        body = pygame.Rect(rect.x + 6, body_y, rect.width - 12, rect.bottom - body_y - 6)
        left_w = 260
        left = pygame.Rect(body.x, body.y, left_w, body.height)
        right = pygame.Rect(left.right + 8, body.y, body.width - left_w - 8, body.height)

        self._draw_action_list(surface, left, mx, my)
        self._draw_binding_panel(surface, right, mx, my)

    def _draw_profile_row(self, surface, rect, y, mx, my):
        lbl = self.small_font.render("Profile:", True, TEXT_DIM)
        surface.blit(lbl, (rect.x + 8, y + 4))
        x = rect.x + 60
        self._rects["profile_items"] = {}
        for name in self.action_map.profiles.keys():
            active = (name == self.action_map.active_profile)
            if self._renaming_profile == name:
                self._profile_rename_field.rect = pygame.Rect(x, y, 110, 20)
                self._profile_rename_field.draw(surface, self.small_font)
                x += 116
                continue
            w = self.font.size(name)[0] + 16
            r = pygame.Rect(x, y, w, 20)
            bg = ACCENT if active else ((60, 60, 80) if r.collidepoint(mx, my) else (40, 40, 55))
            pygame.draw.rect(surface, bg, r, border_radius=4)
            nl = self.small_font.render(name, True, TEXT_WHITE if active else TEXT)
            surface.blit(nl, (r.centerx - nl.get_width() // 2, r.centery - nl.get_height() // 2))
            self._rects["profile_items"][name] = r
            x += w + 4

        add_r = pygame.Rect(x, y, 60, 20)
        pygame.draw.rect(surface, (28, 55, 32) if not add_r.collidepoint(mx, my) else (44, 84, 48),
                         add_r, border_radius=4)
        al = self.small_font.render("+ New", True, (150, 220, 160))
        surface.blit(al, (add_r.centerx - al.get_width() // 2, add_r.centery - al.get_height() // 2))
        self._rects["add_profile"] = add_r
        x += 64

        if len(self.action_map.profiles) > 1:
            del_r = pygame.Rect(x, y, 60, 20)
            pygame.draw.rect(surface, (80, 30, 30) if not del_r.collidepoint(mx, my) else (110, 40, 40),
                             del_r, border_radius=4)
            dl = self.small_font.render("✕ Del", True, (255, 150, 150))
            surface.blit(dl, (del_r.centerx - dl.get_width() // 2, del_r.centery - dl.get_height() // 2))
            self._rects["del_profile"] = del_r

    def _draw_action_list(self, surface, rect, mx, my):
        pygame.draw.rect(surface, PANEL_DARK, rect)
        pygame.draw.rect(surface, BORDER, rect, 1)
        hdr = pygame.Rect(rect.x, rect.y, rect.width, 24)
        pygame.draw.rect(surface, (30, 30, 40), hdr)
        hl = self.small_font.render(f"Actions ({len(self.action_map.list_actions())})", True, (150, 170, 220))
        surface.blit(hl, (rect.x + 6, hdr.centery - hl.get_height() // 2))

        add_r = pygame.Rect(rect.right - 50, hdr.y + 2, 44, 20)
        pygame.draw.rect(surface, (28, 55, 32) if not add_r.collidepoint(mx, my) else (44, 84, 48),
                         add_r, border_radius=3)
        al = self.small_font.render("+ Add", True, (150, 220, 160))
        surface.blit(al, (add_r.centerx - al.get_width() // 2, add_r.centery - al.get_height() // 2))
        self._rects["add_action"] = add_r

        list_r = pygame.Rect(rect.x, hdr.bottom, rect.width, rect.height - hdr.height)
        y = list_r.y + 2

        if self._adding_action:
            self._new_action_field.rect = pygame.Rect(list_r.x + 4, y, list_r.width - 8, 22)
            self._new_action_field.draw(surface, self.font)
            self._rects["new_action_field"] = self._new_action_field.rect
            y += 26

        old_clip = surface.get_clip()
        surface.set_clip(pygame.Rect(list_r.x, y, list_r.width, list_r.bottom - y))
        self._rects["action_rows"] = {}
        self._rects["action_del"] = {}
        for name in self.action_map.list_actions():
            ry = y - self._action_scroll
            row_r = pygame.Rect(list_r.x + 2, ry, list_r.width - 4, 24)
            active = (name == self.selected_action)
            bg = (40, 60, 90) if active else (BTN_HOVER if row_r.collidepoint(mx, my) else (28, 28, 34))
            pygame.draw.rect(surface, bg, row_r, border_radius=3)

            if self._renaming_action == name:
                self._action_rename_field.rect = pygame.Rect(row_r.x + 6, row_r.y + 2, row_r.width - 30, 20)
                self._action_rename_field.draw(surface, self.small_font)
            else:
                n_bindings = len(self.action_map.bindings_for(name))
                nl = self.font.render(name, True, TEXT_WHITE if active else TEXT)
                surface.blit(nl, (row_r.x + 6, row_r.centery - nl.get_height() // 2))
                cl = self.small_font.render(f"{n_bindings}", True, (120, 160, 220))
                surface.blit(cl, (row_r.right - 34, row_r.centery - cl.get_height() // 2))

            del_r = pygame.Rect(row_r.right - 18, row_r.y + 3, 16, 18)
            pygame.draw.rect(surface, (110, 40, 40) if del_r.collidepoint(mx, my) else (60, 30, 30),
                             del_r, border_radius=2)
            xs = self.small_font.render("✕", True, (255, 140, 140))
            surface.blit(xs, (del_r.centerx - xs.get_width() // 2, del_r.centery - xs.get_height() // 2))

            self._rects["action_rows"][name] = row_r
            self._rects["action_del"][name] = del_r
            y += 26
        surface.set_clip(old_clip)

    def _draw_binding_panel(self, surface, rect, mx, my):
        pygame.draw.rect(surface, PANEL_DARK, rect)
        pygame.draw.rect(surface, BORDER, rect, 1)

        if not self.selected_action:
            msg = self.font.render("Select or add an action on the left.", True, TEXT_DIM)
            surface.blit(msg, (rect.x + 10, rect.y + 10))
            return

        hdr = pygame.Rect(rect.x, rect.y, rect.width, 28)
        pygame.draw.rect(surface, (30, 30, 40), hdr)
        hl = self.font.render(f"⌨ {self.selected_action}", True, (200, 220, 255))
        surface.blit(hl, (rect.x + 8, hdr.centery - hl.get_height() // 2))

        y = hdr.bottom + 8

        if self._listening:
            listen_r = pygame.Rect(rect.x + 8, y, rect.width - 16, 34)
            pygame.draw.rect(surface, (90, 60, 20), listen_r, border_radius=5)
            pygame.draw.rect(surface, (255, 200, 80), listen_r, 2, border_radius=5)
            ll = self.font.render("Press any key, mouse button, or gamepad button…  (Esc cancels)",
                                  True, (255, 220, 140))
            surface.blit(ll, (listen_r.centerx - ll.get_width() // 2, listen_r.centery - ll.get_height() // 2))
            y += 42
        else:
            btn_r = pygame.Rect(rect.x + 8, y, 150, 26)
            pygame.draw.rect(surface, (30, 90, 30) if not btn_r.collidepoint(mx, my) else (50, 130, 50),
                             btn_r, border_radius=4)
            bl = self.small_font.render("+ Add Binding…", True, (150, 255, 150))
            surface.blit(bl, (btn_r.centerx - bl.get_width() // 2, btn_r.centery - bl.get_height() // 2))
            self._rects["add_binding"] = btn_r

            axis_r = pygame.Rect(rect.x + 164, y, 150, 26)
            pygame.draw.rect(surface, (30, 60, 90) if not axis_r.collidepoint(mx, my) else (50, 90, 130),
                             axis_r, border_radius=4)
            axl = self.small_font.render("+ Add Axis Binding", True, (150, 200, 255))
            surface.blit(axl, (axis_r.centerx - axl.get_width() // 2, axis_r.centery - axl.get_height() // 2))
            self._rects["add_axis_binding"] = axis_r
            y += 32

            if self._axis_picker_open:
                y = self._draw_axis_picker(surface, rect, y, mx, my)

        pygame.draw.line(surface, BORDER, (rect.x + 4, y), (rect.right - 4, y))
        y += 8

        self._rects["binding_del"] = {}
        bindings = self.action_map.bindings_for(self.selected_action)
        for i, b in enumerate(bindings):
            row_r = pygame.Rect(rect.x + 8, y, rect.width - 16, 26)
            pygame.draw.rect(surface, (32, 32, 42), row_r, border_radius=3)
            icon = {"key": "⌨", "mouse_button": "🖱", "gamepad_button": "🎮", "gamepad_axis": "🎮"}.get(b.get("type"), "?")
            label = self.font.render(f"{icon}  {InputActionMap.describe_binding(b)}", True, TEXT)
            surface.blit(label, (row_r.x + 8, row_r.centery - label.get_height() // 2))
            del_r = pygame.Rect(row_r.right - 22, row_r.y + 3, 18, 20)
            pygame.draw.rect(surface, (110, 40, 40) if del_r.collidepoint(mx, my) else (60, 30, 30),
                             del_r, border_radius=2)
            xs = self.small_font.render("✕", True, (255, 140, 140))
            surface.blit(xs, (del_r.centerx - xs.get_width() // 2, del_r.centery - xs.get_height() // 2))
            self._rects["binding_del"][i] = del_r
            y += 30

        if not bindings:
            hint = self.small_font.render("No bindings yet — this action never fires.", True, TEXT_DIM)
            surface.blit(hint, (rect.x + 8, y))

    def _draw_axis_picker(self, surface, rect, y, mx, my):
        box = pygame.Rect(rect.x + 8, y, rect.width - 16, 30)
        pygame.draw.rect(surface, (26, 30, 40), box, border_radius=4)
        pygame.draw.rect(surface, (70, 90, 130), box, 1, border_radius=4)

        lbl = self.small_font.render("Axis:", True, TEXT_DIM)
        surface.blit(lbl, (box.x + 6, box.centery - lbl.get_height() // 2))
        minus_r = pygame.Rect(box.x + 44, box.y + 4, 20, 22)
        plus_r = pygame.Rect(box.x + 90, box.y + 4, 20, 22)
        for r2, sym in ((minus_r, "–"), (plus_r, "+")):
            pygame.draw.rect(surface, BTN_HOVER if r2.collidepoint(mx, my) else BTN, r2, border_radius=3)
            s = self.font.render(sym, True, TEXT)
            surface.blit(s, (r2.centerx - s.get_width() // 2, r2.centery - s.get_height() // 2))
        num_l = self.font.render(str(self._axis_num), True, TEXT_WHITE)
        surface.blit(num_l, (box.x + 68, box.centery - num_l.get_height() // 2))
        self._rects["axis_num_minus"] = minus_r
        self._rects["axis_num_plus"] = plus_r

        dir_r = pygame.Rect(box.x + 118, box.y + 4, 60, 22)
        pygame.draw.rect(surface, BTN_HOVER if dir_r.collidepoint(mx, my) else BTN, dir_r, border_radius=3)
        dl = self.small_font.render("+" if self._axis_dir > 0 else "-", True, TEXT)
        surface.blit(dl, (dir_r.centerx - dl.get_width() // 2, dir_r.centery - dl.get_height() // 2))
        self._rects["axis_dir_toggle"] = dir_r

        confirm_r = pygame.Rect(box.right - 66, box.y + 4, 60, 22)
        pygame.draw.rect(surface, (30, 90, 30) if not confirm_r.collidepoint(mx, my) else (50, 130, 50),
                         confirm_r, border_radius=3)
        cl = self.small_font.render("Add", True, (150, 255, 150))
        surface.blit(cl, (confirm_r.centerx - cl.get_width() // 2, confirm_r.centery - cl.get_height() // 2))
        self._rects["axis_confirm"] = confirm_r

        return y + 36

    # ── Events ───────────────────────────────────────────────────────────────

    def handle_event(self, event):
        if not self.visible or not self.action_map:
            return None

        # Listening mode intercepts the next physical input as a new binding.
        if self._listening:
            binding = None
            if event.type == pygame.KEYDOWN:
                if event.key == pygame.K_ESCAPE:
                    self._listening = False
                    return None
                binding = {"type": "key", "key": pygame.key.name(event.key)}
            elif event.type == pygame.MOUSEBUTTONDOWN:
                binding = {"type": "mouse_button", "button": event.button}
            elif event.type == pygame.JOYBUTTONDOWN:
                binding = {"type": "gamepad_button", "button": event.button, "index": event.joy}
            if binding and self.selected_action:
                self.action_map.add_binding(self.selected_action, binding)
                self._listening = False
            return None

        # Rename fields
        if self._renaming_action is not None:
            if event.type in (pygame.MOUSEBUTTONDOWN, pygame.KEYDOWN):
                was_focused = self._action_rename_field.focused
                targets = (event.type == pygame.MOUSEBUTTONDOWN and
                          self._action_rename_field.rect.collidepoint(event.pos))
                if was_focused or targets:
                    self._action_rename_field.handle_event(event)
                    if was_focused and not self._action_rename_field.focused:
                        self._commit_action_rename()
                    if self._action_rename_field.focused:
                        return None
                else:
                    self._commit_action_rename()
        if self._renaming_profile is not None:
            if event.type in (pygame.MOUSEBUTTONDOWN, pygame.KEYDOWN):
                was_focused = self._profile_rename_field.focused
                targets = (event.type == pygame.MOUSEBUTTONDOWN and
                          self._profile_rename_field.rect.collidepoint(event.pos))
                if was_focused or targets:
                    self._profile_rename_field.handle_event(event)
                    if was_focused and not self._profile_rename_field.focused:
                        self._commit_profile_rename()
                    if self._profile_rename_field.focused:
                        return None
                else:
                    self._commit_profile_rename()
        if self._adding_action:
            if event.type in (pygame.MOUSEBUTTONDOWN, pygame.KEYDOWN):
                targets = (event.type == pygame.MOUSEBUTTONDOWN and
                          self._new_action_field.rect.collidepoint(event.pos))
                was_focused = self._new_action_field.focused
                if was_focused or targets or event.type == pygame.KEYDOWN:
                    self._new_action_field.handle_event(event)
                    if event.type == pygame.KEYDOWN and event.key == pygame.K_RETURN:
                        self._commit_new_action()
                    elif was_focused and not self._new_action_field.focused:
                        self._commit_new_action()
                    return None

        if event.type == pygame.KEYDOWN and event.key == pygame.K_ESCAPE:
            self.close()
            return "close"

        if event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
            mx, my = event.pos
            if not self._rect or not self._rect.collidepoint(mx, my):
                return None

            if self._rects.get("close") and self._rects["close"].collidepoint(mx, my):
                self.close(); return "close"

            for pname, r in self._rects.get("profile_items", {}).items():
                if r.collidepoint(mx, my):
                    if pname == self.action_map.active_profile:
                        self._renaming_profile = pname
                        self._profile_rename_field.value = pname
                        self._profile_rename_field.cursor_pos = len(pname)
                        self._profile_rename_field.focused = True
                    self.action_map.set_active_profile(pname)
                    actions = self.action_map.list_actions()
                    self.selected_action = actions[0] if actions else None
                    return None
            if self._rects.get("add_profile") and self._rects["add_profile"].collidepoint(mx, my):
                n = 1
                while f"Profile {n}" in self.action_map.profiles:
                    n += 1
                self.action_map.add_profile(f"Profile {n}", copy_from=self.action_map.active_profile)
                return None
            if self._rects.get("del_profile") and self._rects["del_profile"].collidepoint(mx, my):
                self.action_map.remove_profile(self.action_map.active_profile)
                actions = self.action_map.list_actions()
                self.selected_action = actions[0] if actions else None
                return None

            if self._rects.get("add_action") and self._rects["add_action"].collidepoint(mx, my):
                self._adding_action = True
                self._new_action_field.value = ""
                self._new_action_field.cursor_pos = 0
                self._new_action_field.focused = True
                return None

            for name, r in self._rects.get("action_del", {}).items():
                if r.collidepoint(mx, my):
                    self.action_map.remove_action(name)
                    if self.selected_action == name:
                        actions = self.action_map.list_actions()
                        self.selected_action = actions[0] if actions else None
                    return None
            for name, r in self._rects.get("action_rows", {}).items():
                if r.collidepoint(mx, my):
                    if name == self.selected_action:
                        self._renaming_action = name
                        self._action_rename_field.value = name
                        self._action_rename_field.cursor_pos = len(name)
                        self._action_rename_field.focused = True
                    self.selected_action = name
                    self._axis_picker_open = False
                    return None

            if self._rects.get("add_binding") and self._rects["add_binding"].collidepoint(mx, my):
                self._listening = True
                self._axis_picker_open = False
                return None
            if self._rects.get("add_axis_binding") and self._rects["add_axis_binding"].collidepoint(mx, my):
                self._axis_picker_open = not self._axis_picker_open
                return None
            if self._rects.get("axis_num_minus") and self._rects["axis_num_minus"].collidepoint(mx, my):
                self._axis_num = max(0, self._axis_num - 1)
                return None
            if self._rects.get("axis_num_plus") and self._rects["axis_num_plus"].collidepoint(mx, my):
                self._axis_num = min(7, self._axis_num + 1)
                return None
            if self._rects.get("axis_dir_toggle") and self._rects["axis_dir_toggle"].collidepoint(mx, my):
                self._axis_dir = -self._axis_dir
                return None
            if self._rects.get("axis_confirm") and self._rects["axis_confirm"].collidepoint(mx, my):
                if self.selected_action:
                    self.action_map.add_binding(self.selected_action, {
                        "type": "gamepad_axis", "axis": self._axis_num,
                        "direction": self._axis_dir, "threshold": 0.5, "index": 0,
                    })
                self._axis_picker_open = False
                return None

            for i, r in self._rects.get("binding_del", {}).items():
                if r.collidepoint(mx, my):
                    self.action_map.remove_binding(self.selected_action, i)
                    return None

        if event.type == pygame.MOUSEBUTTONDOWN and event.button in (4, 5):
            if self._rect and self._rect.collidepoint(event.pos):
                self._action_scroll = max(0, self._action_scroll + (-24 if event.button == 4 else 24))
                return None

        return None

    def _commit_action_rename(self):
        if self._renaming_action is not None:
            new_name = self._action_rename_field.value.strip()
            if new_name and new_name != self._renaming_action:
                if self.action_map.rename_action(self._renaming_action, new_name):
                    if self.selected_action == self._renaming_action:
                        self.selected_action = new_name
        self._renaming_action = None
        self._action_rename_field.focused = False

    def _commit_profile_rename(self):
        if self._renaming_profile is not None:
            new_name = self._profile_rename_field.value.strip()
            if new_name and new_name != self._renaming_profile:
                self.action_map.rename_profile(self._renaming_profile, new_name)
        self._renaming_profile = None
        self._profile_rename_field.focused = False

    def _commit_new_action(self):
        name = self._new_action_field.value.strip()
        if name:
            if self.action_map.add_action(name):
                self.selected_action = name
        self._adding_action = False
        self._new_action_field.focused = False
