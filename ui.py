"""
ui.py — Panel rendering: Toolbar, Explorer, Properties, Console
All panels are drawn manually using pygame.draw and pygame.font.
"""

import pygame
import time
import os
import shutil
import filecmp
import colorsys
import threading


# ─── Theme Colors ─────────────────────────────────────────────────────────────
BG          = (24, 25, 28)
PANEL       = (34, 35, 40)
PANEL_DARK  = (20, 21, 24)
BORDER      = (54, 56, 64)
TEXT        = (218, 219, 224)
TEXT_DIM    = (140, 142, 152)
TEXT_WHITE  = (255, 255, 255)
ACCENT      = (64, 156, 255)
ACCENT_DARK = (24, 108, 200)
BTN         = (50, 51, 58)
BTN_HOVER   = (68, 70, 80)
BTN_ACTIVE  = (64, 156, 255)
GREEN       = (92, 210, 120)
RED         = (224, 96, 96)
YELLOW      = (230, 186, 64)
INPUT_BG    = (38, 39, 45)
INPUT_FOCUS = (44, 46, 62)
SCROLLBAR   = (80, 82, 92)

# ── AI panel: code-block styling (monospace on a contrasting background) ──────
CODE_BG      = (28, 33, 40)     # dark slate behind code lines
CODE_FG      = (168, 224, 196)  # mint code text
CODE_FENCE   = (110, 130, 120)  # the ``` fences themselves

# ── Toolbar button "families" ────────────────────────────────────────────────
# (base, text) pairs that unify the ad-hoc per-button RGB triples that used to
# be scattered through Toolbar._build_buttons — the same semantic tint for
# every button that does the same kind of thing, so related tools read as a
# group at a glance (e.g. everything script/UI-flavored is indigo-blue).
TOOL_DEFAULT = (BTN, TEXT)                                   # plain actions
TOOL_GREEN   = ((34, 76, 42), (150, 220, 160))               # world/wild tile tools
TOOL_RED     = ((82, 40, 40), (255, 128, 128))               # destructive / stop
TOOL_BLUE    = ((40, 44, 74), (150, 180, 255))               # script, asset, UI widgets
TOOL_PURPLE  = ((48, 36, 62), (198, 168, 246))               # rig / prefabs
TOOL_TEAL    = ((28, 52, 58), (140, 220, 220))               # tilemap paint
TOOL_SLATE   = ((36, 48, 58), (155, 205, 235))               # input / watch
TOOL_INDIGO  = ((40, 48, 62), (155, 168, 205))               # grouping
TOOL_PLAY    = ((28, 88, 36), (95, 235, 95))                 # run the game
TOOL_STOP    = ((88, 30, 30), (235, 95, 95))                 # stop the game
TOOL_GOLD    = ((84, 66, 22), (235, 205, 120))               # save-quality emphasis

ICON_MAP = {
    "Part":     "▪",
    "Sprite":   "◈",
    "Camera":   "◎",
    "Group":    "▣",
    "Object":   "◦",
    "UIButton": "⬜",
    "UILabel":  "Ａ",
    "UIBar":    "▬",
    "UIPanel":  "▭",
    "UIInput":  "⌨",
    "UICheckbox": "☑",
    "UIDropdown": "▾",
    "Tilemap":  "▦",
}

UI_COLOR   = (150, 200, 255)   # tint for UI objects in explorer
WORLD_COLOR = YELLOW


class ExplorerPanel:
    """
    Scrollable list of all objects with drag-to-reorder and z-order controls.

    • Click to select
    • Drag rows up/down to reorder (changes draw order / hierarchy)
    • ▲▼ buttons move selected object one step
    • ⤒⤓ buttons move to top/bottom
    • UI objects shown with blue tint
    """

    ROW_H  = 22
    BTN_W  = 16

    def __init__(self, rect):
        self.rect      = pygame.Rect(rect)
        self.scroll_y  = 0
        self.font      = None
        self._drag_idx = None
        self._drag_y   = 0
        self._drop_idx = None
        # Drag-to-REPARENT (drop directly onto a row's middle band,
        # instead of between rows which reorders — see _row_frac_at)
        self._reparent_target = None
        self._reparent_kind = None   # "hierarchy" | "attach_ui" | "attach_panel"
        # Component type picker popup
        self._picker_obj        = None
        self._picker_x          = 0
        self._picker_y          = 0
        self._picker_item_rects = {}
        self._picker_scroll     = 0
# Which objects' children are EXPANDED. This is an allowlist, not a
        # "collapsed" list: empty means everything is collapsed, which is the
        # default and is restored on every session start. Expanding is a
        # transient peek - any change of selection (picking another object,
        # or deselecting) clears it, so nothing is left hanging open when
        # you move on. Pressing Stop deselects (World._restore), so the tree
        # is collapsed again for free after a play test.
        # Keyed by name, not id(obj): Stop rebuilds every object via
        # object_from_dict(), so id()s don't survive. Names are unique.
        self._expanded_objs    = set()
        self._expanded_script_nodes = set()
        # Selection the expansion above belongs to; when world.selected
        # stops being this exact object, everything collapses again.
        self._expanded_for     = None
        # Panel children collapse: panel_name → bool
        self._collapsed_panels  = set()
        # Whole-panel collapse (click the header arrow to tuck this panel
        # away and give the viewport more room)
        self.collapsed = False
        # Multi-select (Ctrl+Click to toggle, Shift+Click for a range) —
        # used for "Group Selected" (Ctrl+G), a set of GameObjects
        self.multi_selected = set()
        self._last_click_row_idx = None
        # World Scripts section (top of the panel, not tied to any object)
        self._ws_collapsed  = False
        self._ws_section_h  = 22
        self._ws_header_rect = None
        self._ws_add_rect    = None
        self._ws_row_rects   = {}
        self._ws_edit_rects  = {}
        self._ws_rename_rects = {}
        self._ws_del_rects   = {}
        self._ws_dot_rects   = {}
        # Reusable project-level Behavior assets, edited in the same script
        # editor as World Scripts and referenced by Behavior components.
        self._behavior_collapsed = False
        self._behavior_section_h = 22
        self._behavior_header_rect = None
        self._behavior_add_rect = None
        self._behavior_row_rects = {}
        self._behavior_edit_rects = {}
        self._behavior_rename_rects = {}
        self._behavior_del_rects = {}
        self._behavior_dot_rects = {}
        self._rename_target = None
        self._rename_field = None
        # Syntax-error badge cache: id(obj) -> (hash(source), is_ok)
        # Rebuilt lazily per row, only when a script's text actually changes.
        self._script_lint_cache = {}

    def _toggle_rect(self):
        return pygame.Rect(self.rect.right - 20, self.rect.y + 3, 16, 18)

    def _update_ws_section_height(self, world):
        header_h = 22
        if self._ws_collapsed:
            self._ws_section_h = header_h
        else:
            self._ws_section_h = header_h + len(world.world_scripts) * self.ROW_H

    def _update_behavior_section_height(self, world):
        header_h = 22
        if self._behavior_collapsed:
            self._behavior_section_h = header_h
        else:
            self._behavior_section_h = header_h + len(world.behaviors) * self.ROW_H

    def _list_rect(self):
        top = self.rect.y + 48 + self._ws_section_h + self._behavior_section_h
        h = self.rect.height - (48 + self._ws_section_h + self._behavior_section_h)
        return pygame.Rect(self.rect.x, top, self.rect.width, max(0, h))

    def _prune_lint_cache(self):
        if len(self._script_lint_cache) > 512:
            self._script_lint_cache.clear()

    def _draw_error_badge(self, surface, cx, y):
        """Small red '!' badge marking a script that fails to compile."""
        dot = (cx + 5, y + self.ROW_H // 2)
        pygame.draw.circle(surface, (235, 80, 70), dot, 5)
        self.font = self.font or pygame.font.SysFont("Segoe UI", 11)
        bm = self.font.render("!", True, (255, 235, 235))
        surface.blit(bm, (dot[0] - bm.get_width() // 2,
                          dot[1] - bm.get_height() // 2))

    def _obj_has_syntax_error(self, obj):
        """True if any of this object's scripts fail to compile."""
        sources = []
        legacy = getattr(obj, "script", "") or ""
        if legacy.strip():
            sources.append(legacy)
        for c in getattr(obj, "components", []):
            if c.comp_type == "Script":
                s = getattr(c, "script", "") or ""
                if s.strip():
                    sources.append(s)
        if not sources:
            return False
        return not all(self._syntax_ok(s) for s in sources)

    def _syntax_ok(self, source):
        """True if `source` parses as Python (compiles). Results are cached
        per (length, head) signature so this only runs when the text
        actually changes."""
        text = (source or "").lstrip()
        if not text:
            return True
        key = (len(text), text[:64])
        if key in self._script_lint_cache:
            return self._script_lint_cache[key]
        try:
            compile(text, "<lint>", "exec")
            ok = True
        except SyntaxError:
            ok = False
        self._prune_lint_cache()
        self._script_lint_cache[key] = ok
        return ok

    def draw(self, surface, world):
        if not self.font:
            self.font = pygame.font.SysFont("Segoe UI", 11)

        pygame.draw.rect(surface, PANEL_DARK, self.rect)

        # ── Header ────────────────────────────────────────────────────────────
        header = pygame.Rect(self.rect.x, self.rect.y, self.rect.width, 24)
        pygame.draw.rect(surface, PANEL, header)
        pygame.draw.line(surface, ACCENT, (self.rect.left, self.rect.top),
                         (self.rect.right, self.rect.top), 2)
        pygame.draw.line(surface, BORDER, (self.rect.left, header.bottom),
                         (self.rect.right, header.bottom))

        arrow = "▸" if self.collapsed else "▾"
        tr = self._toggle_rect()
        pygame.draw.rect(surface, BTN_HOVER if tr.collidepoint(pygame.mouse.get_pos()) else BTN,
                         tr, border_radius=3)
        al = self.font.render(arrow, True, TEXT)
        surface.blit(al, (tr.centerx - al.get_width()//2, tr.centery - al.get_height()//2))

        if self.collapsed:
            ht = self.font.render("Explorer", True, TEXT_DIM)
            surface.blit(ht, (self.rect.x+6, header.centery - ht.get_height()//2))
            pygame.draw.rect(surface, BORDER, self.rect, 1)
            return

        ht = self.font.render("Explorer  (drag to reorder)", True, TEXT_DIM)
        surface.blit(ht, (self.rect.x+6, header.centery - ht.get_height()//2))

        # ── Z-order toolbar ───────────────────────────────────────────────────
        zbar = pygame.Rect(self.rect.x, self.rect.y+24, self.rect.width, 24)
        pygame.draw.rect(surface, PANEL, zbar)
        pygame.draw.line(surface, BORDER, (self.rect.left, zbar.bottom),
                         (self.rect.right, zbar.bottom))

        mx, my = pygame.mouse.get_pos()
        bw = 40; bh = 18; by = zbar.y + 3
        labels = [("⤒ Top","top"), ("▲ Up","up"), ("▼ Dn","dn"), ("⤓ Bot","bot")]
        self._zbtn_rects = {}
        bx = self.rect.x + 4
        for lbl, key in labels:
            br = pygame.Rect(bx, by, bw, bh)
            col = BTN_HOVER if br.collidepoint(mx,my) else BTN
            pygame.draw.rect(surface, col, br, border_radius=3)
            ls = self.font.render(lbl, True, TEXT)
            surface.blit(ls, (br.centerx-ls.get_width()//2, br.centery-ls.get_height()//2))
            self._zbtn_rects[key] = br
            bx += bw + 2

        # ── World Scripts (global scripts, not tied to any object) ─────────────
        self._update_ws_section_height(world)
        self._update_behavior_section_height(world)
        ws_y = self.rect.y + 48
        ws_header = pygame.Rect(self.rect.x, ws_y, self.rect.width, 22)
        pygame.draw.rect(surface, (24, 32, 28), ws_header)
        pygame.draw.line(surface, (48, 68, 52),
                         (self.rect.left, ws_header.bottom - 1),
                         (self.rect.right, ws_header.bottom - 1))

        ws_arrow = "▸" if self._ws_collapsed else "▾"
        wa = self.font.render(ws_arrow, True, (140, 200, 150))
        surface.blit(wa, (self.rect.x + 4, ws_header.centery - wa.get_height() // 2))
        wl = self.font.render(f"🌐 World Scripts ({len(world.world_scripts)})", True, (150, 220, 160))
        surface.blit(wl, (self.rect.x + 20, ws_header.centery - wl.get_height() // 2))
        self._ws_header_rect = ws_header

        add_r = pygame.Rect(ws_header.right - 46, ws_header.y + 2, 42, 18)
        ac = (44, 84, 48) if add_r.collidepoint(mx, my) else (28, 55, 32)
        pygame.draw.rect(surface, ac, add_r, border_radius=3)
        al2 = self.font.render("+ Add", True, (150, 220, 160))
        surface.blit(al2, (add_r.centerx - al2.get_width() // 2, add_r.centery - al2.get_height() // 2))
        self._ws_add_rect = add_r

        self._ws_row_rects  = {}
        self._ws_edit_rects = {}
        self._ws_rename_rects = {}
        self._ws_del_rects  = {}
        self._ws_dot_rects  = {}

        if not self._ws_collapsed:
            for i, ws in enumerate(world.world_scripts):
                ry = ws_header.bottom + i * self.ROW_H
                row = pygame.Rect(self.rect.x, ry, self.rect.width, self.ROW_H)
                hover = row.collidepoint(mx, my)
                pygame.draw.rect(surface, (32, 42, 36) if hover else (22, 28, 24), row)

                dot_center = (self.rect.x + 11, ry + self.ROW_H // 2)
                dot_col = (80, 220, 80) if ws.enabled else (140, 60, 60)
                pygame.draw.circle(surface, dot_col, dot_center, 4)
                self._ws_dot_rects[ws.id] = (pygame.Rect(self.rect.x + 4, ry, 16, self.ROW_H), ws)

                ns = self.font.render(ws.name, True, (200, 230, 205))
                surface.blit(ns, (self.rect.x + 20, ry + (self.ROW_H - ns.get_height()) // 2))
                if not self._syntax_ok(ws.script):
                    self._draw_error_badge(surface, self.rect.x + 22 + ns.get_width(), ry)
                    bx = self.rect.x + 38 + ns.get_width()
                else:
                    bx = self.rect.x + 20 + ns.get_width() + 6
                if not ws.script.strip():
                    empty_l = self.font.render("(empty)", True, (90, 110, 95))
                    surface.blit(empty_l, (bx,
                                           ry + (self.ROW_H - empty_l.get_height()) // 2))

                rename_r = pygame.Rect(self.rect.right - 60, ry + 2, 18, self.ROW_H - 4)
                pygame.draw.rect(surface, (40, 60, 70) if rename_r.collidepoint(mx, my) else (28, 42, 48), rename_r, border_radius=3)
                rename_s = self.font.render("✎", True, (170, 220, 210))
                surface.blit(rename_s, (rename_r.centerx - rename_s.get_width() // 2, rename_r.centery - rename_s.get_height() // 2))
                self._ws_rename_rects[ws.id] = (rename_r, ws)

                edit_r = pygame.Rect(self.rect.right - 40, ry + 2, 18, self.ROW_H - 4)
                ec = (40, 60, 90) if edit_r.collidepoint(mx, my) else (28, 40, 58)
                pygame.draw.rect(surface, ec, edit_r, border_radius=3)
                es = self.font.render("📜", True, (150, 190, 255))
                surface.blit(es, (edit_r.centerx - es.get_width() // 2, edit_r.centery - es.get_height() // 2))
                self._ws_edit_rects[ws.id] = (edit_r, ws)

                del_r = pygame.Rect(self.rect.right - 20, ry + 2, 16, self.ROW_H - 4)
                dc = (200, 60, 60) if del_r.collidepoint(mx, my) else (70, 30, 30)
                pygame.draw.rect(surface, dc, del_r, border_radius=3)
                xs = self.font.render("✕", True, (255, 140, 140))
                surface.blit(xs, (del_r.centerx - xs.get_width() // 2, del_r.centery - xs.get_height() // 2))
                self._ws_del_rects[ws.id] = (del_r, ws)

                self._ws_row_rects[ws.id] = (row, ws)

        # ── Reusable Behavior assets ──────────────────────────────────────────
        behavior_y = ws_header.bottom + self._ws_section_h - 22
        behavior_header = pygame.Rect(self.rect.x, behavior_y,
                                      self.rect.width, 22)
        pygame.draw.rect(surface, (25, 30, 40), behavior_header)
        pygame.draw.line(surface, (48, 60, 78),
                         (self.rect.left, behavior_header.bottom - 1),
                         (self.rect.right, behavior_header.bottom - 1))
        behavior_arrow = "▸" if self._behavior_collapsed else "▾"
        ba = self.font.render(behavior_arrow, True, (145, 185, 225))
        surface.blit(ba, (self.rect.x + 4,
                          behavior_header.centery - ba.get_height() // 2))
        bl = self.font.render(f"↪ Behaviors ({len(world.behaviors)})", True,
                              (165, 205, 235))
        surface.blit(bl, (self.rect.x + 20,
                          behavior_header.centery - bl.get_height() // 2))
        self._behavior_header_rect = behavior_header

        behavior_add = pygame.Rect(behavior_header.right - 46,
                                   behavior_header.y + 2, 42, 18)
        bac = (42, 65, 88) if behavior_add.collidepoint(mx, my) else (28, 43, 59)
        pygame.draw.rect(surface, bac, behavior_add, border_radius=3)
        bal = self.font.render("+ Add", True, (165, 205, 235))
        surface.blit(bal, (behavior_add.centerx - bal.get_width() // 2,
                           behavior_add.centery - bal.get_height() // 2))
        self._behavior_add_rect = behavior_add
        self._behavior_row_rects = {}
        self._behavior_edit_rects = {}
        self._behavior_rename_rects = {}
        self._behavior_del_rects = {}
        self._behavior_dot_rects = {}

        if not self._behavior_collapsed:
            for i, behavior in enumerate(world.behaviors):
                ry = behavior_header.bottom + i * self.ROW_H
                row = pygame.Rect(self.rect.x, ry, self.rect.width, self.ROW_H)
                hover = row.collidepoint(mx, my)
                pygame.draw.rect(surface, (32, 39, 50) if hover else (22, 27, 35), row)
                dot_center = (self.rect.x + 11, ry + self.ROW_H // 2)
                dot_color = (80, 220, 80) if behavior.enabled else (140, 60, 60)
                pygame.draw.circle(surface, dot_color, dot_center, 4)
                self._behavior_dot_rects[behavior.id] = (
                    pygame.Rect(self.rect.x + 4, ry, 16, self.ROW_H), behavior)

                name_surface = self.font.render(behavior.name, True, (195, 215, 238))
                surface.blit(name_surface,
                             (self.rect.x + 20, ry + (self.ROW_H - name_surface.get_height()) // 2))
                if not self._syntax_ok(behavior.script):
                    self._draw_error_badge(surface,
                                           self.rect.x + 22 + name_surface.get_width(), ry)
                    bx = self.rect.x + 38 + name_surface.get_width()
                else:
                    bx = self.rect.x + 20 + name_surface.get_width() + 6
                if not behavior.script.strip():
                    empty = self.font.render("(empty)", True, (100, 115, 135))
                    surface.blit(empty, (bx, ry + (self.ROW_H - empty.get_height()) // 2))

                rename_rect = pygame.Rect(self.rect.right - 60, ry + 2,
                                          18, self.ROW_H - 4)
                pygame.draw.rect(surface, (40, 60, 70) if rename_rect.collidepoint(mx, my) else (28, 42, 48), rename_rect, border_radius=3)
                rename_label = self.font.render("✎", True, (170, 220, 235))
                surface.blit(rename_label, (rename_rect.centerx - rename_label.get_width() // 2,
                                            rename_rect.centery - rename_label.get_height() // 2))
                self._behavior_rename_rects[behavior.id] = (rename_rect, behavior)

                edit_rect = pygame.Rect(self.rect.right - 40, ry + 2,
                                        18, self.ROW_H - 4)
                edit_color = (40, 60, 90) if edit_rect.collidepoint(mx, my) else (28, 40, 58)
                pygame.draw.rect(surface, edit_color, edit_rect, border_radius=3)
                edit_label = self.font.render("📜", True, (155, 200, 235))
                surface.blit(edit_label, (edit_rect.centerx - edit_label.get_width() // 2,
                                          edit_rect.centery - edit_label.get_height() // 2))
                self._behavior_edit_rects[behavior.id] = (edit_rect, behavior)

                delete_rect = pygame.Rect(self.rect.right - 20, ry + 2,
                                          16, self.ROW_H - 4)
                delete_color = (200, 60, 60) if delete_rect.collidepoint(mx, my) else (70, 30, 30)
                pygame.draw.rect(surface, delete_color, delete_rect, border_radius=3)
                delete_label = self.font.render("✕", True, (255, 140, 140))
                surface.blit(delete_label, (delete_rect.centerx - delete_label.get_width() // 2,
                                            delete_rect.centery - delete_label.get_height() // 2))
                self._behavior_del_rects[behavior.id] = (delete_rect, behavior)
                self._behavior_row_rects[behavior.id] = (row, behavior)

        if self._rename_target is not None and self._rename_field is not None:
            self._rename_field.draw(surface, self.font)

        # ── Object + component tree ───────────────────────────────────────────
        list_rect = self._list_rect()
        surface.set_clip(list_rect)

        objs = world.objects
        # Expansion is a peek tied to the current selection, so fold in any
        # selection change made elsewhere (canvas click, Esc, delete, undo)
        # before deciding which rows to show.
        self._sync_expansion_to_selection(world)
        self._comp_btn_rects  = {}
        self._script_btn_rects = {}
        self._script_collapse_rects = {}
        self._add_comp_rects  = {}

        from components import COMPONENT_ICONS, COMPONENT_COLORS
        from ui_objects import is_ui_type

        # Resolve container children (UIPanel children, Group members, or
        # any other object's children via the generic parent/child
        # hierarchy — see world.reparent) by name, and note which objects
        # are "nested" under one so they're shown there instead of as a
        # separate flat top-level row. Any object with a non-empty
        # children list qualifies now, not just UIPanel/Group.
        by_name = {o.name: o for o in objs}
        nested_names = set()
        for o in objs:
            if getattr(o, "children", None):
                for cname in o.children:
                    if cname in by_name:
                        nested_names.add(cname)

        self._rows = []
        # Expansion is a transient peek tied to one selection, so drop
        # entries for objects that no longer exist (deleted, undone, or
        # rebuilt) rather than letting them accumulate.
        live_names = set(by_name)
        self._expanded_objs &= live_names
        self._expanded_script_nodes &= live_names
        for i, obj in enumerate(objs):
            if obj.name in nested_names:
                continue
            self._rows.append(("obj", obj, None, i))

            # One expandable "Script" node gathers the legacy F2 field and
            # any Script components, so an object's scripts are visible
            # together — and a script written via F2 is never invisible.
            script_comps = [c for c in getattr(obj, "components", [])
                            if c.comp_type == "Script"]
            has_legacy = bool((getattr(obj, "script", "") or "").strip())
            if has_legacy or script_comps:
                self._rows.append(("script_node", obj, None, i))
                # _rows stays the COMPLETE model; whether these children
                # are actually shown is _visible_rows()'s job, so hit
                # -testing and drawing can never disagree about the tree.
                if has_legacy:
                    self._rows.append(("script", obj, None, i))
                for comp in script_comps:
                    self._rows.append(("comp", obj, comp, i))

            for comp in getattr(obj, "components", []):
                if comp.comp_type == "Script":
                    continue  # already shown under the Script node
                self._rows.append(("comp", obj, comp, i))

            if getattr(obj, "children", None):
                for cname in obj.children:
                    child = by_name.get(cname)
                    if child is not None:
                        self._rows.append(("ui_child", obj, child, i))

        y = list_rect.y - self.scroll_y
        for row_type, obj, comp, obj_idx in self._visible_rows():
            if row_type == "obj":
                if y + self.ROW_H < list_rect.y or y > list_rect.bottom:
                    y += self.ROW_H; continue

                if self._drop_idx == obj_idx and self._drag_idx is not None:
                    pygame.draw.line(surface, ACCENT,
                                     (list_rect.x, y), (list_rect.right, y), 2)

                row = pygame.Rect(self.rect.x, y, self.rect.width, self.ROW_H)

                if self._reparent_target is obj:
                    pygame.draw.rect(surface, (255, 200, 60), row, 2, border_radius=3)

                is_sel = (obj is world.selected and
                          getattr(world, "_selected_comp", None) is None)
                is_drag = (obj_idx == self._drag_idx)
                has_children = (len(list(getattr(obj,"components",[]))) > 0 or
                               bool((getattr(obj, "script", "") or "").strip()) or
                               (hasattr(obj,"children") and len(obj.children) > 0))
                is_collapsed = obj.name not in self._expanded_objs

                is_ui = is_ui_type(obj.object_type)
                icon_col = UI_COLOR if is_ui else WORLD_COLOR

                bg = ACCENT if is_sel else (BTN if is_drag else
                     BTN_HOVER if row.collidepoint(mx,my) else PANEL_DARK)
                pygame.draw.rect(surface, bg, row)
                if obj in self.multi_selected:
                    pygame.draw.rect(surface, (255, 200, 60), row, 1)

                idx_s = self.font.render(str(obj_idx), True, (60,60,70))
                surface.blit(idx_s, (self.rect.x+2, y+(self.ROW_H-idx_s.get_height())//2))

                # Collapse arrow (only if object has children/components) —
                # for a UIPanel this shows/hides the buttons, labels, etc.
                # you've added to it, same as it does for a Script/Collider
                # component on a world object.
                if has_children:
                    arrow = "▶" if is_collapsed else "▼"
                    ar = self.font.render(arrow, True, (120,120,150))
                    surface.blit(ar, (self.rect.x+2, y+(self.ROW_H-ar.get_height())//2))
                    self._collapse_rects = getattr(self, "_collapse_rects", {})
                    self._collapse_rects[obj.name] = (
                        pygame.Rect(self.rect.x, y, 16, self.ROW_H), obj)

                icon = ICON_MAP.get(obj.object_type, "◦")
                ic = self.font.render(icon, True, icon_col)
                surface.blit(ic, (self.rect.x+18, y+(self.ROW_H-ic.get_height())//2))

                nc = TEXT_WHITE if is_sel else (UI_COLOR if is_ui else TEXT)
                ns = self.font.render(obj.name, True, nc)
                surface.blit(ns, (self.rect.x+32, y+(self.ROW_H-ns.get_height())//2))

                if not is_ui and self._obj_has_syntax_error(obj):
                    self._draw_error_badge(surface, self.rect.x + 36 + ns.get_width(), y)

                ts = self.font.render(obj.object_type, True, (55,55,65))
                surface.blit(ts, (self.rect.right-ts.get_width()-54,
                                   y+(self.ROW_H-ts.get_height())//2))

                # "+ comp" button — only for world objects, not UI objects
                add_r = pygame.Rect(self.rect.right - 50, y+2, 46, self.ROW_H-4)
                ac = (40,40,80) if add_r.collidepoint(mx,my) else (30,30,55)
                pygame.draw.rect(surface, ac, add_r, border_radius=3)
                pygame.draw.rect(surface, (70,70,130), add_r, 1, border_radius=3)
                al = self.font.render("+ Add", True, (140,160,255))
                surface.blit(al, (add_r.centerx-al.get_width()//2,
                                   add_r.centery-al.get_height()//2))
                self._add_comp_rects[id(obj)] = (add_r, obj)

                y += self.ROW_H

            elif row_type == "ui_child":
                if y + self.ROW_H < list_rect.y or y > list_rect.bottom:
                    y += self.ROW_H; continue

                child = comp   # for ui_child rows, comp holds the child UIObject
                row = pygame.Rect(self.rect.x+14, y, self.rect.width-14, self.ROW_H)
                is_sel = (child is world.selected and
                          getattr(world, "_selected_comp", None) is None)

                bgr = pygame.Surface((row.width, row.height), pygame.SRCALPHA)
                if is_sel:
                    bgr.fill((*UI_COLOR[:3], 70))
                elif row.collidepoint(mx,my):
                    bgr.fill((60,60,80,120))
                else:
                    bgr.fill((28,28,42,200))
                surface.blit(bgr, row.topleft)
                if child in self.multi_selected:
                    pygame.draw.rect(surface, (255, 200, 60), row, 1)

                pygame.draw.rect(surface, UI_COLOR, (self.rect.x+14, y+2, 3, self.ROW_H-4))
                pygame.draw.line(surface, (55,55,70),
                                 (self.rect.x+8, y+self.ROW_H//2),
                                 (self.rect.x+17, y+self.ROW_H//2))

                icon = ICON_MAP.get(child.object_type, "◦")
                ic = self.font.render(icon, True, UI_COLOR)
                surface.blit(ic, (self.rect.x+30, y+(self.ROW_H-ic.get_height())//2))

                nc2 = TEXT_WHITE if is_sel else UI_COLOR
                ns2 = self.font.render(f" {child.name}", True, nc2)
                surface.blit(ns2, (self.rect.x+44, y+(self.ROW_H-ns2.get_height())//2))

                ts2 = self.font.render(child.object_type, True, (55,55,65))
                surface.blit(ts2, (self.rect.right-ts2.get_width()-8,
                                    y+(self.ROW_H-ts2.get_height())//2))

                y += self.ROW_H

            elif row_type == "script_node":
                if y + self.ROW_H < list_rect.y or y > list_rect.bottom:
                    y += self.ROW_H; continue

                # The merged Script node: header for the legacy F2 field
                # plus every Script component on the object.
                node_col  = COMPONENT_COLORS.get("Script", (100, 140, 220))
                script_n  = sum(1 for r in self._rows
                                if r[0] in ("script", "comp")
                                and r[1] is obj
                                and (r[0] == "script" or r[2].comp_type == "Script"))
                is_sel = (obj is world.selected and
                          getattr(world, "_selected_comp", None) is None)

                row = pygame.Rect(self.rect.x+14, y, self.rect.width-14, self.ROW_H)
                bg = (30, 34, 46) if is_sel else \
                     (BTN_HOVER if row.collidepoint(mx,my) else (24, 32, 28))
                pygame.draw.rect(surface, bg, row)
                pygame.draw.line(surface, BORDER, (self.rect.left, y + self.ROW_H - 1),
                                 (self.rect.right, y + self.ROW_H - 1))

                arrow = "▶" if obj.name not in self._expanded_script_nodes else "▼"
                ar = self.font.render(arrow, True, (150, 190, 255))
                surface.blit(ar, (self.rect.x+16, y+(self.ROW_H-ar.get_height())//2))
                self._script_collapse_rects[obj.name] = (
                    pygame.Rect(self.rect.x+14, y, 18, self.ROW_H), obj)

                i2 = self.font.render("📜", True, node_col)
                surface.blit(i2, (self.rect.x+32, y+(self.ROW_H-i2.get_height())//2))
                name_col = TEXT_WHITE if is_sel else \
                    tuple(min(255, c+40) for c in node_col)
                nt = self.font.render(f" Script  ({script_n})", True, name_col)
                surface.blit(nt, (self.rect.x+48, y+(self.ROW_H-nt.get_height())//2))

                tl2 = self.font.render("Scripts", True, (60, 60, 80))
                surface.blit(tl2, (self.rect.right-tl2.get_width()-22,
                                   y+(self.ROW_H-tl2.get_height())//2))

                y += self.ROW_H

            elif row_type == "comp":
                if y + self.ROW_H < list_rect.y or y > list_rect.bottom:
                    y += self.ROW_H; continue

                ct = comp.comp_type
                comp_col = COMPONENT_COLORS.get(ct, (150,150,150))
                comp_icon = COMPONENT_ICONS.get(ct, "⚙")

                row = pygame.Rect(self.rect.x+14, y, self.rect.width-14, self.ROW_H)
                is_sel = (obj is world.selected and
                          getattr(world, "_selected_comp", None) is comp)

                bg = tuple(min(255,c+60) for c in comp_col[:3]) + (80,) if is_sel else \
                     (BTN_HOVER if row.collidepoint(mx,my) else (28,28,42))
                bgr = pygame.Surface((row.width, row.height), pygame.SRCALPHA)

                if is_sel:
                    bgr.fill((*comp_col[:3], 60))
                elif row.collidepoint(mx,my):
                    bgr.fill((60,60,80,120))
                else:
                    bgr.fill((28,28,42,200))
                surface.blit(bgr, row.topleft)

                # Left color bar
                pygame.draw.rect(surface, comp_col,
                                 (self.rect.x+14, y+2, 3, self.ROW_H-4))

                # Tree line
                pygame.draw.line(surface, (55,55,70),
                                 (self.rect.x+8, y+self.ROW_H//2),
                                 (self.rect.x+17, y+self.ROW_H//2))

                # Status dot — live runtime status for Script components,
                # otherwise the standard enabled flag.
                if ct == "Script":
                    dot_col = self._script_dot_col(world, obj, comp)
                else:
                    dot_col = (80,220,80) if comp.enabled else (140,60,60)
                pygame.draw.circle(surface, dot_col,
                                   (self.rect.x+23, y+self.ROW_H//2), 4)

                # Icon + Name
                icon_s = self.font.render(comp_icon, True, comp_col)
                surface.blit(icon_s, (self.rect.x+30, y+(self.ROW_H-icon_s.get_height())//2))

                nc2 = TEXT_WHITE if is_sel else tuple(min(255,c+40) for c in comp_col)
                ns2 = self.font.render(f" {comp.name}", True, nc2)
                surface.blit(ns2, (self.rect.x+44, y+(self.ROW_H-ns2.get_height())//2))

                # Type label
                tl2 = self.font.render(ct, True, (60,60,80))
                surface.blit(tl2, (self.rect.right-tl2.get_width()-22,
                                    y+(self.ROW_H-tl2.get_height())//2))

                # Delete button
                del_r = pygame.Rect(self.rect.right-18, y+3, 14, self.ROW_H-6)
                dc = (200,60,60) if del_r.collidepoint(mx,my) else (80,30,30)
                pygame.draw.rect(surface, dc, del_r, border_radius=2)
                xl = self.font.render("✕", True, (255,140,140))
                surface.blit(xl, (del_r.centerx-xl.get_width()//2,
                                   del_r.centery-xl.get_height()//2))
                self._comp_btn_rects[(id(obj), id(comp))] = (del_r, obj, comp)

                y += self.ROW_H

            elif row_type == "script":
                if y + self.ROW_H < list_rect.y or y > list_rect.bottom:
                    y += self.ROW_H; continue

                # Draw a legacy F2 script just like a Script component row,
                # so an object whose script lives in the obj.script field is
                # just as visibly scripted as one with a Script component.
                script_col = COMPONENT_COLORS.get("Script", (100, 140, 220))

                row = pygame.Rect(self.rect.x+14, y, self.rect.width-14, self.ROW_H)
                is_sel = (obj is world.selected and
                          getattr(world, "_selected_comp", None) is None)

                bgr = pygame.Surface((row.width, row.height), pygame.SRCALPHA)
                if is_sel:
                    bgr.fill((*script_col[:3], 60))
                elif row.collidepoint(mx,my):
                    bgr.fill((60,60,80,120))
                else:
                    bgr.fill((28,28,42,200))
                surface.blit(bgr, row.topleft)

                # Left color bar + tree line
                pygame.draw.rect(surface, script_col,
                                 (self.rect.x+14, y+2, 3, self.ROW_H-4))
                pygame.draw.line(surface, (55,55,70),
                                 (self.rect.x+8, y+self.ROW_H//2),
                                 (self.rect.x+17, y+self.ROW_H//2))

                # Status dot — live runtime status while Play is running
                pygame.draw.circle(surface, self._script_dot_col(world, obj, None),
                                   (self.rect.x+23, y+self.ROW_H//2), 4)

                icon_s = self.font.render("📜", True, script_col)
                surface.blit(icon_s, (self.rect.x+30, y+(self.ROW_H-icon_s.get_height())//2))

                name_col = TEXT_WHITE if is_sel else tuple(min(255,c+40) for c in script_col)
                ns2 = self.font.render(" Script (F2)", True, name_col)
                surface.blit(ns2, (self.rect.x+44, y+(self.ROW_H-ns2.get_height())//2))

                tl2 = self.font.render("Script", True, (60,60,80))
                surface.blit(tl2, (self.rect.right-tl2.get_width()-22,
                                    y+(self.ROW_H-tl2.get_height())//2))

                # Delete (clear script) button
                del_r = pygame.Rect(self.rect.right-18, y+3, 14, self.ROW_H-6)
                dc = (200,60,60) if del_r.collidepoint(mx,my) else (80,30,30)
                pygame.draw.rect(surface, dc, del_r, border_radius=2)
                xl = self.font.render("✕", True, (255,140,140))
                surface.blit(xl, (del_r.centerx-xl.get_width()//2,
                                   del_r.centery-xl.get_height()//2))
                self._script_btn_rects[id(obj)] = (del_r, obj)

                y += self.ROW_H

        surface.set_clip(None)

        # Component type picker popup
        if hasattr(self, "_picker_obj") and self._picker_obj is not None:
            self._draw_comp_picker(surface, mx, my)

        # Scrollbar
        total_rows = len(self._visible_rows())
        total_h = total_rows * self.ROW_H
        list_h  = list_rect.height
        if total_h > list_h:
            bar_h = max(16, int(list_h * list_h / total_h))
            max_s = total_h - list_h
            bar_y = list_rect.y + int(self.scroll_y / max(1,max_s) * (list_h-bar_h))
            pygame.draw.rect(surface, SCROLLBAR,
                             (self.rect.right-5, bar_y, 3, bar_h), border_radius=2)

        pygame.draw.rect(surface, BORDER, self.rect, 1)

    def _draw_comp_picker(self, surface, mx, my):
        """Draw the Add Component type picker popup."""
        from components import COMPONENT_TYPES, COMPONENT_ICONS, COMPONENT_COLORS
        from ui_objects import is_ui_type
        types = (["Behavior"] if is_ui_type(self._picker_obj.object_type)
                 else list(COMPONENT_TYPES.keys()))
        pw = 180
        row_h = 24
        full_h = len(types) * row_h + 28
        sw, sh = surface.get_size()
        max_h = min(full_h, sh - 40)   # never taller than the screen minus a margin
        ph = max_h
        scrollable = full_h > max_h
        pr = pygame.Rect(self._picker_x, self._picker_y, pw, ph)

        # Keep on screen
        if pr.right  > sw: pr.x = sw - pw - 4
        if pr.bottom > sh: pr.y = sh - ph - 4
        if pr.y < 0: pr.y = 4

        pygame.draw.rect(surface, (28,28,38), pr, border_radius=5)
        pygame.draw.rect(surface, (80,80,120), pr, 1, border_radius=5)

        # Title
        tf = self.font.render("Add Component", True, (160,160,220))
        surface.blit(tf, (pr.x+8, pr.y+6))
        pygame.draw.line(surface, (60,60,90),
                         (pr.x+4, pr.y+22), (pr.right-4, pr.y+22))

        list_area = pygame.Rect(pr.x, pr.y+26, pr.width, pr.height-26)
        max_scroll = max(0, len(types)*row_h - list_area.height)
        self._picker_scroll = max(0, min(self._picker_scroll, max_scroll))

        clip = surface.get_clip()
        surface.set_clip(list_area)

        self._picker_item_rects = {}
        for i, ct in enumerate(types):
            ir = pygame.Rect(pr.x+4, pr.y+26+i*row_h - self._picker_scroll, pw-8, row_h-2)
            if ir.bottom < list_area.y or ir.y > list_area.bottom:
                continue
            col = COMPONENT_COLORS.get(ct,(150,150,150))
            hover = ir.collidepoint(mx,my)
            if hover:
                pygame.draw.rect(surface, (*col[:3],60),
                                 ir, border_radius=3)
                pygame.draw.rect(surface, col, ir, 1, border_radius=3)
            icon = COMPONENT_ICONS.get(ct,"⚙")
            is2 = self.font.render(f"{icon} {ct}", True,
                                    TEXT_WHITE if hover else tuple(min(255,c+40) for c in col))
            surface.blit(is2, (ir.x+6, ir.centery-is2.get_height()//2))
            self._picker_item_rects[ct] = ir

        surface.set_clip(clip)

        if scrollable:
            bar_h = max(16, int(list_area.height * list_area.height / (len(types)*row_h)))
            bar_y = list_area.y + int(self._picker_scroll / max(1, max_scroll) * (list_area.height - bar_h))
            pygame.draw.rect(surface, SCROLLBAR, (pr.right-5, bar_y, 3, bar_h), border_radius=2)

        self._picker_rect = pr

    def _idx_at(self, my, world):
        list_rect = self._list_rect()
        local_y   = my - list_rect.y + self.scroll_y
        idx = int(local_y // self.ROW_H)
        return max(0, min(len(world.objects)-1, idx))

    def _drop_idx_at(self, my, world):
        list_rect = self._list_rect()
        local_y   = my - list_rect.y + self.scroll_y
        idx = int((local_y + self.ROW_H//2) // self.ROW_H)
        return max(0, min(len(world.objects), idx))

    def _row_frac_at(self, screen_y, world):
        """Return (row_type, obj, comp, frac) for the row at screen_y,
        where frac is 0.0 at that row's top edge and 1.0 at its bottom
        edge. Used to tell "drop between rows" (near an edge — reorder)
        apart from "drop directly onto this row" (its middle band —
        re-parent), during a drag."""
        list_rect = self._list_rect()
        y = list_rect.y - self.scroll_y
        for row_type, obj, comp, obj_idx in self._visible_rows():
            if y <= screen_y < y + self.ROW_H:
                return (row_type, obj, comp, (screen_y - y) / self.ROW_H)
            y += self.ROW_H
        return None

    def _is_ancestor(self, candidate, obj):
        """True if `candidate` is `obj` itself or one of its ancestors —
        used to block a drag-reparent that would create a cycle."""
        p = candidate
        while p is not None:
            if p is obj:
                return True
            p = getattr(p, "parent", None)
        return False

    def _determine_attach_kind(self, dragged, hover_obj):
        """What dropping `dragged` directly onto `hover_obj` should do,
        or None if that combination isn't meaningful:
          "hierarchy"    — both are world objects: generic parent/child
                           transform inheritance (world.reparent)
          "attach_ui"    — a UI object dropped onto a WORLD object:
                           attach it to track that object's screen
                           position (world.attach_ui) — health bars,
                           name tags, etc. UI objects can't use the
                           generic hierarchy (their rotation/size aren't
                           even writable), so this is the correct
                           mechanism for "attach a UI element to a Part".
          "attach_panel" — a UI object dropped onto a UIPanel: make it a
                           child of that panel (world.attach_to_panel)
        A world object dropped onto a UI object is never meaningful.
        """
        from ui_objects import is_ui_type
        dragged_is_ui = is_ui_type(getattr(dragged, "object_type", ""))
        hover_is_ui = is_ui_type(getattr(hover_obj, "object_type", ""))
        if dragged_is_ui and hover_is_ui:
            return "attach_panel" if hover_obj.object_type == "UIPanel" else None
        if dragged_is_ui and not hover_is_ui:
            return "attach_ui"
        if not dragged_is_ui and hover_is_ui:
            return None
        if self._is_ancestor(hover_obj, dragged) or not hasattr(hover_obj, "children"):
            return None
        return "hierarchy"

    def handle_event(self, event, world):
        """Returns clicked object or None — or ("open_world_script", ws)
        when a World Script row/edit-icon/add-button was clicked, or
        ("open_script", obj) when a legacy F2 script row was clicked —
        both routed to the Script Editor instead of a plain selection."""
        if self.collapsed:
            return None
        self._update_ws_section_height(world)
        self._update_behavior_section_height(world)

        # Inline rename editor for project level scripts and behaviors.
        if self._rename_target is not None and event.type == pygame.KEYDOWN:
            kind, asset = self._rename_target
            if event.key == pygame.K_ESCAPE:
                self._rename_target = self._rename_field = None
            elif event.key == pygame.K_RETURN:
                rename = (world.rename_world_script if kind == "world_script"
                          else world.rename_behavior)
                if rename(asset, self._rename_field.value):
                    self._rename_target = self._rename_field = None
            else:
                self._rename_field.handle_event(event)
            return ("rename_consumed",)

        # ── World Scripts section clicks ────────────────────────────────────────
        # The + Add button is drawn INSIDE the header strip's rect, so it
        # must be checked before the (larger) header collapse-toggle check
        # or every click on Add would just toggle collapse instead.
        if event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
            if self._ws_add_rect and self._ws_add_rect.collidepoint(event.pos):
                ws = world.add_world_script()
                self._ws_collapsed = False
                return ("open_world_script", ws)
            if self._ws_header_rect and self._ws_header_rect.collidepoint(event.pos):
                self._ws_collapsed = not self._ws_collapsed
                return None
            for wid, (dot_r, ws) in self._ws_dot_rects.items():
                if dot_r.collidepoint(event.pos):
                    ws.enabled = not ws.enabled
                    return None
            for wid, (rename_r, ws) in self._ws_rename_rects.items():
                if rename_r.collidepoint(event.pos):
                    self._rename_target = ("world_script", ws)
                    self._rename_field = InputField(
                        pygame.Rect(self.rect.x + 20, rename_r.y,
                                    max(30, self.rect.width - 84), rename_r.height), ws.name)
                    self._rename_field.focused = True
                    self._rename_field.cursor_pos = len(ws.name)
                    return ("rename_consumed",)
            for wid, (edit_r, ws) in self._ws_edit_rects.items():
                if edit_r.collidepoint(event.pos):
                    return ("open_world_script", ws)
            for wid, (del_r, ws) in self._ws_del_rects.items():
                if del_r.collidepoint(event.pos):
                    world.remove_world_script(ws)
                    return None
            for wid, (row, ws) in self._ws_row_rects.items():
                if row.collidepoint(event.pos):
                    return ("open_world_script", ws)

            if self._behavior_add_rect and self._behavior_add_rect.collidepoint(event.pos):
                behavior = world.add_behavior()
                self._behavior_collapsed = False
                return ("open_behavior", behavior)
            if self._behavior_header_rect and self._behavior_header_rect.collidepoint(event.pos):
                self._behavior_collapsed = not self._behavior_collapsed
                return None
            for bid, (dot_rect, behavior) in self._behavior_dot_rects.items():
                if dot_rect.collidepoint(event.pos):
                    behavior.enabled = not behavior.enabled
                    return None
            for bid, (rename_rect, behavior) in self._behavior_rename_rects.items():
                if rename_rect.collidepoint(event.pos):
                    self._rename_target = ("behavior", behavior)
                    self._rename_field = InputField(
                        pygame.Rect(self.rect.x + 20, rename_rect.y,
                                    max(30, self.rect.width - 84), rename_rect.height),
                        behavior.name)
                    self._rename_field.focused = True
                    self._rename_field.cursor_pos = len(behavior.name)
                    return ("rename_consumed",)
            for bid, (edit_rect, behavior) in self._behavior_edit_rects.items():
                if edit_rect.collidepoint(event.pos):
                    return ("open_behavior", behavior)
            for bid, (delete_rect, behavior) in self._behavior_del_rects.items():
                if delete_rect.collidepoint(event.pos):
                    world.remove_behavior(behavior)
                    return None
            for bid, (row, behavior) in self._behavior_row_rects.items():
                if row.collidepoint(event.pos):
                    return ("open_behavior", behavior)

        list_rect = self._list_rect()
        if not hasattr(self, "_collapse_rects"):
            self._collapse_rects = {}

        # ── Collapse arrow clicks ─────────────────────────────────────────────
        # Toggling a row expands it ONLY for the current selection and
        # collapses whatever else was open - expanding is a peek, not a
        # sticky mode. Clicking the arrow also selects the object, so the
        # selection bookkeeping below runs first to avoid immediately
        # undoing this very click.
        if event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
            for key in self._collapse_rects:
                arect, obj = self._collapse_rects[key]
                if arect.collidepoint(event.pos):
                    world.select(obj)
                    self._sync_expansion_to_selection(world)
                    self._expanded_objs.symmetric_difference_update({key})
                    return None

            for key in getattr(self, "_script_collapse_rects", {}):
                arect, obj = self._script_collapse_rects[key]
                if arect.collidepoint(event.pos):
                    world.select(obj)
                    self._sync_expansion_to_selection(world)
                    self._expanded_script_nodes.symmetric_difference_update({key})
                    return None

        # ── Component type picker (modal popup) ───────────────────────────────
        if self._picker_obj is not None:
            if event.type == pygame.MOUSEBUTTONDOWN and event.button == 4:
                self._picker_scroll = max(0, self._picker_scroll - 24)
                return None
            if event.type == pygame.MOUSEBUTTONDOWN and event.button == 5:
                self._picker_scroll += 24
                return None
            if event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
                for ct, ir in self._picker_item_rects.items():
                    if ir.collidepoint(event.pos):
                        comp = self._picker_obj.components.add_new(ct)
                        world.selected = self._picker_obj
                        world._selected_comp = comp
                        self._picker_obj = None
                        self._picker_scroll = 0
                        return self._picker_obj if False else world.selected
                # Click outside picker — close it
                self._picker_obj = None
                self._picker_scroll = 0
                return None
            if event.type == pygame.KEYDOWN and event.key == pygame.K_ESCAPE:
                self._picker_obj = None
                self._picker_scroll = 0
            return None   # eat all events while picker is open

        # ── Z-order buttons ───────────────────────────────────────────────────
        if event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
            for key, br in getattr(self,"_zbtn_rects",{}).items():
                if br.collidepoint(event.pos) and world.selected:
                    if key == "up":    world.move_object_up(world.selected)
                    elif key == "dn":  world.move_object_down(world.selected)
                    elif key == "top": world.move_object_to_top(world.selected)
                    elif key == "bot": world.move_object_to_bottom(world.selected)
                    return None

        # ── Scroll wheel ──────────────────────────────────────────────────────
        if event.type == pygame.MOUSEBUTTONDOWN and self.rect.collidepoint(event.pos):
            if event.button == 4:
                self.scroll_y = max(0, self.scroll_y - self.ROW_H)
                return None
            if event.button == 5:
                total_rows = len(self._visible_rows())
                max_s = max(0, total_rows*self.ROW_H - list_rect.height)
                self.scroll_y = min(max_s, self.scroll_y + self.ROW_H)
                return None

        if event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
            # ── Component delete buttons ───────────────────────────────────────
            for (oid, cid), (del_r, obj, comp) in getattr(self,"_comp_btn_rects",{}).items():
                if del_r.collidepoint(event.pos):
                    obj.components.remove(comp)
                    if getattr(world, "_selected_comp", None) is comp:
                        world._selected_comp = None
                    return None

            # ── Legacy script (F2) delete buttons — clear the script ───────────
            for oid, (del_r, obj) in getattr(self, "_script_btn_rects", {}).items():
                if del_r.collidepoint(event.pos):
                    obj.script = ""
                    if getattr(world, "_selected_comp", None) is not None:
                        world._selected_comp = None
                    return None

            # ── Add component buttons → open type picker ───────────────────────
            for oid, (add_r, obj) in getattr(self,"_add_comp_rects",{}).items():
                if add_r.collidepoint(event.pos):
                    self._picker_obj = obj
                    self._picker_x   = add_r.left - 184
                    self._picker_y   = add_r.top
                    world.selected   = obj
                    world._selected_comp = None
                    return obj

            # ── Row clicks ────────────────────────────────────────────────────
            if list_rect.collidepoint(event.pos):
                visible = self._visible_rows()
                row_i = None
                yy = list_rect.y - self.scroll_y
                for i, (row_type, obj, comp, obj_idx) in enumerate(visible):
                    if yy <= event.pos[1] < yy + self.ROW_H:
                        row_i = i
                        break
                    yy += self.ROW_H

                idx = self._idx_at_rows(event.pos[1], world)
                if idx is not None:
                    row_type, obj, comp = idx
                    mods  = pygame.key.get_mods()
                    ctrl  = mods & pygame.KMOD_CTRL
                    shift = mods & pygame.KMOD_SHIFT
                    selectable = comp if row_type == "ui_child" else obj

                    if row_type != "comp" and (ctrl or shift):
                        if shift and self._last_click_row_idx is not None and row_i is not None:
                            lo, hi = sorted((self._last_click_row_idx, row_i))
                            for i in range(lo, hi + 1):
                                rt, o, c, _ = visible[i]
                                if rt == "comp":
                                    continue
                                self.multi_selected.add(c if rt == "ui_child" else o)
                        else:
                            if selectable in self.multi_selected:
                                self.multi_selected.discard(selectable)
                            else:
                                self.multi_selected.add(selectable)
                        world.selected = selectable
                        world._selected_comp = None
                        if row_i is not None:
                            self._last_click_row_idx = row_i
                        return selectable

                    # Legacy script row → open the script editor directly
                    if row_type == "script":
                        self.multi_selected = set()
                        world.selected = obj
                        world._selected_comp = None
                        if row_i is not None:
                            self._last_click_row_idx = row_i
                        return ("open_script", obj)

                    # Plain click — clear multi-select, select just this row
                    self.multi_selected = set()
                    if row_i is not None:
                        self._last_click_row_idx = row_i

                    if row_type == "ui_child":
                        selected = comp   # comp holds the child UIObject here
                        world.selected = selected
                        world._selected_comp = None
                    else:
                        selected = obj
                        world.selected = obj
                        world._selected_comp = comp
                        if row_type == "obj":
                            obj_idx = world.objects.index(obj)
                            self._drag_idx = obj_idx
                            self._drag_y   = event.pos[1]
                            self._drop_idx = obj_idx
                    return selected

        # ── Drag move ─────────────────────────────────────────────────────────
        if event.type == pygame.MOUSEMOTION and self._drag_idx is not None:
            self._drag_y   = event.pos[1]
            self._drop_idx = self._drop_idx_at(event.pos[1], world)
            self._reparent_target = None
            self._reparent_kind = None
            hit = self._row_frac_at(event.pos[1], world)
            if hit:
                row_type, hover_obj, hover_comp, frac = hit
                # Middle band of a row = drop ONTO it (reparent/attach);
                # near an edge = drop BETWEEN rows (reorder, existing behavior).
                if row_type == "obj" and hover_obj is not None and 0.22 <= frac <= 0.78:
                    dragged = world.objects[self._drag_idx] if 0 <= self._drag_idx < len(world.objects) else None
                    if dragged is not None and hover_obj is not dragged:
                        kind = self._determine_attach_kind(dragged, hover_obj)
                        if kind:
                            self._reparent_target = hover_obj
                            self._reparent_kind = kind
            if event.pos[1] < list_rect.y + 20:
                self.scroll_y = max(0, self.scroll_y - 4)
            if event.pos[1] > list_rect.bottom - 20:
                total_rows = len(self._visible_rows())
                max_s = max(0, total_rows*self.ROW_H - list_rect.height)
                self.scroll_y = min(max_s, self.scroll_y + 4)

        # ── Drag release ──────────────────────────────────────────────────────
        if event.type == pygame.MOUSEBUTTONUP and event.button == 1:
            if self._drag_idx is not None:
                from_idx = self._drag_idx
                dragged = world.objects[from_idx] if 0 <= from_idx < len(world.objects) else None
                if self._reparent_target is not None and dragged is not None:
                    if self._reparent_kind == "hierarchy":
                        world.reparent(dragged, self._reparent_target)
                    elif self._reparent_kind == "attach_ui":
                        world._push_undo()
                        world.attach_ui(dragged.name, self._reparent_target.name)
                    elif self._reparent_kind == "attach_panel":
                        world._push_undo()
                        world.attach_to_panel(dragged, self._reparent_target.name)
                else:
                    to_idx = self._drop_idx
                    if to_idx is not None and to_idx != from_idx and to_idx != from_idx+1:
                        if to_idx > from_idx:
                            to_idx -= 1
                        world.reorder(from_idx, to_idx)
                self._drag_idx = None
                self._drop_idx = None
                self._reparent_target = None
                self._reparent_kind = None

        return None

    def _sync_expansion_to_selection(self, world):
        """Collapse everything unless `world.selected` is still the object
        the current expansion belongs to.

        Expanding a row is a transient peek: as soon as you select a
        different object, or deselect entirely (click empty space, Esc,
        press Stop - World._restore() deselects), the tree collapses back
        to its all-closed default. Compared by identity, not id(), so a
        recycled address can't keep a stale expansion alive.
        """
        sel = getattr(world, "selected", None)
        if sel is not self._expanded_for:
            self._expanded_objs.clear()
            self._expanded_script_nodes.clear()
            self._expanded_for = sel

    def _visible_rows(self):
        """self._rows filtered by collapse state — a row whose parent is
        collapsed is left out entirely (not just skipped when drawing),
        so this is the single source of truth both draw() and click
        hit-testing use. Previously draw() silently compacted the list
        around collapsed rows while hit-testing didn't, so every row
        below a collapsed object was clickable at the wrong position."""
        rows = []
        for row_type, obj, comp, obj_idx in getattr(self, "_rows", []):
            if row_type != "obj" and obj.name not in self._expanded_objs:
                continue
            # The merged Script node keeps its header but hides its children
            # (legacy row + Script component rows) when it's collapsed.
            if obj.name not in self._expanded_script_nodes:
                if row_type == "script":
                    continue
                if row_type == "comp" and comp.comp_type == "Script":
                    continue
            rows.append((row_type, obj, comp, obj_idx))
        return rows

    def _idx_at_rows(self, screen_y, world):
        """Return (row_type, obj, comp) for the row at screen_y."""
        list_rect = self._list_rect()
        y = list_rect.y - self.scroll_y
        for row_type, obj, comp, obj_idx in self._visible_rows():
            if y <= screen_y < y + self.ROW_H:
                return (row_type, obj, comp)
            y += self.ROW_H
        return None

    def _script_dot_col(self, world, obj, comp):
        """Color of the status dot on script rows.

        Play off            → muted grey
        Play on, compiles+  → green
        Play on, errored    → red
        (No instance, e.g. script disabled/empty, stays grey.)"""
        runner = getattr(world, "scripts", None)
        if runner is None:
            return (110, 110, 120)
        st = runner.get_status(obj, comp)
        if st == "valid":
            return (80, 220, 80)
        if st == "invalid":
            return (240, 90, 90)
        return (110, 110, 120)


def clamp(val, lo, hi):
    return max(lo, min(hi, val))


class Button:
    """A clickable button with hover state."""
    
    def __init__(self, rect, label, icon="", tooltip="", color=None, text_color=None):
        self.rect = pygame.Rect(rect)
        self.label = label
        self.icon = icon
        self.tooltip = tooltip
        self.color = color or BTN
        self.text_color = text_color or TEXT
        self.hovered = False
        self.active = False

    def draw(self, surface, font):
        color = BTN_ACTIVE if self.active else (BTN_HOVER if self.hovered else self.color)
        pygame.draw.rect(surface, color, self.rect, border_radius=4)
        pygame.draw.rect(surface, BORDER, self.rect, 1, border_radius=4)
        # Subtle left-edge accent notch while hovering — cheap, readable
        # feedback that the button is live without changing its label color.
        if self.hovered and not self.active:
            notch = (self.rect.left + 1, self.rect.top + 5, 3, max(0, self.rect.height - 10))
            pygame.draw.rect(surface, ACCENT, notch, border_radius=2)
        
        text = f"{self.icon} {self.label}".strip() if self.icon else self.label
        label_surf = font.render(text, True, self.text_color)
        lx = self.rect.centerx - label_surf.get_width() // 2
        ly = self.rect.centery - label_surf.get_height() // 2
        surface.blit(label_surf, (lx, ly))

    def handle_event(self, event):
        if event.type == pygame.MOUSEMOTION:
            self.hovered = self.rect.collidepoint(event.pos)
        if event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
            if self.rect.collidepoint(event.pos):
                return True
        return False


class InputField:
    """A text input field for the properties panel, with a real insertion
    point — click to place the cursor, arrow keys to move it, and typing/
    Backspace/Delete act at the cursor position (not just at the end)."""

    def __init__(self, rect, value=""):
        self.rect = pygame.Rect(rect)
        self.value = str(value)
        self.focused = False
        self._cursor_timer = 0
        self.cursor_pos = len(self.value)
        self._font = None   # cached from draw(), used to hit-test clicks

    def _clamp_cursor(self):
        self.cursor_pos = max(0, min(self.cursor_pos, len(self.value)))

    def _position_cursor_from_click(self, mx):
        """Set cursor_pos to whichever character boundary is closest to the
        clicked x position, using the font last used to draw this field."""
        font = self._font
        text_x = self.rect.x + 5
        if not font or mx <= text_x:
            self.cursor_pos = 0
            return
        rel_x = mx - text_x
        for i in range(len(self.value) + 1):
            w = font.size(self.value[:i])[0]
            if w >= rel_x:
                if i > 0:
                    w_prev = font.size(self.value[:i - 1])[0]
                    self.cursor_pos = i - 1 if (rel_x - w_prev) < (w - rel_x) else i
                else:
                    self.cursor_pos = 0
                return
        self.cursor_pos = len(self.value)

    def draw(self, surface, font):
        self._font = font
        bg = INPUT_FOCUS if self.focused else INPUT_BG
        pygame.draw.rect(surface, bg, self.rect, border_radius=3)
        pygame.draw.rect(surface, ACCENT if self.focused else BORDER, self.rect, 1, border_radius=3)

        label = font.render(self.value, True, TEXT_WHITE if self.focused else TEXT)
        text_x = self.rect.x + 5
        text_y = self.rect.centery - label.get_height() // 2

        clip = surface.get_clip()
        surface.set_clip(self.rect.inflate(-4, -4))
        surface.blit(label, (text_x, text_y))

        if self.focused:
            self._cursor_timer += 1
            if self._cursor_timer % 60 < 30:
                self._clamp_cursor()
                cx = text_x + font.size(self.value[:self.cursor_pos])[0]
                pygame.draw.line(surface, TEXT_WHITE,
                                 (cx, text_y), (cx, text_y + label.get_height()), 1)
        surface.set_clip(clip)

    def handle_event(self, event):
        """Handle keyboard/mouse input. Returns True if value changed."""
        if event.type == pygame.MOUSEBUTTONDOWN:
            self.focused = self.rect.collidepoint(event.pos)
            if self.focused:
                self._cursor_timer = 0
                self._position_cursor_from_click(event.pos[0])
            return False
        if event.type == pygame.KEYDOWN and self.focused:
            self._clamp_cursor()
            if event.key == pygame.K_BACKSPACE:
                if self.cursor_pos > 0:
                    self.value = self.value[:self.cursor_pos - 1] + self.value[self.cursor_pos:]
                    self.cursor_pos -= 1
                    return True
                return False
            elif event.key == pygame.K_DELETE:
                if self.cursor_pos < len(self.value):
                    self.value = self.value[:self.cursor_pos] + self.value[self.cursor_pos + 1:]
                    return True
                return False
            elif event.key == pygame.K_LEFT:
                self.cursor_pos = max(0, self.cursor_pos - 1)
                return False
            elif event.key == pygame.K_RIGHT:
                self.cursor_pos = min(len(self.value), self.cursor_pos + 1)
                return False
            elif event.key == pygame.K_HOME:
                self.cursor_pos = 0
                return False
            elif event.key == pygame.K_END:
                self.cursor_pos = len(self.value)
                return False
            elif event.key in (pygame.K_RETURN, pygame.K_TAB, pygame.K_ESCAPE):
                self.focused = False
                return True
            elif event.unicode and event.unicode.isprintable():
                self.value = self.value[:self.cursor_pos] + event.unicode + self.value[self.cursor_pos:]
                self.cursor_pos += 1
                return True
        return False


class Dropdown:
    """A real click-to-select dropdown for properties with a fixed set of
    valid string values (anchor_x, align, layout, ...). Replaces the old
    pattern of a free-text field plus a hint string underneath it, which
    required typing an exact match and silently accepted invalid values."""

    ROW_H = 20

    def __init__(self, rect, options, value=""):
        self.rect = pygame.Rect(rect)
        self.options = list(options)
        self.value = value if value in self.options else (self.options[0] if self.options else "")
        self.open = False

    def set_options(self, options):
        self.options = list(options)
        if self.value not in self.options and self.options:
            self.value = self.options[0]

    def _option_rects(self):
        """Rects for the open flyout list, drawn just below the box."""
        rects = []
        for i in range(len(self.options)):
            rects.append(pygame.Rect(self.rect.x, self.rect.bottom + i * self.ROW_H,
                                      self.rect.width, self.ROW_H))
        return rects

    def draw(self, surface, font):
        bg = INPUT_FOCUS if self.open else INPUT_BG
        pygame.draw.rect(surface, bg, self.rect, border_radius=3)
        pygame.draw.rect(surface, ACCENT if self.open else BORDER, self.rect, 1, border_radius=3)

        clip = surface.get_clip()
        surface.set_clip(self.rect.inflate(-4, -4))
        label = font.render(str(self.value), True, TEXT_WHITE)
        surface.blit(label, (self.rect.x + 5, self.rect.centery - label.get_height() // 2))
        surface.set_clip(clip)

        arrow = font.render("▾", True, TEXT_DIM)
        surface.blit(arrow, (self.rect.right - 14, self.rect.centery - arrow.get_height() // 2))

    def draw_open(self, surface, font):
        """Draw the flyout option list. Call AFTER everything else (and
        after clearing any clip rect) so it isn't cut off by the panel's
        scroll-region clip or drawn under later rows."""
        if not self.open:
            return
        mx, my = pygame.mouse.get_pos()
        rects = self._option_rects()
        list_rect = pygame.Rect(self.rect.x, self.rect.bottom,
                                 self.rect.width, len(rects) * self.ROW_H)
        pygame.draw.rect(surface, (24, 24, 32), list_rect)
        pygame.draw.rect(surface, ACCENT, list_rect, 1)
        for opt, r in zip(self.options, rects):
            hovered = r.collidepoint(mx, my)
            if hovered:
                pygame.draw.rect(surface, (0, 90, 160), r)
            elif opt == self.value:
                pygame.draw.rect(surface, (40, 40, 55), r)
            lbl = font.render(opt, True, TEXT_WHITE if (hovered or opt == self.value) else TEXT)
            surface.blit(lbl, (r.x + 6, r.centery - lbl.get_height() // 2))

    def handle_event(self, event):
        """Returns True if the value changed this event."""
        if event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
            if self.rect.collidepoint(event.pos):
                self.open = not self.open
                return False
            if self.open:
                for opt, r in zip(self.options, self._option_rects()):
                    if r.collidepoint(event.pos):
                        changed = opt != self.value
                        self.value = opt
                        self.open = False
                        return changed
                self.open = False
        return False


# ─── Toolbar ──────────────────────────────────────────────────────────────────

class Toolbar:
    """Top toolbar with tool buttons, play/stop, save/load, FPS.
    Laid out across two rows: row 1 is tools/world-objects/file/utility,
    row 2 is UI-widget add buttons."""
    
    TOOLS = ["Select", "Move", "Rotate", "Resize"]
    ROW_H = 28
    
    def __init__(self, rect):
        self.rect = pygame.Rect(rect)
        self.current_tool = "Select"
        self.is_playing = False
        self.font = None
        self.small_font = None
        self.buttons = {}
        self._built = False
        self._last_rect = None

    def set_rect(self, rect):
        nr = pygame.Rect(rect)
        if self._last_rect == nr:
            self.rect = nr
            return
        self.rect = nr
        self.buttons.clear()
        self._built = False
        self._last_rect = nr

    def _build_buttons(self):
        if self._built:
            return
        self._built = True

        row_h  = self.ROW_H
        btn_h  = row_h - 4
        y1     = self.rect.y + 4          # row 1 — tools, world objects, file/utility
        y2     = y1 + row_h               # row 2 — UI widgets

        # Local helper: each button's tint comes from a semantic family
        # pair (see TOOL_* constants) instead of a hardcoded RGB triple,
        # so related tools read as a group at a glance.
        def B(rect, label, family=TOOL_DEFAULT):
            return Button(rect, label, color=family[0], text_color=family[1])

        # ── Row 1 ────────────────────────────────────────────────────────────
        x = self.rect.x + 8
        tw = max(640, self.rect.width)
        base = tw / 1280.0
        tool_widths = {"Select": int(70*base), "Move": int(55*base), "Rotate": int(62*base), "Resize": int(65*base)}
        for tool in self.TOOLS:
            w = max(28, tool_widths.get(tool, int(60*base)))
            self.buttons[tool] = B((x, y1, w, btn_h), tool)
            x += w + 2

        x += 6  # separator gap

        self.buttons["Add Part"] = B((x, y1, 80, btn_h), "Part")
        x += 84
        self.buttons["Add Sprite"] = B((x, y1, 80, btn_h), "Sprite")
        x += 84
        self.buttons["Add Tile"] = B((x, y1, 62, btn_h), "Tiles", TOOL_GREEN)
        x += 66

        x += 8  # separator
        self.buttons["Delete"] = B((x, y1, 70, btn_h), "Delete", TOOL_RED)
        x += 74
        self.buttons["Dup"] = B((x, y1, 70, btn_h), "Dup")
        x += 74

        x += 8  # separator
        self.buttons["Snap"] = B((x, y1, 55, btn_h), "Snap")
        x += 58
        self.buttons["Assets"] = B((x, y1, 62, btn_h), "Assets", TOOL_BLUE)
        x += 66
        self.buttons["Anim"] = B((x, y1, 58, btn_h), "Anim", TOOL_GREEN)
        x += 62

        x += 8  # separator
        self.buttons["Save"] = B((x, y1, 55, btn_h), "Save", TOOL_GOLD)
        x += 58
        self.buttons["Load"] = B((x, y1, 55, btn_h), "Load")

        # Play/Stop pinned to the far right of row 1
        px = self.rect.right - 130
        self.buttons["Play"] = B((px, y1, 55, btn_h), "Play", TOOL_PLAY)
        self.buttons["Stop"] = B((px + 60, y1, 55, btn_h), "Stop", TOOL_STOP)

        # ── Row 2 — UI widgets, all grouped together ───────────────────────────
        x2 = self.rect.x + 8
        self.buttons["Add UIBtn"] = B((x2, y2, 72, btn_h), "Button", TOOL_BLUE)
        x2 += 76
        self.buttons["Add UILbl"] = B((x2, y2, 62, btn_h), "Label", TOOL_BLUE)
        x2 += 66
        self.buttons["Add UIBar"] = B((x2, y2, 58, btn_h), "Bar", TOOL_BLUE)
        x2 += 62
        self.buttons["Add UIImg"] = B((x2, y2, 62, btn_h), "Image", TOOL_BLUE)
        x2 += 66
        self.buttons["Add UISld"] = B((x2, y2, 64, btn_h), "Slider", TOOL_BLUE)
        x2 += 68
        self.buttons["Add UIInp"] = B((x2, y2, 62, btn_h), "Input", TOOL_BLUE)
        x2 += 66
        self.buttons["Add UICheck"] = B((x2, y2, 78, btn_h), "Check", TOOL_BLUE)
        x2 += 82
        self.buttons["Add UIDrop"] = B((x2, y2, 82, btn_h), "Dropdown", TOOL_BLUE)
        x2 += 86
        self.buttons["Add UIPanel"] = B((x2, y2, 68, btn_h), "Panel", TOOL_BLUE)
        x2 += 72
        self.buttons["Avatar"] = B((x2, y2, 68, btn_h), "Avatar", TOOL_BLUE)
        x2 += 72
        self.buttons["Avatar Anim"] = B((x2, y2, 92, btn_h), "Avatar Anim", TOOL_GREEN)
        x2 += 96
        self._row2_end_x = x2

        # ── Row 3 — everything that used to be a keyboard-only shortcut ────────
        y3 = y2 + row_h
        x3 = self.rect.x + 8

        self.buttons["Undo"] = B((x3, y3, 55, btn_h), "Undo")
        x3 += 58
        self.buttons["Redo"] = B((x3, y3, 55, btn_h), "Redo")
        x3 += 58

        x3 += 8
        self.buttons["Copy"] = B((x3, y3, 55, btn_h), "Copy")
        x3 += 58
        self.buttons["Paste"] = B((x3, y3, 58, btn_h), "Paste")
        x3 += 62
        self.buttons["Deselect"] = B((x3, y3, 74, btn_h), "Deselect")
        x3 += 78

        x3 += 8
        self.buttons["Group"] = B((x3, y3, 58, btn_h), "Group", TOOL_INDIGO)
        x3 += 62
        self.buttons["Ungroup"] = B((x3, y3, 72, btn_h), "Ungroup", TOOL_INDIGO)
        x3 += 76

        x3 += 8
        self.buttons["Script"] = B((x3, y3, 62, btn_h), "Script", TOOL_BLUE)
        x3 += 66
        self.buttons["Rig"] = B((x3, y3, 56, btn_h), "Rig", TOOL_PURPLE)
        x3 += 60
        self.buttons["TilePaint"] = B((x3, y3, 60, btn_h), "Paint", TOOL_TEAL)
        x3 += 64
        self.buttons["Prefabs"] = B((x3, y3, 68, btn_h), "Prefabs", TOOL_PURPLE)
        x3 += 72
        self.buttons["InputActions"] = B((x3, y3, 58, btn_h), "Input", TOOL_SLATE)
        x3 += 62
        self.buttons["Watch"] = B((x3, y3, 58, btn_h), "Watch", TOOL_SLATE)
        x3 += 62

        x3 += 8
        self.buttons["AI"] = B((x3, y3, 58, btn_h), "AI", TOOL_PURPLE)
        x3 += 62

        x3 += 8
        self.buttons["Projects"] = B((x3, y3, 72, btn_h), "Projects", TOOL_GOLD)
        x3 += 76
        self.buttons["Export"] = B((x3, y3, 78, btn_h), "Export", TOOL_GOLD)
        x3 += 82
        self._row3_end_x = x3

    def draw(self, surface, fps, snap_enabled):
        if not self.font:
            self.font = pygame.font.SysFont("Segoe UI", 12)
            self.small_font = pygame.font.SysFont("Segoe UI", 11)
        
        self._build_buttons()
        
        pygame.draw.rect(surface, PANEL, self.rect)
        pygame.draw.line(surface, ACCENT,
                         (self.rect.left, self.rect.bottom - 2),
                         (self.rect.right, self.rect.bottom - 2), 2)
        # Faint dividers between the three button rows
        row2_y = self.rect.y + 4 + self.ROW_H
        row3_y = row2_y + self.ROW_H
        pygame.draw.line(surface, BORDER,
                         (self.rect.left + 4, row2_y - 2),
                         (self.rect.right - 4, row2_y - 2))
        pygame.draw.line(surface, BORDER,
                         (self.rect.left + 4, row3_y - 2),
                         (self.rect.right - 4, row3_y - 2))
        
        # Update button states
        for name in self.TOOLS:
            self.buttons[name].active = (name == self.current_tool)
        self.buttons["Snap"].active = snap_enabled
        
        for name, btn in self.buttons.items():
            if name == "Stop" and not self.is_playing:
                continue
            if name == "Play" and self.is_playing:
                continue
            btn.draw(surface, self.font)
        
        # FPS display — right end of row 3, clear of every button
        fps_text = self.small_font.render(f"{fps:.0f} FPS", True, TEXT_DIM)
        row3_h = self.ROW_H - 4
        surface.blit(fps_text, (self.rect.right - fps_text.get_width() - 8,
                                 row3_y + row3_h // 2 - fps_text.get_height() // 2))

    def handle_event(self, event):
        """Returns action string or None."""
        self._build_buttons()
        for name, btn in self.buttons.items():
            if btn.handle_event(event):
                return name
        return None


# ─── Explorer Panel ───────────────────────────────────────────────────────────



# ─── Properties Panel ─────────────────────────────────────────────────────────

class PropertiesPanel:
    """Displays and edits properties of the selected object."""
    
    ROW_H = 26
    LABEL_W = 90
    
    def __init__(self, rect):
        self.rect = pygame.Rect(rect)
        self.font = None
        self.fields = {}          # property_name → InputField
        self._last_obj_id = None
        self.scroll_y = 0
        self.collapsed = False
        # When True the panel is docked under the right-dock tab bar (see
        # Engine._recompute_layout). The tab bar supplies the title and the
        # collapse toggle, so the panel draws no header of its own.
        self.embedded = False
        self.comp_scroll_y = 0    # scroll offset for the component-fields view
        
        # Properties and their display order
        self.prop_order = [
            "name", "x", "y", "width", "height", "center_x", "center_y",
            "color", "rotation", "z_index", "visible", "locked",
            "physics_enabled", "collidable",
        ]
        # Extra props shown only for Camera objects
        self._camera_props = [
            "follow_target", "follow_speed", "follow_offset_x", "follow_offset_y",
            "deadzone_w", "deadzone_h", "zoom", "zoom_speed",
            "bounds_enabled", "bounds_x", "bounds_y", "bounds_w", "bounds_h",
            "shake_decay",
        ]
        # Extra props shown for UI objects
        self._ui_base_props   = [
            "visible", "z_index", "alpha",
            "anchor_x", "anchor_y",
            "bg_color", "border_color", "border_width", "border_radius",
            "follow_target", "follow_anchor",
            "follow_offset_x", "follow_offset_y", "hide_when_target_hidden",
        ]
        self._ui_text_props   = ["text", "font_name", "font_size", "align",
                                 "text_color", "bold", "text_shadow",
                                 "shadow_color"]
        self._ui_button_props = ["color", "hover_color", "press_color", "on_click_fn",
                                 "bg_image_path", "bg_image_slice"]
        self._ui_bar_props    = ["value", "max_value", "low_color", "mid_color",
                                 "show_text", "direction", "font_name",
                                 "bold", "text_shadow"]
        self._ui_panel_props  = ["title", "title_color", "font_name", "bold", "draggable", "closeable",
                                 "padding", "gap", "layout", "clip_children",
                                 "show_shadow", "bg_image_path", "bg_image_slice"]
        self._ui_image_props  = ["image_path", "scale_mode"]
        self._ui_slider_props = ["value", "min_value", "max_value", "step",
                                 "on_change_fn", "font_name"]
        self._ui_input_props  = ["input_type", "value", "placeholder", "max_length",
                                 "min_value", "max_value", "focus_color",
                                 "on_change_fn", "on_submit_fn"]
        self._tilemap_props   = ["tile_size", "columns", "rows", "tileset_path"]

        # Properties with a fixed set of valid values get a real clickable
        # Dropdown instead of a free-text field (previously these just
        # showed a hint string like "left / center / right" underneath a
        # plain text box, requiring you to type an exact match by hand).
        self.CHOICE_FIELDS = {
            "anchor_x":   ["left", "center", "right"],
            "anchor_y":   ["top", "center", "bottom"],
            "layout":     ["free", "vbox", "hbox"],
            "direction":  ["horizontal", "vertical"],
            "scale_mode": ["stretch", "fit", "fill", "tile", "none"],
            "align":      ["left", "center", "right"],
            "font_name":  ["Segoe UI", "Arial", "Calibri", "Consolas",
                           "Courier New", "Comic Sans MS", "Georgia",
                           "Impact", "Times New Roman", "Trebuchet MS",
                           "Verdana"],
            "shape":      ["rectangle", "circle", "triangle", "hexagon"],
            "input_type": ["text", "number"],
            "follow_anchor": ["above", "center", "below"],
            "bold":         ["False", "True"],
            "text_shadow":  ["False", "True"],
        }
        self.dropdowns = {}   # property_name → Dropdown
        # Color controls all share one floating HSV picker.  Each swatch
        # registers a small setter while it is drawn, so object properties,
        # script props, and component fields behave identically.
        self._color_swatch_actions = []
        self._color_picker = None
        self._color_picker_surface = None
        self._color_picker_hue = None
        # ── Undo grouping for property edits ──────────────────────────────────
        # Property edits push a world snapshot (via _begin_prop_undo) so
        # Ctrl+Z / Ctrl+Y can undo them. The guard coalesces bursts of
        # commits for the SAME object+property into a single undo step
        # (e.g. typing a whole name, or scrub-dragging a color), by only
        # pushing once until a fresh input event resets the guard.
        self._undo_guard = None
        self._undo_dirty = True
        self._last_world = None

    def _note_undo_input(self, event):
        """Mark the undo guard as 'primed to push again'. Called on each
        new mouse/key event so consecutive edits to the same property after
        this event become a new undo step."""
        if event.type in (pygame.MOUSEBUTTONDOWN, pygame.MOUSEBUTTONUP,
                          pygame.KEYDOWN, pygame.MOUSEWHEEL):
            self._undo_dirty = True

    def _begin_prop_undo(self, obj, prop_key, world=None):
        """Push one undo snapshot before a property edit, grouped per
        (object, property) edit burst. `world` may be None when no live
        world reference is available (e.g. pure panel tests)."""
        if world is None:
            world = self._last_world
        if world is None:
            return
        key = (obj.id, prop_key)
        if self._undo_dirty or self._undo_guard != key:
            world._push_undo()
            self._undo_guard = key
        self._undo_dirty = False

    def _apply_color_undo(self, obj, prop, rgb, dict_meta=None):
        """Undo-aware setter for the floating color picker's swatches. The
        whole scrub-drag groups into ONE undo step (MOUSEMOTION does not
        reset the guard), while a fresh click opens a fresh step."""
        self._begin_prop_undo(obj, prop, self._last_world)
        if dict_meta is not None:
            dict_meta["value"] = tuple(rgb)
        else:
            setattr(obj, prop, tuple(rgb))

    @staticmethod
    def _rgb(value):
        """Return a safe, opaque RGB tuple from an editor color value."""
        try:
            return tuple(max(0, min(255, int(c))) for c in value[:3])
        except (TypeError, ValueError):
            return (128, 128, 128)

    def _open_color_picker(self, value, setter):
        r, g, b = self._rgb(value)
        h, s, v = colorsys.rgb_to_hsv(r / 255, g / 255, b / 255)
        self._color_picker = {"h": h, "s": s, "v": v, "setter": setter,
                              "dragging": None}

    def _picker_rgb(self):
        picker = self._color_picker
        return tuple(round(c * 255) for c in colorsys.hsv_to_rgb(
            picker["h"], picker["s"], picker["v"]))

    def _apply_picker_color(self):
        if self._color_picker:
            self._color_picker["setter"](self._picker_rgb())

    def _draw_color_picker(self, surface):
        """Draw the shared HSV popover after the inspector content."""
        if not self._color_picker:
            return
        p = self._color_picker
        width, height = 214, 226
        x = self.rect.left - width - 8
        if x < 4:
            x = self.rect.right + 8
        y = max(4, min(self.rect.top + 28, surface.get_height() - height - 4))
        box = pygame.Rect(x, y, width, height)
        sv = pygame.Rect(x + 10, y + 30, 160, 160)
        hue = pygame.Rect(sv.right + 10, sv.y, 16, sv.height)
        close = pygame.Rect(box.right - 23, box.y + 5, 17, 17)
        p.update({"box": box, "sv_rect": sv, "hue_rect": hue, "close_rect": close})

        pygame.draw.rect(surface, (30, 31, 40), box, border_radius=6)
        pygame.draw.rect(surface, ACCENT, box, 1, border_radius=6)
        title = self.font.render("Color", True, TEXT)
        surface.blit(title, (box.x + 10, box.y + 7))
        pygame.draw.rect(surface, (90, 45, 50) if close.collidepoint(pygame.mouse.get_pos()) else BTN,
                         close, border_radius=3)
        xmark = self.font.render("x", True, TEXT)
        surface.blit(xmark, (close.centerx - xmark.get_width() // 2,
                              close.centery - xmark.get_height() // 2))

        # Cache the saturation/value plane until hue changes.
        hue_key = round(p["h"], 4)
        if self._color_picker_surface is None or self._color_picker_hue != hue_key:
            plane = pygame.Surface(sv.size)
            for px in range(sv.width):
                sat = px / (sv.width - 1)
                for py in range(sv.height):
                    val = 1 - py / (sv.height - 1)
                    rgb = colorsys.hsv_to_rgb(p["h"], sat, val)
                    plane.set_at((px, py), tuple(round(c * 255) for c in rgb))
            self._color_picker_surface = plane
            self._color_picker_hue = hue_key
        surface.blit(self._color_picker_surface, sv.topleft)
        for py in range(hue.height):
            rgb = colorsys.hsv_to_rgb(py / (hue.height - 1), 1, 1)
            pygame.draw.line(surface, tuple(round(c * 255) for c in rgb),
                             (hue.x, hue.y + py), (hue.right - 1, hue.y + py))
        pygame.draw.rect(surface, (210, 215, 230), sv, 1)
        pygame.draw.rect(surface, (210, 215, 230), hue, 1)
        sx = sv.x + round(p["s"] * (sv.width - 1))
        sy = sv.y + round((1 - p["v"]) * (sv.height - 1))
        pygame.draw.circle(surface, (255, 255, 255), (sx, sy), 5, 1)
        pygame.draw.circle(surface, (0, 0, 0), (sx, sy), 4, 1)
        hy = hue.y + round(p["h"] * (hue.height - 1))
        pygame.draw.rect(surface, (255, 255, 255), (hue.x - 2, hy - 2, hue.width + 4, 4), 1)
        rgb = self._picker_rgb()
        preview = pygame.Rect(x + 10, y + 199, 22, 16)
        pygame.draw.rect(surface, rgb, preview, border_radius=3)
        pygame.draw.rect(surface, (160, 165, 185), preview, 1, border_radius=3)
        text = self.font.render("#%02X%02X%02X   %d, %d, %d" % (*rgb, *rgb), True, TEXT_DIM)
        surface.blit(text, (preview.right + 8, preview.centery - text.get_height() // 2))

    def _handle_color_picker_event(self, event):
        """Consume popover input and update the selected color live."""
        p = self._color_picker
        if not p:
            return False
        if event.type == pygame.MOUSEMOTION and p.get("dragging"):
            pos = event.pos
        elif event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
            pos = event.pos
            if p["close_rect"].collidepoint(pos):
                self._color_picker = None
                return True
            if p["sv_rect"].collidepoint(pos): p["dragging"] = "sv"
            elif p["hue_rect"].collidepoint(pos): p["dragging"] = "hue"
            elif not p["box"].collidepoint(pos):
                self._color_picker = None
                return False
            else:
                return True
        elif event.type == pygame.MOUSEBUTTONUP and event.button == 1:
            p["dragging"] = None
            return True
        else:
            return False
        if p["dragging"] == "sv":
            p["s"] = max(0, min(1, (pos[0] - p["sv_rect"].x) / (p["sv_rect"].width - 1)))
            p["v"] = max(0, min(1, 1 - (pos[1] - p["sv_rect"].y) / (p["sv_rect"].height - 1)))
        else:
            p["h"] = max(0, min(1, (pos[1] - p["hue_rect"].y) / (p["hue_rect"].height - 1)))
        self._apply_picker_color()
        return True

    def _format_value(self, prop, val):
        """Format a property value for display in the input field."""
        if isinstance(val, tuple):
            return ",".join(str(int(v)) for v in val)
        return str(val)

    def _prop_hint(self, prop):
        """Return a small hint string shown next to choice fields."""
        hints = {
            "anchor_x":   "left / center / right",
            "anchor_y":   "top / center / bottom",
            "layout":     "free / vbox / hbox",
            "direction":  "horizontal / vertical",
            "scale_mode": "stretch / fit / fill / tile / none",
            "align":      "left / center / right",
        }
        return hints.get(prop, "")

    def _get_props(self, obj):
        """Return the property list for this object type."""
        from ui_objects import is_ui_type
        if obj and obj.object_type == "Camera":
            return self.prop_order + self._camera_props
        if obj and is_ui_type(obj.object_type):
            base = ["name", "x", "y", "width", "height", "locked"]
            base += self._ui_base_props
            ot = obj.object_type
            if ot == "UIPanel":
                extra = self._ui_panel_props
            elif ot == "UIButton":
                extra = self._ui_text_props + self._ui_button_props
            elif ot == "UILabel":
                extra = self._ui_text_props + ["wrap"]
            elif ot == "UIBar":
                extra = self._ui_bar_props
            elif ot == "UIImage":
                extra = self._ui_image_props
            elif ot == "UISlider":
                extra = self._ui_slider_props + ["text_color", "bold", "text_shadow"]
            elif ot == "UIInput":
                extra = (self._ui_input_props + ["text_color", "font_name",
                                                 "font_size", "bold", "text_shadow"])
            elif ot == "UICheckbox":
                extra = self._ui_text_props + ["value", "on_change_fn", "color"]
            elif ot == "UIDropdown":
                extra = ["options_text", "value", "on_change_fn", "font_name",
                         "font_size", "text_color"]
            else:
                extra = self._ui_text_props
            # Only show props the object actually has
            return base + [p for p in extra if hasattr(obj, p)]
        if obj and obj.object_type == "Part":
            return self.prop_order + ["shape"]
        if obj and obj.object_type == "Tilemap":
            return self.prop_order + self._tilemap_props
        return self.prop_order

    def _rebuild_fields(self, obj):
        """Rebuild input fields for a newly selected object."""
        self._last_obj_id = obj.id if obj else None
        self.fields = {}
        self.dropdowns = {}
        if not obj:
            return
        banner_h = self._prefab_banner_h(obj)
        for prop in self._get_props(obj):
            val = getattr(obj, prop, "")
            x = self.rect.x + self.LABEL_W + 4
            idx = self._get_props(obj).index(prop)
            y = self.rect.y + self._hdr_h() + 6 + banner_h + idx * self.ROW_H - self.scroll_y
            w = self.rect.width - self.LABEL_W - 12
            if prop in self.CHOICE_FIELDS:
                self.dropdowns[prop] = Dropdown((x, y, w, 20), self.CHOICE_FIELDS[prop],
                                                 self._format_value(prop, val))
            else:
                self.fields[prop] = InputField((x, y, w, 20), self._format_value(prop, val))

    def _prefab_banner_h(self, obj):
        """Extra header height reserved for the prefab-instance banner
        (name + Update/Unlink buttons), 0 if obj isn't a prefab instance."""
        return 20 if obj and getattr(obj, "prefab_name", None) else 0

    def _hdr_h(self):
        """Height of the panel's own title row. Zero when embedded under the
        right-dock tab bar, which draws the title/toggle instead."""
        return 0 if self.embedded else 24

    def _toggle_rect(self):
        return pygame.Rect(self.rect.right - 20, self.rect.y + 3, 16, 18)

    def draw(self, surface, obj, is_playing=False, world=None):
        if not self.font:
            self.font = pygame.font.SysFont("Segoe UI", 12)
        if world is not None:
            self._last_world = world
        self._color_swatch_actions = []
        
        pygame.draw.rect(surface, PANEL_DARK, self.rect)

        hdr_h = self._hdr_h()
        header = pygame.Rect(self.rect.x, self.rect.y, self.rect.width, hdr_h)

        # When embedded under the right-dock tab bar, that bar *is* our title
        # row and collapse toggle — so draw neither here.
        if hdr_h:
            pygame.draw.rect(surface, PANEL, header)
            pygame.draw.line(surface, ACCENT, (self.rect.left, self.rect.top),
                             (self.rect.right, self.rect.top), 2)
            pygame.draw.line(surface, BORDER, (self.rect.left, header.bottom),
                             (self.rect.right, header.bottom))
            ht = self.font.render("Properties", True, TEXT)
            surface.blit(ht, (self.rect.x + 8, header.centery - ht.get_height() // 2))

        # In Play mode this panel is a live Runtime Inspector. Saving is an
        # explicit action so temporary experimentation still resets on Stop.
        self._runtime_save_r = None
        if is_playing:
            save_r = pygame.Rect(self.rect.right - 88, self.rect.y + 3, 62, 18)
            pygame.draw.rect(surface, (46, 130, 84) if save_r.collidepoint(pygame.mouse.get_pos())
                             else (24, 62, 40), save_r, border_radius=3)
            sl = self.font.render("Save Live", True, (150, 255, 180))
            surface.blit(sl, (save_r.centerx - sl.get_width() // 2,
                              save_r.centery - sl.get_height() // 2))
            self._runtime_save_r = save_r

        if hdr_h:
            arrow = "▸" if self.collapsed else "▾"
            tr = self._toggle_rect()
            pygame.draw.rect(surface, BTN_HOVER if tr.collidepoint(pygame.mouse.get_pos()) else BTN,
                             tr, border_radius=3)
            al = self.font.render(arrow, True, TEXT)
            surface.blit(al, (tr.centerx - al.get_width()//2, tr.centery - al.get_height()//2))

        if self.collapsed:
            pygame.draw.rect(surface, BORDER, self.rect, 1)
            return

        if not obj:
            msg = self.font.render("No object selected", True, TEXT_DIM)
            surface.blit(msg, (self.rect.x + 10, self.rect.y + hdr_h + 16))
            pygame.draw.rect(surface, BORDER, self.rect, 1)
            return

        # Rebuild if new object selected
        if obj.id != self._last_obj_id:
            self._rebuild_fields(obj)

        banner_h = self._prefab_banner_h(obj)
        self._prefab_update_r = None
        self._prefab_unlink_r = None
        if banner_h:
            banner_r = pygame.Rect(self.rect.x, header.bottom, self.rect.width, banner_h)
            pygame.draw.rect(surface, TOOL_PURPLE[0], banner_r)
            pygame.draw.line(surface, TOOL_PURPLE[1], (banner_r.x, banner_r.bottom - 1),
                             (banner_r.right, banner_r.bottom - 1))
            mx, my = pygame.mouse.get_pos()
            upd_r = pygame.Rect(banner_r.right - 40, banner_r.y + 1, 18, 18)
            unl_r = pygame.Rect(banner_r.right - 20, banner_r.y + 1, 18, 18)
            pygame.draw.rect(surface, (50, 90, 60) if upd_r.collidepoint(mx, my) else (35, 65, 42),
                             upd_r, border_radius=3)
            ul = self.font.render("🔄", True, (150, 255, 170))
            surface.blit(ul, (upd_r.centerx - ul.get_width() // 2, upd_r.centery - ul.get_height() // 2))
            pygame.draw.rect(surface, (90, 50, 50) if unl_r.collidepoint(mx, my) else (65, 35, 35),
                             unl_r, border_radius=3)
            xl2 = self.font.render("⛓", True, (255, 160, 160))
            surface.blit(xl2, (unl_r.centerx - xl2.get_width() // 2, unl_r.centery - xl2.get_height() // 2))
            self._prefab_update_r = upd_r
            self._prefab_unlink_r = unl_r

            tiny_font = pygame.font.SysFont("Segoe UI", 10)
            pl = tiny_font.render(f"🧩 {obj.prefab_name}", True, (210, 190, 255))
            old_clip = surface.get_clip()
            surface.set_clip(pygame.Rect(banner_r.x + 6, banner_r.y, banner_r.width - 82, banner_r.height))
            surface.blit(pl, (banner_r.x + 6, banner_r.centery - pl.get_height() // 2))
            surface.set_clip(old_clip)

        # Update field positions and values (keep in sync)
        surface.set_clip(pygame.Rect(self.rect.x, self.rect.y + hdr_h + banner_h,
                                      self.rect.width, self.rect.height - hdr_h - banner_h))

        for idx, prop in enumerate(self._get_props(obj)):
            y = self.rect.y + hdr_h + 4 + banner_h + idx * self.ROW_H - self.scroll_y
            if y < self.rect.y + hdr_h + banner_h or y > self.rect.bottom:
                continue
            
            # Label
            label = self.font.render(prop, True, TEXT_DIM)
            surface.blit(label, (self.rect.x + 6, y + 4))

            if prop not in self.CHOICE_FIELDS:
                # Hint for choice fields (only applies to non-dropdown choice
                # props, if any remain)
                hint = self._prop_hint(prop)
                if hint:
                    hf = pygame.font.SysFont("Segoe UI", 9)
                    hs = hf.render(hint, True, (70, 90, 120))
                    surface.blit(hs, (self.rect.x + 6, y + 15))
            
            # Separator line
            pygame.draw.line(surface, BORDER,
                             (self.rect.x, y + self.ROW_H - 1),
                             (self.rect.right, y + self.ROW_H - 1))
            
            # Update and draw field / dropdown
            if prop in self.dropdowns:
                dd = self.dropdowns[prop]
                dd.rect.y = y + 3
                dd.rect.x = self.rect.x + self.LABEL_W + 2
                dd.rect.width = self.rect.width - self.LABEL_W - 10
                if not dd.open:
                    current = self._format_value(prop, getattr(obj, prop, ""))
                    if current in dd.options:
                        dd.value = current
                dd.draw(surface, self.font)
            elif prop in self.fields:
                field = self.fields[prop]
                value = getattr(obj, prop, "")
                is_color = isinstance(value, tuple) and len(value) >= 3
                # Update position (in case of scroll)
                field.rect.y = y + 3
                field.rect.x = self.rect.x + self.LABEL_W + (28 if is_color else 2)
                field.rect.width = self.rect.width - self.LABEL_W - (36 if is_color else 10)
                # If not focused, sync value from object
                if not field.focused:
                    field.value = self._format_value(prop, value)
                if is_color:
                    swatch_r = pygame.Rect(self.rect.x + self.LABEL_W + 2, y + 3, 22, 20)
                    pygame.draw.rect(surface, self._rgb(value), swatch_r, border_radius=3)
                    pygame.draw.rect(surface, (110, 120, 145), swatch_r, 1, border_radius=3)
                    self._color_swatch_actions.append((swatch_r, value,
                        lambda rgb, o=obj, p=prop: self._apply_color_undo(o, p, rgb)))
                field.draw(surface, self.font)

        surface.set_clip(None)

        # Draw any open dropdown's flyout list LAST, above everything else,
        # so it isn't clipped by the scroll region or hidden behind later rows
        for dd in self.dropdowns.values():
            if dd.open:
                dd.draw_open(surface, self.font)

        # ── For UI objects: show Edit Script button (they have no component system) ──
        from ui_objects import is_ui_type
        if is_ui_type(obj.object_type):
            btn_h = 26
            btn_rect = pygame.Rect(self.rect.x + 6, self.rect.bottom - btn_h - 6,
                                   self.rect.width - 12, btn_h)
            mx, my = pygame.mouse.get_pos()
            btn_hover  = btn_rect.collidepoint(mx, my)
            has_script = bool(getattr(obj, "script", "").strip())
            btn_color  = (30, 90, 30) if has_script else BTN
            if btn_hover:
                btn_color = (50, 130, 50) if has_script else BTN_HOVER
            pygame.draw.rect(surface, btn_color, btn_rect, border_radius=4)
            pygame.draw.rect(surface, ACCENT if has_script else BORDER, btn_rect, 1, border_radius=4)
            lbl_text = "📜  Edit Script" if has_script else "✎  Add Script"
            lbl = self.font.render(lbl_text, True, (120, 255, 120) if has_script else TEXT)
            surface.blit(lbl, (btn_rect.centerx - lbl.get_width() // 2,
                                btn_rect.centery - lbl.get_height() // 2))
            self._script_btn_rect = btn_rect
        else:
            # World objects script via a legacy F2 obj.script field too.
            # Surface it whenever one exists so a script written with F2
            # is never invisible in the inspector (components still own
            # scripts they add themselves via their own Edit Script rows).
            has_script = bool(getattr(obj, "script", "").strip())
            if has_script:
                btn_h = 26
                btn_rect = pygame.Rect(self.rect.x + 6, self.rect.bottom - btn_h - 6,
                                       self.rect.width - 12, btn_h)
                mx, my = pygame.mouse.get_pos()
                btn_hover  = btn_rect.collidepoint(mx, my)
                btn_color  = (30, 90, 30)
                if btn_hover:
                    btn_color = (50, 130, 50)
                pygame.draw.rect(surface, btn_color, btn_rect, border_radius=4)
                pygame.draw.rect(surface, ACCENT, btn_rect, 1, border_radius=4)
                lbl = self.font.render("📜  Edit Script", True, (120, 255, 120))
                surface.blit(lbl, (btn_rect.centerx - lbl.get_width() // 2,
                                   btn_rect.centery - lbl.get_height() // 2))
                self._script_btn_rect = btn_rect
            else:
                self._script_btn_rect = None

        # ── Object props (declared via prop() in any script/component) ────────────
        # Like Unity's Inspector: these show up and are editable as soon as
        # your script declares them, WITHOUT needing to press Play first —
        # edits here become the object's starting values. Once Play is
        # running, the script itself owns the values (they may change every
        # frame), so this becomes a read-only live view instead.
        if not is_ui_type(obj.object_type):
            if not is_playing:
                self._sync_declared_props(obj, world)
                props = self._visible_props(obj)
            else:
                props = getattr(obj, "props", {}) or {}
            if props:
                # Script props are intentionally live-editable in Play mode;
                # this makes tuning a running game immediate.
                self._draw_script_props(surface, obj, props, editable=True)

        pygame.draw.rect(surface, BORDER, self.rect, 1)
        self._draw_color_picker(surface)

    def _sync_declared_props(self, obj, world=None):
        """Statically scan this object's script(s) for prop() declarations
        and merge them into obj.props — adding any newly-declared ones at
        their default value, and refreshing type/label for existing ones,
        WITHOUT touching a value you've already set. This is what makes
        props appear and be editable before Play has ever run."""
        from scripting import extract_prop_declarations
        texts = []
        legacy = getattr(obj, "script", "")
        if legacy and legacy.strip():
            texts.append(legacy)
        for comp in getattr(obj, "components", []):
            if comp.comp_type == "Script" and getattr(comp, "script", "").strip():
                texts.append(comp.script)
            elif comp.comp_type == "Behavior":
                from behavior_assets import find_behavior_asset, load_behavior
                asset = find_behavior_asset(world or self._last_world,
                                            comp.behavior_name)
                source = asset.script if asset is not None else load_behavior(
                    comp.behavior_name, world or self._last_world)
                if source and source.strip():
                    texts.append(source)

        declared = {}
        for text in texts:
            declared.update(extract_prop_declarations(text))

        if not hasattr(obj, "props") or obj.props is None:
            obj.props = {}
        for key, meta in declared.items():
            if key not in obj.props:
                obj.props[key] = meta
            else:
                obj.props[key]["label"] = meta["label"]
                obj.props[key]["type"]  = meta["type"]

        self._declared_prop_keys = list(declared.keys())

    def _visible_props(self, obj):
        """The props to actually show: while stopped, only ones currently
        declared in the script (so a prop you deleted from the script
        stops appearing); while playing, whatever the running script has
        populated (which may include ones added dynamically at runtime)."""
        all_props = getattr(obj, "props", {}) or {}
        keys = getattr(self, "_declared_prop_keys", None)
        if keys is None:
            return all_props
        return {k: all_props[k] for k in keys if k in all_props}

    def _draw_script_props(self, surface, obj, props, editable=True):
        """Draw this object's script properties (declared via prop() in its
        script). When editable (Play is NOT running), these behave like
        Unity Inspector fields — real InputFields/toggles you can set as
        starting values. While Play IS running, the script owns the values
        and may change them every frame, so this becomes a read-only view."""
        if not self.font:
            return

        # Section starts above the Edit Script button
        btn_h  = 26
        sec_bottom = self.rect.bottom - btn_h - 10
        n      = len(props)
        sec_h  = n * self.ROW_H + 22
        sec_y  = sec_bottom - sec_h

        # Background band
        sec_rect = pygame.Rect(self.rect.x, sec_y, self.rect.width, sec_h)
        pygame.draw.rect(surface, (28, 28, 38), sec_rect)
        pygame.draw.line(surface, (70, 70, 100), (self.rect.x, sec_y),
                         (self.rect.right, sec_y))

        # Header
        title = "▸ Script Properties" if editable else "▸ Script Properties (live, read-only)"
        hdr = self.font.render(title, True, (130, 160, 255))
        surface.blit(hdr, (self.rect.x + 6, sec_y + 4))

        old_clip = surface.get_clip()
        surface.set_clip(pygame.Rect(self.rect.x, sec_y + 20,
                                      self.rect.width, sec_h - 20))

        if editable and not hasattr(self, "_prop_fields"):
            self._prop_fields = {}
        if editable and not hasattr(self, "_prop_toggles"):
            self._prop_toggles = {}

        for i, (key, meta) in enumerate(props.items()):
            y = sec_y + 22 + i * self.ROW_H
            ptype = meta.get("type", "str")
            label = meta.get("label", key)
            value = meta.get("value")

            # Label
            lbl = self.font.render(label, True, (140, 160, 220))
            surface.blit(lbl, (self.rect.x + 6, y + 4))

            fx = self.rect.x + self.LABEL_W + 2
            fw = self.rect.width - self.LABEL_W - 10
            field_key = f"__prop_{obj.id}_{key}"

            if not editable:
                row_r = pygame.Rect(fx, y + 3, fw, 18)
                pygame.draw.rect(surface, (24, 24, 32), row_r, border_radius=3)
                pygame.draw.rect(surface, (55, 55, 75), row_r, 1, border_radius=3)
                if ptype == "bool":
                    is_true = bool(value)
                    text = "True ✓" if is_true else "False ✗"
                    color = (100, 220, 100) if is_true else (200, 120, 120)
                elif ptype == "color":
                    try:
                        swatch_col = tuple(int(c) for c in value[:3])
                    except Exception:
                        swatch_col = (128, 128, 128)
                    swatch_r = pygame.Rect(fx + 3, y + 5, 14, 14)
                    pygame.draw.rect(surface, swatch_col, swatch_r, border_radius=2)
                    pygame.draw.rect(surface, (80, 80, 120), swatch_r, 1, border_radius=2)
                    try:
                        text = ",".join(str(int(c)) for c in value[:3])
                    except Exception:
                        text = str(value)
                    vl = self.font.render(text, True, TEXT_DIM)
                    surface.blit(vl, (fx + 22, row_r.centery - vl.get_height() // 2))
                    continue
                else:
                    text = str(value)
                    color = TEXT_DIM
                vl = self.font.render(text, True, color)
                surface.blit(vl, (fx + 6, row_r.centery - vl.get_height() // 2))
                continue

            # ── Editable (Play is not running) ──────────────────────────────
            if ptype == "bool":
                toggle_r = pygame.Rect(fx, y + 3, fw, 18)
                is_true  = bool(value)
                tc = (30, 90, 30) if is_true else (60, 30, 30)
                pygame.draw.rect(surface, tc, toggle_r, border_radius=3)
                pygame.draw.rect(surface, (80, 80, 120), toggle_r, 1, border_radius=3)
                tl = self.font.render("True ✓" if is_true else "False ✗", True,
                                      (100, 255, 100) if is_true else (200, 100, 100))
                surface.blit(tl, (toggle_r.centerx - tl.get_width()//2,
                                   toggle_r.centery - tl.get_height()//2))
                self._prop_toggles[field_key] = (toggle_r, obj, key)

            elif ptype == "color":
                swatch_r = pygame.Rect(fx, y+3, 24, 18)
                try:
                    swatch_col = tuple(int(c) for c in value[:3])
                    pygame.draw.rect(surface, swatch_col, swatch_r, border_radius=3)
                except Exception:
                    pygame.draw.rect(surface, (128,128,128), swatch_r, border_radius=3)
                pygame.draw.rect(surface, (80,80,120), swatch_r, 1, border_radius=3)
                self._color_swatch_actions.append((swatch_r, value,
                    lambda rgb, m=meta: self._apply_color_undo(obj, ("prop", key), rgb, m)))
                if field_key not in self._prop_fields:
                    try:
                        display = ",".join(str(int(c)) for c in value[:3])
                    except Exception:
                        display = str(value)
                    self._prop_fields[field_key] = InputField(
                        (fx+28, y+3, fw-30, 18), display)
                field = self._prop_fields[field_key]
                field.rect = pygame.Rect(fx+28, y+3, fw-30, 18)
                if not field.focused:
                    try:
                        field.value = ",".join(str(int(c)) for c in value[:3])
                    except Exception:
                        pass
                field.draw(surface, self.font)

            else:
                if field_key not in self._prop_fields:
                    self._prop_fields[field_key] = InputField(
                        (fx, y+3, fw, 18), str(value))
                field = self._prop_fields[field_key]
                field.rect = pygame.Rect(fx, y+3, fw, 18)
                if not field.focused:
                    field.value = str(value)
                field.draw(surface, self.font)

        surface.set_clip(old_clip)

    def _handle_prop_events(self, event, obj, world=None):
        """Handle edits to script property fields (only relevant while Play
        is NOT running — see draw()'s editable flag). Returns True if a
        prop changed."""
        if not hasattr(obj, "props") or not obj.props:
            return False

        if event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
            for fkey, (toggle_r, tobj, pkey) in getattr(self, "_prop_toggles", {}).items():
                if tobj is obj and toggle_r.collidepoint(event.pos):
                    self._begin_prop_undo(obj, ("prop", pkey), world)
                    obj.props[pkey]["value"] = not obj.props[pkey]["value"]
                    return True

        changed = False
        for key, meta in obj.props.items():
            ptype = meta.get("type", "str")
            if ptype == "bool":
                continue
            field_key = f"__prop_{obj.id}_{key}"
            field = getattr(self, "_prop_fields", {}).get(field_key)
            if not field:
                continue
            was_changed = field.handle_event(event)
            if was_changed and not field.focused:
                try:
                    self._begin_prop_undo(obj, ("prop", key), world)
                    if ptype == "int":
                        obj.props[key]["value"] = int(float(field.value))
                    elif ptype == "float":
                        obj.props[key]["value"] = float(field.value)
                    elif ptype == "color":
                        parts = [max(0, min(255, int(float(p.strip()))))
                                 for p in field.value.split(",")]
                        obj.props[key]["value"] = tuple(parts)
                    else:
                        obj.props[key]["value"] = field.value
                    changed = True
                except (ValueError, TypeError):
                    pass
        return changed

    def handle_event(self, event, obj, world=None):
        """Apply edits to object. Returns (prop, value), 'open_script', or None."""
        if self.collapsed:
            return None
        if not obj:
            return None
        self._last_world = world
        self._note_undo_input(event)

        if obj.id != self._last_obj_id:
            self._rebuild_fields(obj)

        if self._handle_color_picker_event(event):
            return None
        if event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
            for swatch_r, value, setter in self._color_swatch_actions:
                if swatch_r.collidepoint(event.pos):
                    self._open_color_picker(value, setter)
                    return None

        # Handle script property fields (edits are only wired up while
        # Play isn't running — see draw()'s editable flag)
        self._handle_prop_events(event, obj, world)

        if event.type == pygame.MOUSEBUTTONDOWN and self.rect.collidepoint(event.pos):
            if event.button == 4:
                self.scroll_y = max(0, self.scroll_y - self.ROW_H)
                self._rebuild_fields(obj)
            elif event.button == 5:
                max_scroll = max(0, len(self._get_props(obj)) * self.ROW_H - (self.rect.height - 30))
                self.scroll_y = min(max_scroll, self.scroll_y + self.ROW_H)
                self._rebuild_fields(obj)
            elif event.button == 1:
                if getattr(self, "_runtime_save_r", None) and self._runtime_save_r.collidepoint(event.pos):
                    return "save_runtime_changes"
                btn = getattr(self, "_script_btn_rect", None)
                if btn and btn.collidepoint(event.pos):
                    return "open_script"
                if getattr(self, "_prefab_update_r", None) and self._prefab_update_r.collidepoint(event.pos):
                    return "update_prefab"
                if getattr(self, "_prefab_unlink_r", None) and self._prefab_unlink_r.collidepoint(event.pos):
                    return "unlink_prefab"

        for prop, dd in self.dropdowns.items():
            changed = dd.handle_event(event)
            if changed:
                self._apply_prop(obj, prop, dd.value, world=world)
                return (prop, dd.value)
        # Once any dropdown consumed this click (opened/closed it), don't
        # also let it fall through to a text field underneath.
        if event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
            if any(dd.rect.collidepoint(event.pos) for dd in self.dropdowns.values()):
                return None

        for prop, field in self.fields.items():
            changed = field.handle_event(event)
            if changed and not field.focused:
                self._apply_prop(obj, prop, field.value, world=world)
                return (prop, field.value)
        return None

    def _apply_prop(self, obj, prop, value, world=None):
        """Safely coerce and apply a property value to the object."""
        STRING_CHOICE = {
            "anchor_x", "anchor_y", "layout", "direction",
            "scale_mode", "align", "on_click_fn", "on_change_fn",
        }
        self._begin_prop_undo(obj, prop, world)
        try:
            if prop == "name" and value.strip():
                old_name = obj.name
                new_name = value.strip()
                # Update parent panel's children list if this is a UI child
                if world and hasattr(obj, "parent_panel") and obj.parent_panel:
                    panel = next((o for o in world.objects
                                  if o.name == obj.parent_panel
                                  and hasattr(o, "children")), None)
                    if panel and old_name in panel.children:
                        idx = panel.children.index(old_name)
                        panel.children[idx] = new_name
                # Also update a world-hierarchy parent's children list (see
                # world.reparent) — same idea, different mechanism from the
                # UI parent_panel case above.
                parent = getattr(obj, "parent", None)
                if parent is not None and hasattr(parent, "children") and old_name in parent.children:
                    idx = parent.children.index(old_name)
                    parent.children[idx] = new_name
                    if hasattr(parent, "child_local") and old_name in parent.child_local:
                        parent.child_local[new_name] = parent.child_local.pop(old_name)
                obj.name = new_name
                return
            if prop in STRING_CHOICE:
                setattr(obj, prop, value.strip())
                return
            current = getattr(obj, prop)
            if isinstance(current, bool):
                setattr(obj, prop, value.lower() in ("true", "1", "yes"))
            elif isinstance(current, tuple):
                clean = value.strip().strip("()")
                parts = [int(float(p.strip())) for p in clean.split(",")]
                parts = [max(0, min(255, p)) for p in parts]
                setattr(obj, prop, tuple(parts))
            elif isinstance(current, int):
                setattr(obj, prop, int(float(value)))
            elif isinstance(current, float):
                setattr(obj, prop, float(value))
            elif isinstance(current, str):
                setattr(obj, prop, value)
        except (ValueError, TypeError):
            pass

    # ── Component view ────────────────────────────────────────────────────────

    def draw_component(self, surface, obj, comp, world=None, is_playing=False):
        """Draw properties for any component type."""
        if world is not None:
            self._last_world = world
        if not self.font:
            self.font = pygame.font.SysFont("Segoe UI", 12)
        self._color_swatch_actions = []

        if id(comp) != getattr(self, "_last_comp_id", None):
            self.comp_scroll_y = 0
            self._last_comp_id = id(comp)

        pygame.draw.rect(surface, PANEL_DARK, self.rect)
        from components import COMPONENT_COLORS, COMPONENT_ICONS, ScriptComponent

        ct   = comp.comp_type
        col  = COMPONENT_COLORS.get(ct, (150,150,150))
        icon = COMPONENT_ICONS.get(ct, "⚙")
        self._rig_editor_btn_r = None
        self._comp_script_btn_r = None
        self._particle_preview_r = None

        # Header (suppressed when embedded under the right-dock tab bar)
        hdr_h = self._hdr_h()
        header = pygame.Rect(self.rect.x, self.rect.y, self.rect.width, hdr_h)
        if hdr_h:
            pygame.draw.rect(surface, (25,25,35), header)
            pygame.draw.line(surface, col, (self.rect.left, header.bottom),
                             (self.rect.right, header.bottom), 2)
            ht = self.font.render(f"{icon} {comp.name}   [{obj.name}]  — {ct}", True,
                                  tuple(min(255,c+60) for c in col))
            surface.blit(ht, (self.rect.x+6, header.centery - ht.get_height()//2))

        mx, my = pygame.mouse.get_pos()
        y = self.rect.y + hdr_h + 6

        if not hasattr(self,"_comp_fields"): self._comp_fields={}
        if not hasattr(self,"_comp_toggles"): self._comp_toggles={}

        if ct == "Behavior":
            self._sync_declared_props(obj, world)

        # In-editor particle preview toggle (Particles components only) —
        # lets you watch the emitter live in edit mode without pressing Play.
        if ct == "Particles":
            active = bool(getattr(self, "particle_preview_active", False))
            pr = pygame.Rect(self.rect.x + 6, y, self.rect.width - 12, 22)
            pc = (40, 60, 90) if active else (58, 34, 34)
            if pr.collidepoint(mx, my): pc = tuple(min(255, c + 20) for c in pc)
            pygame.draw.rect(surface, pc, pr, border_radius=4)
            pygame.draw.rect(surface, ACCENT if active else (160, 90, 40), pr, 1, border_radius=4)
            pl = self.font.render("◼  Stop Preview" if active else "▶  Preview Effect (edit mode)",
                                  True, (120, 220, 255) if active else (255, 200, 130))
            surface.blit(pl, (pr.centerx - pl.get_width() // 2,
                              pr.centery - pl.get_height() // 2))
            self._particle_preview_r = pr
            y += 26

        # Enabled toggle
        self._draw_label_at(surface, "Enabled:", self.rect.x+4, y)
        tog_r = pygame.Rect(self.rect.x+self.LABEL_W+2, y+2,
                            self.rect.width-self.LABEL_W-10, 20)
        tc = (30,90,30) if comp.enabled else (60,30,30)
        if tog_r.collidepoint(mx,my): tc = tuple(min(255,c+20) for c in tc)
        pygame.draw.rect(surface, tc, tog_r, border_radius=3)
        tl = self.font.render("Enabled ✓" if comp.enabled else "Disabled ✗", True,
                              (100,255,100) if comp.enabled else (200,100,100))
        surface.blit(tl, (tog_r.centerx-tl.get_width()//2,
                           tog_r.centery-tl.get_height()//2))
        self._comp_toggle_r = tog_r
        y += self.ROW_H

        # Name field
        self._draw_label_at(surface, "Name:", self.rect.x+4, y)
        nfk = f"__cname_{id(comp)}"
        if nfk not in self._comp_fields:
            self._comp_fields[nfk] = InputField(
                (self.rect.x+self.LABEL_W+2, y+2, self.rect.width-self.LABEL_W-10, 20),
                comp.name)
        nf = self._comp_fields[nfk]
        nf.rect = pygame.Rect(self.rect.x+self.LABEL_W+2, y+2,
                               self.rect.width-self.LABEL_W-10, 20)
        if not nf.focused: nf.value = comp.name
        nf.draw(surface, self.font)
        y += self.ROW_H

        # Built-in fields or Script section
        if hasattr(comp, "FIELDS"):
            sep = self.font.render("─── Properties ───", True, tuple(min(255,c+20) for c in col))
            surface.blit(sep, (self.rect.x+4, y+2))
            y += self.ROW_H
            fields_top = y
            avail_h = self.rect.bottom - y - 8
            self._comp_fields_top   = fields_top
            self._comp_fields_avail = avail_h
            total_h = len(comp.FIELDS) * self.ROW_H
            max_scroll = max(0, total_h - avail_h)
            self.comp_scroll_y = max(0, min(self.comp_scroll_y, max_scroll))
            surface.set_clip(pygame.Rect(self.rect.x, y, self.rect.width, avail_h))
            self._draw_builtin_fields(surface, comp, y - self.comp_scroll_y, col)
            surface.set_clip(None)
            if max_scroll > 0:
                bar_h = max(16, int(avail_h * avail_h / total_h))
                bar_y = fields_top + int(self.comp_scroll_y / max_scroll * (avail_h - bar_h))
                pygame.draw.rect(surface, SCROLLBAR,
                                 (self.rect.right - 5, bar_y, 3, bar_h), border_radius=2)
        elif ct == "Script":
            if obj.props:
                sep = self.font.render("─── Object Props ───", True, (100,140,100))
                surface.blit(sep, (self.rect.x+4, y+2))
                y += self.ROW_H
                surface.set_clip(pygame.Rect(self.rect.x, y, self.rect.width,
                                              self.rect.bottom-y-34))
                self._draw_props_section(surface, obj, y)
                surface.set_clip(None)
            btn_h = 26
            btn_r = pygame.Rect(self.rect.x+6, self.rect.bottom-btn_h-6,
                                self.rect.width-12, btn_h)
            has_s = bool(comp.script.strip())
            bc = (30,90,30) if has_s else BTN
            if btn_r.collidepoint(mx,my): bc = (50,130,50) if has_s else BTN_HOVER
            pygame.draw.rect(surface, bc, btn_r, border_radius=4)
            pygame.draw.rect(surface, ACCENT if has_s else BORDER, btn_r, 1, border_radius=4)
            bl = self.font.render("📜  Edit Script" if has_s else "✎  Add Script",
                                  True, (120,255,120) if has_s else TEXT)
            surface.blit(bl, (btn_r.centerx-bl.get_width()//2,
                               btn_r.centery-bl.get_height()//2))
            self._comp_script_btn_r = btn_r
        elif ct == "RigAnimator":
            info = self.font.render(f"Clips: {len(comp.rig.clips)}", True, (210, 200, 240))
            surface.blit(info, (self.rect.x + 6, y + 2))
            y += self.ROW_H
            if comp.rig.current_clip:
                cur = self.font.render(f"Current: {comp.rig.current_clip}", True, (190, 160, 255))
                surface.blit(cur, (self.rect.x + 6, y + 2))
                y += self.ROW_H
            btn_h = 26
            btn_r = pygame.Rect(self.rect.x+6, self.rect.bottom-btn_h-6,
                                self.rect.width-12, btn_h)
            hover = btn_r.collidepoint(mx, my)
            pygame.draw.rect(surface, (65, 45, 110) if hover else (48, 32, 85), btn_r, border_radius=4)
            pygame.draw.rect(surface, (170, 130, 255), btn_r, 1, border_radius=4)
            bl2 = self.font.render("🦴  Open Rig Editor (F7)", True, (215, 190, 255))
            surface.blit(bl2, (btn_r.centerx-bl2.get_width()//2, btn_r.centery-bl2.get_height()//2))
            self._rig_editor_btn_r = btn_r

        if ct == "Behavior":
            from behavior_assets import find_behavior_asset, load_behavior
            from scripting import extract_prop_declarations
            asset = find_behavior_asset(world or self._last_world,
                                        comp.behavior_name)
            source = asset.script if asset is not None else load_behavior(
                comp.behavior_name, world or self._last_world)
            declarations = extract_prop_declarations(source or "")
            props = {key: obj.props[key] for key in declarations if key in obj.props}
            if props and hasattr(comp, "FIELDS"):
                props_y = fields_top + total_h + 4
                sep = self.font.render("─── Behavior Properties ───", True,
                                       (130, 175, 220))
                surface.blit(sep, (self.rect.x + 4, props_y))
                props_y += self.ROW_H
                clip = pygame.Rect(self.rect.x, props_y, self.rect.width,
                                   max(0, self.rect.bottom - props_y - 4))
                surface.set_clip(clip)
                self._draw_props_section(surface, obj, props_y, props=props)
                surface.set_clip(None)

        pygame.draw.rect(surface, BORDER, self.rect, 1)
        self._draw_color_picker(surface)

    def _draw_builtin_fields(self, surface, comp, start_y, accent_col):
        """Draw editable fields for built-in components."""
        if not hasattr(self,"_comp_fields"): self._comp_fields={}
        if not hasattr(self,"_comp_toggles"): self._comp_toggles={}
        y = start_y
        mx, my = pygame.mouse.get_pos()
        for fname, ftype, default, label in comp.FIELDS:
            value = getattr(comp, fname, default)
            self._draw_label_at(surface, label+":", self.rect.x+4, y)
            fx = self.rect.x+self.LABEL_W+2
            fw = self.rect.width-self.LABEL_W-10
            fkey = f"__bf_{id(comp)}_{fname}"
            if ftype == "bool":
                tog = pygame.Rect(fx, y+2, fw, 20)
                is_t = bool(value)
                tc = (30,90,30) if is_t else (50,30,30)
                if tog.collidepoint(mx,my): tc = tuple(min(255,c+20) for c in tc)
                pygame.draw.rect(surface, tc, tog, border_radius=3)
                tl = self.font.render("True ✓" if is_t else "False ✗", True,
                                      (100,255,100) if is_t else (200,100,100))
                surface.blit(tl, (tog.centerx-tl.get_width()//2,
                                   tog.centery-tl.get_height()//2))
                self._comp_toggles[fkey] = (tog, comp, fname)
            elif ftype == "color":
                swatch_r = pygame.Rect(fx, y+3, 22, 18)
                try:
                    pygame.draw.rect(surface, tuple(int(c) for c in value[:3]), swatch_r, border_radius=3)
                except Exception:
                    pygame.draw.rect(surface, (128,128,128), swatch_r, border_radius=3)
                pygame.draw.rect(surface, (80,80,100), swatch_r, 1, border_radius=3)
                self._color_swatch_actions.append((swatch_r, value,
                    lambda rgb, c=comp, n=fname: self._apply_color_undo(c, ("comp", n), rgb)))
                if fkey not in self._comp_fields:
                    try: disp = ",".join(str(int(c)) for c in value[:3])
                    except Exception: disp = str(value)
                    self._comp_fields[fkey] = InputField((fx+26, y+3, fw-28, 18), disp)
                f = self._comp_fields[fkey]
                f.rect = pygame.Rect(fx+26, y+3, fw-28, 18)
                if not f.focused:
                    try: f.value = ",".join(str(int(c)) for c in value[:3])
                    except Exception: pass
                f.draw(surface, self.font)
            else:
                if fkey not in self._comp_fields:
                    self._comp_fields[fkey] = InputField((fx, y+3, fw, 18), str(value))
                f = self._comp_fields[fkey]
                f.rect = pygame.Rect(fx, y+3, fw, 18)
                if not f.focused: f.value = str(value)
                f.draw(surface, self.font)
            y += self.ROW_H

    def _draw_label_at(self, surface, text, x, y):
        lbl = self.font.render(text, True, TEXT_DIM)
        surface.blit(lbl, (x, y+4))

    def _draw_props_section(self, surface, target, start_y, props=None):
        """Draw prop fields for a component (or object)."""
        y = start_y
        if not hasattr(self,"_comp_fields"): self._comp_fields = {}
        for key, meta in (props if props is not None else target.props).items():
            ptype = meta.get("type","str")
            label = meta.get("label", key)
            value = meta.get("value")
            self._draw_label_at(surface, label+":", self.rect.x+4, y)
            fx = self.rect.x+self.LABEL_W+2
            fw = self.rect.width-self.LABEL_W-10
            fkey = f"__cprop_{id(target)}_{key}"

            if ptype == "bool":
                tog = pygame.Rect(fx, y+2, fw, 20)
                is_t = bool(value)
                tc = (30,90,30) if is_t else (60,30,30)
                pygame.draw.rect(surface, tc, tog, border_radius=3)
                tl = self.font.render("True ✓" if is_t else "False ✗", True,
                                      (100,255,100) if is_t else (200,100,100))
                surface.blit(tl, (tog.centerx-tl.get_width()//2,
                                   tog.centery-tl.get_height()//2))
                if not hasattr(self,"_comp_toggles"): self._comp_toggles={}
                self._comp_toggles[fkey] = (tog, target, key)
            else:
                is_color = ptype == "color"
                if is_color:
                    swatch_r = pygame.Rect(fx, y + 3, 22, 18)
                    pygame.draw.rect(surface, self._rgb(value), swatch_r, border_radius=3)
                    pygame.draw.rect(surface, (80, 80, 100), swatch_r, 1, border_radius=3)
                    self._color_swatch_actions.append((swatch_r, value,
                        lambda rgb, m=meta: self._apply_color_undo(target, ("prop", key), rgb, m)))
                if fkey not in self._comp_fields:
                    disp = ",".join(str(int(c)) for c in value[:3]) \
                           if ptype=="color" else str(value)
                    self._comp_fields[fkey] = InputField((fx + (26 if is_color else 0),y+2,
                                                          fw - (26 if is_color else 0),20), disp)
                f = self._comp_fields[fkey]
                f.rect = pygame.Rect(fx + (26 if is_color else 0), y+2,
                                     fw - (26 if is_color else 0), 20)
                if not f.focused:
                    f.value = ",".join(str(int(c)) for c in value[:3]) \
                              if ptype=="color" else str(value)
                f.draw(surface, self.font)
            y += self.ROW_H

    def handle_component_event(self, event, obj, comp, world=None):
        """Handle events when a component is selected. Returns 'open_script' or None."""
        if self.collapsed:
            return None
        self._last_world = world
        self._note_undo_input(event)
        if not hasattr(self,"_comp_fields"):  self._comp_fields  = {}
        if not hasattr(self,"_comp_toggles"): self._comp_toggles = {}

        if self._handle_color_picker_event(event):
            return None
        if event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
            for swatch_r, value, setter in self._color_swatch_actions:
                if swatch_r.collidepoint(event.pos):
                    self._open_color_picker(value, setter)
                    return None

        if event.type == pygame.MOUSEBUTTONDOWN and self.rect.collidepoint(event.pos):
            if event.button == 4:
                self.comp_scroll_y = max(0, self.comp_scroll_y - self.ROW_H)
                return None
            if event.button == 5:
                if hasattr(comp, "FIELDS"):
                    total_h = len(comp.FIELDS) * self.ROW_H
                    avail_h = getattr(self, "_comp_fields_avail", total_h)
                    max_scroll = max(0, total_h - avail_h)
                    self.comp_scroll_y = min(max_scroll, self.comp_scroll_y + self.ROW_H)
                return None

        if event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
            # Particles — in-editor preview effect toggle
            if getattr(self, "_particle_preview_r", None) and \
               self._particle_preview_r.collidepoint(event.pos):
                return "toggle_particle_preview"
            # Script button (Script components only)
            if getattr(self, "_comp_script_btn_r", None) and \
               self._comp_script_btn_r.collidepoint(event.pos):
                return "open_script"
            # Rig Animator — Open Rig Editor button
            if getattr(self, "_rig_editor_btn_r", None) and \
               self._rig_editor_btn_r.collidepoint(event.pos):
                return "open_rig_editor"
            # Enabled toggle
            if hasattr(self,"_comp_toggle_r") and \
               self._comp_toggle_r.collidepoint(event.pos):
                self._begin_prop_undo(obj, ("comp", "enabled"), world)
                comp.enabled = not comp.enabled
                return None
            # Bool toggles (built-in fields OR object props)
            for fkey, (tog, target, fname) in self._comp_toggles.items():
                if tog.collidepoint(event.pos):
                    self._begin_prop_undo(obj, ("comp_toggle", fname), world)
                    if isinstance(target, dict):
                        target[fname]["value"] = not target[fname]["value"]
                    else:
                        setattr(target, fname, not getattr(target, fname))
                    return None

        # Name field
        nfk = f"__cname_{id(comp)}"
        nf  = self._comp_fields.get(nfk)
        if nf:
            changed = nf.handle_event(event)
            if changed and not nf.focused:
                self._begin_prop_undo(obj, ("comp", "name"), world)
                comp.name = nf.value.strip() or comp.name

        # Built-in component fields
        if hasattr(comp, "FIELDS"):
            for fname, ftype, default, label in comp.FIELDS:
                if ftype == "bool": continue
                fkey = f"__bf_{id(comp)}_{fname}"
                f = self._comp_fields.get(fkey)
                if not f: continue
                changed = f.handle_event(event)
                if changed and not f.focused:
                    try:
                        self._begin_prop_undo(obj, ("comp", fname), world)
                        if ftype == "float": setattr(comp, fname, float(f.value))
                        elif ftype == "int": setattr(comp, fname, int(float(f.value)))
                        elif ftype == "color":
                            parts = [max(0,min(255,int(float(p.strip()))))
                                     for p in f.value.split(",")]
                            setattr(comp, fname, tuple(parts))
                        else: setattr(comp, fname, f.value)
                    except (ValueError, TypeError): pass

        # Object prop fields (for Script components)
        for key, meta in obj.props.items():
            ptype = meta.get("type","str")
            if ptype == "bool": continue
            fkey = f"__cprop_{id(obj)}_{key}"
            f = self._comp_fields.get(fkey)
            if not f: continue
            changed = f.handle_event(event)
            if changed and not f.focused:
                try:
                    self._begin_prop_undo(obj, ("prop", key), world)
                    if ptype == "int":     meta["value"] = int(float(f.value))
                    elif ptype == "float": meta["value"] = float(f.value)
                    elif ptype == "color":
                        parts = [max(0,min(255,int(float(p.strip()))))
                                 for p in f.value.split(",")]
                        meta["value"] = tuple(parts)
                    else: meta["value"] = f.value
                except (ValueError, TypeError): pass

        return None

class AIPanel:
    """Docked AI Assistant — the 'AI' tab of the right dock.

    The assistant is advisory by default: it answers engine questions,
    explains console errors and recommends fixes, given a snapshot of the
    scene, the current selection and any ``@Name`` mentions. When the answer
    contains a python code block, two buttons appear: **Replace** overwrites
    the whole target script with that code and **Add** appends it to the end.
    The target is the open Script Editor, else a script the answer names with a
    ``TARGET:`` line, else the selected object's script — nothing is ever
    inserted automatically.
    """

    def __init__(self, rect):
        self.rect = pygame.Rect(rect)
        self.font = None
        self.small = None
        self.input_text = ""
        self.answer = ""
        self.status = ""
        self.loading = False
        self.cancelled = False
        self._result = None          # (kind, payload) written by the worker
        self.scroll_y = 0
        self.focused = False         # input box owns keystrokes only when True
        self._ask_r = None
        self._replace_r = None
        self._add_r = None
        self._apply_r = None
        self._clear_r = None
        self._history = []           # (question, answer) chat memory this session
        self._pending_question = ""  # the question currently being answered
        self.code_font = None        # monospace font for code blocks in answers
        # callback(code: str, mode: str, target: str), set by the Engine.
        # mode is "replace" (overwrite the script) or "add" (append to it).
        self.on_insert = None
        # callback(actions: list[dict]) for the answer's scene ACTIONS block.
        self.on_actions = None
        self._thread = None
        self.hint = ("Ask about the engine, your scene, or an error. "
                     "Use @Name to reference an object or script.")

    # ── Geometry helpers ───────────────────────────────────────────────────────

    def _input_rect(self):
        return pygame.Rect(self.rect.x + 8, self.rect.y + 8,
                           self.rect.width - 16, 26)

    def _ask_rect(self):
        return pygame.Rect(self.rect.right - 60, self.rect.y + 38, 52, 20)

    def _answer_rect(self):
        top = self.rect.y + 66
        return pygame.Rect(self.rect.x + 4, top, self.rect.width - 8,
                           self.rect.bottom - top - 26)

    def _replace_rect(self):
        return pygame.Rect(self.rect.right - 150, self.rect.bottom - 24, 76, 18)

    def _add_rect(self):
        return pygame.Rect(self.rect.right - 70, self.rect.bottom - 24, 62, 18)

    def _clear_rect(self):
        """Tiny 'clear chat memory' button at the footer's far-left."""
        return pygame.Rect(self.rect.x + 6, self.rect.bottom - 24, 42, 18)

    def _apply_rect(self):
        """'Apply' button for scene actions, shown left of Replace when the
        answer contains an ACTIONS block."""
        return pygame.Rect(self.rect.right - 212, self.rect.bottom - 24, 56, 18)

    def code_from_answer(self):
        """Extract the first python code block from the current answer
        (for the Replace/Add buttons), or '' when there is none."""
        if "```" not in self.answer:
            return ""
        try:
            import gemini_ai
            return gemini_ai.extract_code(self.answer)
        except Exception:
            return ""

    def code_blocks_from_answer(self):
        """Every ``(target, code)`` pair the answer proposes — one per
        ```python block, each paired with the ``TARGET:`` line before it. Lets
        Replace/Add route a multi-script answer to ALL of its targets instead
        of just the first/largest block."""
        if not self.answer or "```" not in self.answer:
            return []
        try:
            import gemini_ai
            return gemini_ai.extract_routed_code(self.answer)
        except Exception:
            return []

    def actions_from_answer(self):
        """The scene actions the answer proposes (create/set/add_script) — an
        empty list means the Apply button stays hidden. Handles both a proper
        ``ACTIONS:`` block and the fallback where a provider drops well-formed
        action calls into a plain code block."""
        if not self.answer:
            return []
        try:
            import gemini_ai
            return gemini_ai.extract_actions(self.answer)
        except Exception:
            return []

    def target_from_answer(self):
        """The script the answer names with a ``TARGET:`` line, or ''. Used by
        the Engine only when no Script Editor is open to receive the code."""
        try:
            import gemini_ai
            return gemini_ai.extract_target(self.answer)
        except Exception:
            return ""

    def _emit_insert(self, mode):
        """Route every code block in the answer to its target. A multi-script
        answer applies to all of them in one click, not just the first."""
        blocks = self.code_blocks_from_answer()
        if not blocks or not self.on_insert:
            return
        for target, code in blocks:
            self.on_insert(code, mode, target)
        n = len(blocks)
        if mode == "replace":
            self.status = f"Replaced {n} scripts" if n > 1 else "Replaced script"
        else:
            self.status = f"Added to {n} scripts" if n > 1 else "Added code"

    def _emit_actions(self):
        """Route the answer's scene actions to the Engine (Apply button)."""
        actions = self.actions_from_answer()
        if not actions or not self.on_actions:
            return
        self.on_actions(actions)
        self.status = f"Applied {len(actions)} scene action(s)"

    # ── Asking ─────────────────────────────────────────────────────────────────

    def submit(self, world=None, console=None, selected=None):
        """Start an advisory question against the Gemini API on a worker
        thread. Falls back to an offline message when no key is configured."""
        question = self.input_text.strip()
        if not question or self.loading:
            return
        try:
            import gemini_ai
            import ai_context
            has_api = gemini_ai.available()
            provider = gemini_ai.provider_name()
            context = ai_context.build_context(
                question, world=world, console=console, selected=selected)
        except Exception as e:
            self.status = "⚠ " + str(e)
            return
        if not has_api:
            self.answer = (
                f"No {provider} API key is configured, so I can't reach the assistant.\n\n"
                f"Set the AI_API_KEY environment variable (or ai_config.py) and "
                "ask again. Meanwhile, open the Output console for errors and use "
                "@Name to point me at objects or scripts once I'm online.")
            self.status = "Offline (no API key)"
            self.scroll_y = 0
            return
        self.loading = True
        self.cancelled = False
        self._result = None
        self.status = "Thinking…"
        self.answer = ""
        self._pending_question = question
        # Snapshot the chat memory for the worker thread as role/text turns
        # (oldest first) — gemini_ai.ask expects {"role", "text"} dicts, while
        # _history stores plain (question, answer) tuples.
        history = []
        for q, a in self._history:
            history.append({"role": "user", "text": q})
            history.append({"role": "assistant", "text": a})
        self._thread = threading.Thread(target=self._fetch,
                                        args=(question, context, history),
                                        daemon=True)
        self._thread.start()

    def _fetch(self, question, context, history):
        try:
            import gemini_ai
            text = gemini_ai.ask(question, context=context, history=history)
        except Exception as e:
            self._result = ("error", str(e))
        else:
            self._result = ("ok", text)

    def poll(self):
        """Called every frame (main thread); applies a finished result."""
        if self.cancelled:
            self.cancelled = False
            self._result = None
            self.loading = False
            self.status = "Cancelled"
            return
        if not self._result:
            return
        kind, payload = self._result
        self._result = None
        self.loading = False
        if kind == "ok" and payload.strip():
            self.answer = payload.strip()
            self._history.append((self._pending_question, self.answer))
            if len(self._history) > 10:   # keep a short rolling chat memory
                self._history.pop(0)
            self.scroll_y = 0
            self.status = "Ready" if self.code_from_answer() else "Ready"
        else:
            self.status = "⚠ " + (payload if kind == "error" else "Empty response")

    # ── Events ─────────────────────────────────────────────────────────────────

    def handle_event(self, event, world=None, console=None, selected=None):
        if event.type == pygame.MOUSEWHEEL:
            if self.rect.collidepoint(pygame.mouse.get_pos()):
                self.scroll_y = max(0, self.scroll_y - event.y * 24)
            return None
        if event.type == pygame.MOUSEBUTTONDOWN:
            if event.button == 1:
                if not self.rect.collidepoint(event.pos):
                    return None
                self.focused = self._input_rect().collidepoint(event.pos)
                if self._ask_r and self._ask_r.collidepoint(event.pos):
                    self.submit(world, console, selected)
                elif self._replace_r and self._replace_r.collidepoint(event.pos):
                    self._emit_insert("replace")
                elif self._add_r and self._add_r.collidepoint(event.pos):
                    self._emit_insert("add")
                elif self._apply_r and self._apply_r.collidepoint(event.pos):
                    self._emit_actions()
                elif self._clear_r and self._clear_r.collidepoint(event.pos):
                    self._history = []
                    self.status = "Chat memory cleared"
                return None
            return None
        if event.type == pygame.KEYDOWN and self.focused:
            if self.loading:
                if event.key == pygame.K_ESCAPE:
                    self.cancelled = True
                    self.status = "Cancelling…"
                return None
            if event.key == pygame.K_RETURN:
                self.submit(world, console, selected)
            elif event.key == pygame.K_ESCAPE:
                self.input_text = ""
                self.focused = False
            elif event.key == pygame.K_BACKSPACE:
                self.input_text = self.input_text[:-1]
            else:
                ch = event.unicode
                if ch and ord(ch[0]) >= 32:
                    self.input_text += ch
            return None
        return None

    # ── Drawing ────────────────────────────────────────────────────────────────

    def _soft_wrap(self, line, width):
        """Word-wrap one prose line at `width` px (blank lines stay blank)."""
        if not line:
            return [""]
        words = line.split(" ")
        out = []
        cur = ""
        for w in words:
            test = (cur + " " + w).strip()
            if self.font.size(test)[0] <= width:
                cur = test
            else:
                if cur:
                    out.append(cur)
                cur = w
        out.append(cur)
        return out

    def _hard_wrap(self, line, width, font):
        """Break one code line by character at `width` px (no word wrap)."""
        if font.size(line)[0] <= width:
            return [line]
        out = []
        cur = ""
        for ch in line:
            if font.size(cur + ch)[0] > width:
                out.append(cur)
                cur = ch
            else:
                cur += ch
        if cur:
            out.append(cur)
        return out

    def _answer_rows(self):
        """Split the current answer into display rows. Each row is
        (text, font, fg, bg, line_h, is_code). Code blocks render in a
        monospace font on a contrasting background (with a left accent bar)
        so they look visibly different from the surrounding prose."""
        if not self.code_font:
            self.code_font = pygame.font.SysFont("Consolas", 12)
        width = self._answer_rect().width - 16
        rows = []
        in_code = False
        for raw in (self.answer or "").split("\n"):
            line = raw.rstrip("\n")
            if line.lstrip().startswith("```"):
                in_code = not in_code
                rows.append((line, self.small, CODE_FENCE, CODE_BG, 14, True))
                continue
            if in_code:
                for sub in self._hard_wrap(line, width, self.code_font):
                    rows.append((sub, self.code_font, CODE_FG, CODE_BG, 15, True))
            else:
                for sub in self._soft_wrap(line, width):
                    rows.append((sub, self.font, TEXT, None, 16, False))
        return rows

    def draw(self, surface, world=None, console=None, selected=None):
        if not self.font:
            self.font = pygame.font.SysFont("Segoe UI", 12)
        if not self.small:
            self.small = pygame.font.SysFont("Segoe UI", 10)
        pygame.draw.rect(surface, PANEL_DARK, self.rect)

        # Input box
        in_r = self._input_rect()
        pygame.draw.rect(surface, INPUT_BG if not self.focused else INPUT_FOCUS, in_r,
                         border_radius=4)
        pygame.draw.rect(surface, ACCENT if self.focused else BORDER, in_r, 1,
                         border_radius=4)
        prompt = self.input_text + ("█" if self.focused else "")
        caret = pygame.Rect(in_r.x + 6, in_r.y + 5, max(1, in_r.width - 12), in_r.height - 10)
        surface.set_clip(in_r)
        surface.blit(self.font.render(prompt, True, TEXT_WHITE), (in_r.x + 6, in_r.y + 5))
        surface.set_clip(None)

        # Ask button + status line
        self._ask_r = self._ask_rect()
        hot = self._ask_r.collidepoint(pygame.mouse.get_pos())
        pygame.draw.rect(surface, BTN_HOVER if hot else BTN, self._ask_r, border_radius=4)
        ask_lbl = self.font.render("Ask", True, TEXT)
        surface.blit(ask_lbl, (self._ask_r.centerx - ask_lbl.get_width() // 2,
                               self._ask_r.centery - ask_lbl.get_height() // 2))

        status_col = TEXT_DIM
        if self.loading:
            status_col = ACCENT
        elif self.status.startswith("⚠"):
            status_col = (255, 140, 140)
        elif self.status:
            status_col = GREEN
        st = self.small.render(self.status or "Enter question, then click Ask or press Enter", True, status_col)
        surface.blit(st, (self.rect.x + 10, self.rect.y + 42))

        # Answer area
        ans_r = self._answer_rect()
        pygame.draw.rect(surface, PANEL, ans_r, border_radius=4)
        pygame.draw.line(surface, BORDER, (ans_r.x, ans_r.y), (ans_r.right, ans_r.y))
        if self.answer:
            rows = self._answer_rows()
            surface.set_clip(pygame.Rect(ans_r.x + 2, ans_r.y + 2,
                                          ans_r.width - 4, ans_r.height - 4))
            y = ans_r.y + 4 - self.scroll_y
            for text, font, fg, bg, lh, is_code in rows:
                if y + lh > ans_r.y + 2:
                    if is_code:
                        pygame.draw.rect(surface, bg,
                                         (ans_r.x + 2, y, ans_r.width - 4, lh))
                        pygame.draw.rect(surface, ACCENT,
                                         (ans_r.x + 2, y, 3, lh))
                        surface.blit(font.render(text, True, fg),
                                     (ans_r.x + 10, y))
                    elif text:
                        surface.blit(font.render(text, True, fg),
                                     (ans_r.x + 8, y))
                y += lh
                if y > ans_r.bottom:
                    break
            total_h = sum(r[4] for r in rows)
            max_scroll = max(0, total_h - (ans_r.height - 6))
            self.scroll_y = min(self.scroll_y, max_scroll)
            surface.set_clip(None)
            # Scrollbar
            if max_scroll > 0:
                bar_h = max(16, int(ans_r.height * ans_r.height / total_h))
                thumb_y = ans_r.y + 2 + int((ans_r.height - bar_h - 4) *
                                            (self.scroll_y / max_scroll))
                pygame.draw.rect(surface, SCROLLBAR,
                                 pygame.Rect(ans_r.right - 6, thumb_y, 4, bar_h),
                                 border_radius=2)
        else:
            hint = self.small.render(self.hint, True, TEXT_DIM)
            clipped = pygame.Rect(ans_r.x + 9, ans_r.y + 8, ans_r.width - 14, ans_r.height - 12)
            surface.set_clip(clipped)
            surface.blit(hint, (ans_r.x + 9, ans_r.y + 8))
            surface.set_clip(None)

        # Footer: Apply (scene actions) / Replace+Add (code) + hint
        blocks = self.code_blocks_from_answer()
        n_blocks = len(blocks)
        has_code = bool(blocks)
        has_actions = bool(self.actions_from_answer())
        self._apply_r = self._apply_rect() if has_actions else None
        self._replace_r = self._replace_rect()
        self._add_r = self._add_rect()
        hot_r = self._replace_r.collidepoint(pygame.mouse.get_pos())
        hot_a = self._add_r.collidepoint(pygame.mouse.get_pos())
        col = (36, 74, 58) if has_code else (46, 46, 52)
        pygame.draw.rect(surface, BTN_HOVER if (hot_r and has_code) else col,
                         self._replace_r, border_radius=4)
        pygame.draw.rect(surface, BTN_HOVER if (hot_a and has_code) else col,
                         self._add_r, border_radius=4)
        txt_col = (150, 255, 180) if has_code else TEXT_DIM
        rlbl = self.font.render("Replace", True, txt_col)
        surface.blit(rlbl, (self._replace_r.centerx - rlbl.get_width() // 2,
                            self._replace_r.centery - rlbl.get_height() // 2))
        albl = self.font.render("Add", True, txt_col)
        surface.blit(albl, (self._add_r.centerx - albl.get_width() // 2,
                            self._add_r.centery - albl.get_height() // 2))
        if self._apply_r is not None:
            hot_x = self._apply_r.collidepoint(pygame.mouse.get_pos())
            pygame.draw.rect(surface, BTN_HOVER if hot_x else (74, 60, 36),
                             self._apply_r, border_radius=4)
            xlbl = self.font.render("Apply", True, (255, 210, 150))
            surface.blit(xlbl, (self._apply_r.centerx - xlbl.get_width() // 2,
                                self._apply_r.centery - xlbl.get_height() // 2))
        foot = None if has_actions else self.small.render(
            (f"Replace/Add all {n_blocks} scripts" if n_blocks > 1
             else "Replace overwrites · Add appends") if has_code
            else "Answers never touch your code automatically.",
            True, TEXT_DIM)
        self._clear_r = self._clear_rect()
        foot_x = self.rect.x + 10
        if self._history:
            hot_c = self._clear_r.collidepoint(pygame.mouse.get_pos())
            pygame.draw.rect(surface, BTN_HOVER if hot_c else BTN,
                             self._clear_r, border_radius=4)
            cl = self.small.render("Clear", True, TEXT_DIM)
            surface.blit(cl, (self._clear_r.centerx - cl.get_width() // 2,
                              self._clear_r.centery - cl.get_height() // 2))
            if foot is not None:
                foot_x = self.rect.x + 54
        if foot is not None:
            surface.blit(foot, (foot_x, self.rect.bottom - 21))

        pygame.draw.rect(surface, BORDER, self.rect, 1)


class ConsolePanel:
    """Bottom panel that shows log messages."""
    
    MAX_LINES = 200
    
    def __init__(self, rect):
        self.rect = pygame.Rect(rect)
        self.messages = []   # list of (text, level, jump_target)  jump_target: (obj_name, comp_name_or_None, line_no) | None
        self.scroll_y = 0
        self.font = None
        self.auto_scroll = True
        self.collapsed = False
        # ── Error banner state (see draw_error_banner) ──────────────────────
        self._last_error_text  = None
        self._last_error_time  = 0
        self._error_count      = 0   # errors since the banner was last dismissed
        self._error_dismissed  = False
        self._row_rects = []   # [(rect, jump_target)] for jumpable rows, rebuilt each draw()
        # Consecutive-duplicate collapsing (a script that errors every frame
        # shouldn't flood the log with the identical line).
        self._last_log_text  = None
        self._last_log_level = None
        self._repeat_count   = 0

    def _toggle_rect(self):
        return pygame.Rect(self.rect.right - 20, self.rect.y + 2, 16, 18)

    def log(self, text, level="info", jump_target=None):
        ts = time.strftime("%H:%M:%S")
        if (self.messages and self._last_log_text == text
                and self._last_log_level == level):
            # Collapse into the previous row as an (xN) counter.
            self._repeat_count += 1
            prev = self.messages[-1]
            jt = jump_target if jump_target is not None else prev[2]
            self.messages[-1] = (f"[{ts}] {text}  (x{self._repeat_count + 1})",
                                 level, jt)
        else:
            self._repeat_count = 0
            self.messages.append((f"[{ts}] {text}", level, jump_target))
        self._last_log_text  = text
        self._last_log_level = level
        if len(self.messages) > self.MAX_LINES:
            self.messages.pop(0)
        if self.auto_scroll:
            self._scroll_to_bottom()
        if level == "error":
            self._last_error_text = text
            self._last_error_time = pygame.time.get_ticks()
            self._error_count += 1
            self._error_dismissed = False

    def current_error_banner(self, hold_ms=6000):
        """Return (text, count) for the most recent error if it's still
        "fresh" (within hold_ms and not dismissed), else None. Each new
        error refreshes the timer and bumps the count, so a script that
        keeps erroring every frame keeps the banner up and the count
        climbing rather than having it flicker in and out."""
        if self._error_dismissed or self._last_error_text is None:
            return None
        if pygame.time.get_ticks() - self._last_error_time > hold_ms:
            return None
        return self._last_error_text, self._error_count

    def dismiss_error_banner(self):
        self._error_dismissed = True

    def _scroll_to_bottom(self):
        if not self.font:
            self.scroll_y = 999999
            return
        line_h = self.font.get_linesize()
        total = len(self.messages) * line_h
        self.scroll_y = max(0, total - (self.rect.height - 28))

    def draw(self, surface):
        if not self.font:
            self.font = pygame.font.SysFont("Courier New", 11)
        
        pygame.draw.rect(surface, PANEL_DARK, self.rect)
        
        # Header
        header = pygame.Rect(self.rect.x, self.rect.y, self.rect.width, 22)
        pygame.draw.rect(surface, PANEL, header)
        pygame.draw.line(surface, ACCENT, (self.rect.left, self.rect.top),
                         (self.rect.right, self.rect.top), 2)
        pygame.draw.line(surface, BORDER, (self.rect.left, header.bottom),
                         (self.rect.right, header.bottom))
        ht = self.font.render("Output", True, TEXT)
        surface.blit(ht, (self.rect.x + 8, header.centery - ht.get_height() // 2))

        arrow = "▸" if self.collapsed else "▾"
        tr = self._toggle_rect()
        pygame.draw.rect(surface, BTN_HOVER if tr.collidepoint(pygame.mouse.get_pos()) else BTN,
                         tr, border_radius=3)
        al = self.font.render(arrow, True, TEXT)
        surface.blit(al, (tr.centerx - al.get_width()//2, tr.centery - al.get_height()//2))

        if self.collapsed:
            pygame.draw.rect(surface, BORDER, self.rect, 1)
            return
        
        # Messages
        line_h = self.font.get_linesize()
        list_rect = pygame.Rect(self.rect.x, self.rect.y + 22,
                                 self.rect.width, self.rect.height - 22)
        surface.set_clip(list_rect)
        
        y = list_rect.y + 2 - self.scroll_y
        level_colors = {"info": TEXT, "warn": YELLOW, "error": (255, 100, 100)}
        mx, my = pygame.mouse.get_pos()
        self._row_rects = []

        for text, level, jump_target in self.messages:
            if y + line_h > list_rect.y:
                jumpable = jump_target is not None and jump_target[2] is not None
                row_r = pygame.Rect(self.rect.x, y, self.rect.width, line_h)
                if jumpable and row_r.collidepoint(mx, my):
                    hl = pygame.Surface((row_r.width, row_r.height), pygame.SRCALPHA)
                    hl.fill((80, 140, 220, 40))
                    surface.blit(hl, row_r.topleft)
                color = level_colors.get(level, TEXT)
                msg_surf = self.font.render(text, True, color)
                surface.blit(msg_surf, (self.rect.x + 6, y))
                if jumpable:
                    # Small underline hint that this row is clickable
                    uy = y + msg_surf.get_height() - 1
                    pygame.draw.line(surface, (90, 130, 190),
                                     (self.rect.x + 6, uy), (self.rect.x + 6 + msg_surf.get_width(), uy))
                    self._row_rects.append((row_r, jump_target))
            y += line_h
            if y > list_rect.bottom:
                break
        
        surface.set_clip(None)
        pygame.draw.rect(surface, BORDER, self.rect, 1)

    def handle_event(self, event):
        """Returns a jump_target tuple (obj_name, comp_name_or_None,
        line_no) if the user clicked a jumpable error/warning row, else
        None."""
        if self.collapsed:
            return None
        if event.type == pygame.MOUSEBUTTONDOWN and self.rect.collidepoint(event.pos):
            if event.button == 1:
                for row_r, jump_target in self._row_rects:
                    if row_r.collidepoint(event.pos):
                        return jump_target
            line_h = self.font.get_linesize() if self.font else 14
            total = len(self.messages) * line_h
            list_h = self.rect.height - 22
            if event.button == 4:
                self.scroll_y = max(0, self.scroll_y - line_h * 3)
                self.auto_scroll = False
            elif event.button == 5:
                max_scroll = max(0, total - list_h)
                self.scroll_y = min(max_scroll, self.scroll_y + line_h * 3)
                self.auto_scroll = (self.scroll_y >= max_scroll - 5)
        return None


# ─── Error Banner ───────────────────────────────────────────────────────────
# A dismissible red banner across the top of the viewport for a recent
# script/engine error — separate from the scrolling Output console, so a
# crash is impossible to miss even if you're not looking at the console.
# Driven by ConsolePanel's error tracking above: call
# console.current_error_banner() each frame and draw it if it returns
# something; draw_error_banner() returns the close-button rect so the
# caller can hit-test dismiss clicks.

_error_banner_font = None


def draw_error_banner(surface, vp_rect, text, count):
    global _error_banner_font
    if not _error_banner_font:
        _error_banner_font = pygame.font.SysFont("Segoe UI", 12)
    font = _error_banner_font

    pad = 8
    label = f"⚠ {text}" if count <= 1 else f"⚠ (x{count}) {text}"
    text_surf = font.render(label, True, (255, 235, 235))
    bar_h = text_surf.get_height() + pad * 2
    bar = pygame.Rect(vp_rect.x, vp_rect.y, vp_rect.width, bar_h)

    bg = pygame.Surface((bar.width, bar.height), pygame.SRCALPHA)
    bg.fill((150, 30, 30, 235))
    surface.blit(bg, bar.topleft)
    pygame.draw.line(surface, (220, 90, 90), (bar.left, bar.bottom - 1), (bar.right, bar.bottom - 1))

    clip = surface.get_clip()
    surface.set_clip(bar.inflate(-64, 0))
    surface.blit(text_surf, (bar.x + pad, bar.y + pad))
    surface.set_clip(clip)

    close_r = pygame.Rect(bar.right - 26, bar.y + 4, 18, 18)
    mx, my = pygame.mouse.get_pos()
    hov = close_r.collidepoint(mx, my)
    pygame.draw.rect(surface, (200, 70, 70) if hov else (170, 50, 50), close_r, border_radius=3)
    xs = font.render("✕", True, (255, 255, 255))
    surface.blit(xs, (close_r.centerx - xs.get_width() // 2, close_r.centery - xs.get_height() // 2))

    return close_r


# ─── Runtime Watch Panel ────────────────────────────────────────────────────
# Small always-on-top overlay in the corner of the viewport showing live
# `game` (GameState) and `save` (SaveData) key/value contents during Play —
# toggled with F6. Read-only; it's for watching values change while you
# test, not for editing them.

_watch_font = None


def draw_watch_panel(surface, vp_rect, game_state, save_data):
    global _watch_font
    if not _watch_font:
        _watch_font = pygame.font.SysFont("Consolas", 12)
    font = _watch_font

    def _fmt(store):
        keys = store.keys() if store else []
        if not keys:
            return ["(empty)"]
        out = []
        for k in sorted(keys):
            try:
                val_repr = repr(store.get(k))
            except Exception:
                val_repr = "<?>"
            if len(val_repr) > 28:
                val_repr = val_repr[:25] + "..."
            out.append(f"{k} = {val_repr}")
        return out

    lines = [("── game ──", True)]
    lines += [(l, False) for l in _fmt(game_state)]
    lines += [("── save ──", True)]
    lines += [(l, False) for l in _fmt(save_data)]

    line_h = font.get_linesize()
    w = 260
    h = min(vp_rect.height - 16, line_h * len(lines) + 16)
    panel = pygame.Rect(vp_rect.right - w - 8, vp_rect.top + 8, w, h)

    bg = pygame.Surface((panel.width, panel.height), pygame.SRCALPHA)
    bg.fill((20, 20, 28, 225))
    surface.blit(bg, panel.topleft)
    pygame.draw.rect(surface, (90, 110, 170), panel, 1, border_radius=4)

    clip = surface.get_clip()
    surface.set_clip(panel)
    y = panel.y + 6
    for text, is_header in lines:
        color = (150, 190, 255) if is_header else (220, 220, 220)
        surf = font.render(text, True, color)
        surface.blit(surf, (panel.x + 8, y))
        y += line_h
        if y > panel.bottom:
            break
    surface.set_clip(clip)


# ─── Debug / Profiler Overlay (F11) ───────────────────────────────────────────

_watch_font = None
_COUNT_MAX = 60   # rolling perf history stored per frame (see Engine._perf)


def _debug_stats(engine):
    """Collect the numbers the overlay shows. Uses getattr + try/except so a
    missing attribute never crashes the overlay."""
    stats = {}

    def _safe(obj, attr, default=0):
        return getattr(obj, attr, default) if obj is not None else default

    # ── Performance ──
    recall = 0.05   # seconds of history to average over
    n = _COUNT_MAX
    upd = _safe(engine, "_perf", {}).get("update_ms", [])[-n:]
    drw = _safe(engine, "_perf", {}).get("draw_ms", [])[-n:]

    def _fmt_ms(arr):
        if not arr:
            return "--"
        avg = sum(arr) / len(arr)
        return f"{avg * 1000:.1f}ms"

    stats["fps"] = _safe(engine, "clock", None)
    try:
        fps_v = engine.clock.get_fps()
    except Exception:
        fps_v = 0.0
    stats["fps_v"] = fps_v

    def _avg_ms(arr):
        return (sum(arr) / len(arr) * 1000.0) if arr else 0.0
    stats["upd_avg"] = _fmt_ms(upd)
    stats["drw_avg"] = _fmt_ms(drw)
    stats["frame_info"] = f"{_avg_ms(upd) + _avg_ms(drw):.2f}"
    try:  # rolling min/max over the window
        stats["upd_min"] = f"{min(upd) * 1000:.1f}ms" if upd else "--"
        stats["upd_max"] = f"{max(upd) * 1000:.1f}ms" if upd else "--"
        stats["drw_min"] = f"{min(drw) * 1000:.1f}ms" if drw else "--"
        stats["drw_max"] = f"{max(drw) * 1000:.1f}ms" if drw else "--"
    except Exception:
        stats["upd_min"] = stats["upd_max"] = stats["drw_min"] = stats["drw_max"] = "--"
    stats["dt"] = f"{_safe(engine, '_dt', 0.016):.4f}s"

    # ── World ──
    world = _safe(engine, "world", None)
    objs = _safe(world, "objects", [])
    stats["n_objects"] = len(objs)
    by_type = {}
    comp_counts = {}
    for o in objs:
        t = _safe(o, "object_type", "?")
        by_type[t] = by_type.get(t, 0) + 1
        for c in _safe(o, "components", []):
            ct = _safe(c, "comp_type", "?")
            comp_counts[ct] = comp_counts.get(ct, 0) + 1
    stats["obj_breakdown"] = ", ".join(f"{t} {n}" for t, n in
                                       sorted(by_type.items(), key=lambda kv: -kv[1]))
    stats["comp_breakdown"] = ", ".join(f"{t} {n}" for t, n in
                                        sorted(comp_counts.items(), key=lambda kv: -kv[1]))

    # ── Runtime subsystems ──
    scripts = _safe(engine, "scripts", None)
    stats["n_world_scripts"] = len(_safe(world, "world_scripts", []))
    stats["n_script_instances"] = len(_safe(scripts, "_instances", []))
    stats["n_sequences"] = len(_safe(scripts, "_sequences", []))
    stats["n_tweens"] = len(_safe(_safe(engine, "tweens", None), "_tweens", []))
    timers = _safe(engine, "timers", None)
    stats["n_timers"] = len(_safe(timers, "_timers", [])) if timers else "--"

    # ── Time tracker ──
    tt = _safe(engine, "time_tracker", None)
    stats["frame"] = _safe(tt, "frame", 0)
    stats["elapsed"] = _safe(tt, "elapsed", 0.0)
    stats["timescale"] = _safe(tt, "scale", 1.0)

    # ── Camera ──
    cam = getattr(world, "camera", None)
    stats["cam_pos"] = (_safe(cam, "x", 0.0), _safe(cam, "y", 0.0))
    stats["cam_zoom"] = _safe(cam, "zoom", 1.0) if cam is not None else 1.0
    stats["cam_follow"] = _safe(cam, "follow_target", None) or (getattr(cam, "name", None) if cam is not None else None)

    # ── Game state ──
    gs = _safe(engine, "game_state", None)
    try:
        gk = list(gs.keys())[:6] if gs is not None else []
        stats["game_kv"] = ", ".join(f"{k}={gs.get(k)!r}" for k in gk) if gk else "(empty)"
    except Exception:
        stats["game_kv"] = "(empty)"
    sd = _safe(engine, "save_data", None)
    try:
        sk = sd.keys() if sd is not None else []
        stats["save_kv"] = ", ".join(f"{k}={sd.get(k)!r}" for k in list(sk)[:6]) if list(sk) else "(empty)"
    except Exception:
        stats["save_kv"] = "(empty)"

    stats["is_playing"] = bool(_safe(engine, "is_playing", False))
    stats["project"] = _safe(engine, "_current_project", None)
    return stats


def draw_debug_overlay(surface, vp_rect, engine):
    """F11 — live profiler/statistics panel, drawn over the viewport."""
    global _watch_font
    if not _watch_font:
        _watch_font = pygame.font.SysFont("Consolas", 12)
    font = _watch_font
    stats = _debug_stats(engine)

    fps = stats["fps_v"]
    lines = [
        ("── Performance ──", True),
        (f"FPS: {fps:.0f}   target: 60", False),
        (f"update: {stats['upd_avg']}  (min {stats['upd_min']} / max {stats['upd_max']})", False),
        (f"draw:   {stats['drw_avg']}  (min {stats['drw_min']} / max {stats['drw_max']})", False),
        (f"frame total ~ {stats['frame_info']}ms   dt {stats['dt']}", False),
        (f"frame #{stats['frame']}   elapsed {stats['elapsed']:.1f}s   time.scale {stats['timescale']}", False),
        ("── World ──", True),
        (f"objects: {stats['n_objects']}   {stats['obj_breakdown']}", False),
        (f"components: {stats['comp_breakdown']}", False),
        (f"world scripts: {stats['n_world_scripts']}   script instances: {stats['n_script_instances']}"
         f"   sequences: {stats['n_sequences']}", False),
        (f"tweens: {stats['n_tweens']}   timers: {stats['n_timers']}", False),
        ("── Camera ──", True),
        (f"pos: {stats['cam_pos'][0]:.0f}, {stats['cam_pos'][1]:.0f}   zoom: {stats['cam_zoom']:.2f}"
         f"   follow: {stats['cam_follow'] or '—'}", False),
        ("── State ──", True),
        (f"playing: {stats['is_playing']}   project: {stats['project'] or '(unsaved)'}", False),
        (f"game: {stats['game_kv']}", False),
        (f"save: {stats['save_kv']}", False),
    ]

    line_h = font.get_linesize()
    w = 300
    h = min(vp_rect.height - 16, line_h * len(lines) + 18)
    panel = pygame.Rect(vp_rect.right - w - 8, vp_rect.top + 8, w, h)

    bg = pygame.Surface((panel.width, panel.height), pygame.SRCALPHA)
    bg.fill((18, 22, 30, 230))
    surface.blit(bg, panel.topleft)
    pygame.draw.rect(surface, (110, 180, 120), panel, 1, border_radius=4)

    clip = surface.get_clip()
    surface.set_clip(panel)
    y = panel.y + 7
    for text, is_header in lines:
        color = (150, 230, 170) if is_header else (225, 228, 232)
        surf = font.render(text, True, color)
        surface.blit(surf, (panel.x + 8, y))
        y += line_h
        if y > panel.bottom:
            break
    surface.set_clip(clip)

class ContextMenu:
    """Right-click context menu in the viewport."""
    
    ITEM_H = 24
    WIDTH = 190
    
    def __init__(self):
        self.visible = False
        self.x = 0
        self.y = 0
        self.items = []
        self.font = None

    def show(self, x, y, has_selection, has_world_selection=False):
        self.visible = True
        self.x = x
        self.y = y
        self.items = ["Add Part", "Add Sprite"]
        if has_selection:
            self.items += ["─────────", "Copy", "Duplicate", "Delete"]
        if has_world_selection:
            self.items += ["─────────", "Add Health Bar", "Add Dialogue Box"]
            self.items += ["─────────", "Save as Prefab"]
        self.items += ["─────────", "Paste"]

    def hide(self):
        self.visible = False

    def draw(self, surface):
        if not self.visible:
            return
        if not self.font:
            self.font = pygame.font.SysFont("Segoe UI", 12)
        
        h = len(self.items) * self.ITEM_H + 6
        menu_rect = pygame.Rect(self.x, self.y, self.WIDTH, h)
        
        # Keep on screen
        sw, sh = surface.get_size()
        if menu_rect.right > sw:
            menu_rect.x = sw - self.WIDTH - 4
        if menu_rect.bottom > sh:
            menu_rect.y = sh - h - 4
        self.x, self.y = menu_rect.x, menu_rect.y

        pygame.draw.rect(surface, (45, 45, 45), menu_rect, border_radius=4)
        pygame.draw.rect(surface, BORDER, menu_rect, 1, border_radius=4)
        
        mx, my = pygame.mouse.get_pos()
        for i, item in enumerate(self.items):
            row = pygame.Rect(menu_rect.x + 2, menu_rect.y + 3 + i * self.ITEM_H,
                              self.WIDTH - 4, self.ITEM_H)
            if item.startswith("─"):
                pygame.draw.line(surface, BORDER,
                                 (row.x + 4, row.centery), (row.right - 4, row.centery))
                continue
            if row.collidepoint(mx, my):
                pygame.draw.rect(surface, ACCENT, row, border_radius=3)
            label = self.font.render(item, True, TEXT_WHITE)
            surface.blit(label, (row.x + 8, row.centery - label.get_height() // 2))

    def handle_event(self, event):
        """Returns clicked item string or None. Hides on outside click."""
        if not self.visible:
            return None
        if event.type == pygame.MOUSEBUTTONDOWN:
            if event.button == 1:
                mx, my = event.pos
                for i, item in enumerate(self.items):
                    if item.startswith("─"):
                        continue
                    row = pygame.Rect(self.x + 2, self.y + 3 + i * self.ITEM_H,
                                      self.WIDTH - 4, self.ITEM_H)
                    if row.collidepoint(mx, my):
                        self.hide()
                        return item
                self.hide()
        if event.type == pygame.KEYDOWN and event.key == pygame.K_ESCAPE:
            self.hide()
        return None


# ─── Script Editor Panel ──────────────────────────────────────────────────────

# Keyword sets for syntax highlighting
_KW_BLUE    = {"def", "class", "return", "if", "elif", "else", "for", "while",
               "in", "not", "and", "or", "import", "from", "as", "pass",
               "break", "continue", "lambda", "yield", "with", "try", "except",
               "finally", "raise", "del", "global", "nonlocal", "True", "False", "None"}
_KW_PURPLE  = {"self", "world", "input", "math", "pygame", "print"}
_KW_YELLOW  = {"on_start", "on_update", "on_keydown"}

_COL_KW     = (86, 156, 214)    # blue — keywords
_COL_FN     = (220, 220, 170)   # yellow — function names
_COL_API    = (156, 220, 254)   # light blue — api globals
_COL_STR    = (206, 145, 120)   # orange — strings
_COL_CMT    = (106, 153, 85)    # green — comments
_COL_NUM    = (181, 206, 168)   # light green — numbers
_COL_PLAIN  = (212, 212, 212)   # default text


def _tokenize_line(line):
    """
    Very simple tokenizer for one line of Python.
    Returns list of (text, color) segments.
    """
    # Whole-line comment
    stripped = line.lstrip()
    if stripped.startswith("#"):
        return [(line, _COL_CMT)]

    tokens = []
    i = 0
    n = len(line)

    while i < n:
        ch = line[i]

        # Inline comment
        if ch == "#":
            tokens.append((line[i:], _COL_CMT))
            break

        # String literals (single or double, not multi-line)
        if ch in ('"', "'"):
            quote = ch
            j = i + 1
            while j < n and line[j] != quote:
                if line[j] == "\\" and j + 1 < n:
                    j += 1
                j += 1
            j += 1
            tokens.append((line[i:j], _COL_STR))
            i = j
            continue

        # Number
        if ch.isdigit() or (ch == "." and i + 1 < n and line[i + 1].isdigit()):
            j = i
            while j < n and (line[j].isdigit() or line[j] in ".eE_"):
                j += 1
            tokens.append((line[i:j], _COL_NUM))
            i = j
            continue

        # Identifier / keyword
        if ch.isalpha() or ch == "_":
            j = i
            while j < n and (line[j].isalnum() or line[j] == "_"):
                j += 1
            word = line[i:j]
            if word in _KW_YELLOW:
                color = _COL_FN
            elif word in _KW_BLUE:
                color = _COL_KW
            elif word in _KW_PURPLE:
                color = _COL_API
            else:
                color = _COL_PLAIN
            tokens.append((word, color))
            i = j
            continue

        # Punctuation / operator — group runs
        j = i
        while j < n and not (line[j].isalnum() or line[j] in ("_", '"', "'", "#")):
            j += 1
        tokens.append((line[i:j], _COL_PLAIN))
        i = j

    return tokens


def _make_template(obj_type, name):
    """Generate a context-aware template based on object type."""

    if obj_type == "Behavior":
        return f"""\
# Reusable Behavior — {name}
# Attach this asset with a Behavior component. Each object gets its own
# script state and prop() values, even though the code is shared.

speed = prop("speed", 100.0, "float", "Behavior Speed")

def on_start():
    pass

def on_update(dt):
    pass
"""

    if obj_type == "World":
        return f"""\
# World Script — {name}
# Not attached to any object — for global game logic and variables
# (a game manager, wave/level state, score tracking, etc).
#
# self.props / prop()  — world-level variables, shown in the World
#                         Scripts panel instead of an object's Properties
# world                — find/control any object, camera, scenes, gravity
# game                 — in-memory state EVERY script (object or world) shares
# emit(...)            — broadcast an event any script can listen for
#
# destroy() here always needs an explicit target — there's no "self
# object" to default to, e.g. destroy(world.find("Enemy1"))

wave = prop("wave", 1, "int", "Current Wave")

def on_start():
    game.set("score", 0)
    print(f"Game manager started — wave {{wave}}")

def on_update(dt):
    pass

def on_keydown(key):
    if key == "r":
        world.restart()

def on_score_changed(amount):
    game.increment("score", amount)
    print(f"Score: {{game.get('score', 0)}}")
"""

    if obj_type == "UIButton":
        return f"""\
# Script attached directly to {name} (UIButton)
#
# self        — this button (self.text, self.visible, self.color…)
# world       — access other objects
# tween(...)  — animate properties
#
# on_click fires when THIS button is clicked (no need to check button_name)
# on_button_click fires when ANY button in the scene is clicked

def on_start():
    pass   # runs once when Play is pressed

def on_click():
    # Called when THIS button is clicked
    print("{name} was clicked!")
    # Examples:
    # world.find("MainMenu").visible = False
    # tween(self, "alpha", 0, 0.3, "ease_in")

def on_button_click(button_name):
    # Called when ANY button is clicked — useful for reacting to other buttons
    pass
"""

    if obj_type == "UILabel":
        return f"""\
# Script attached to {name} (UILabel)
#
# self.text   — change the displayed text
# self.color  — not applicable; use self.text_color for text color
# self.visible — show/hide

score = prop("score", 0, "int", "Score")

def on_start():
    self.text = f"Score: {{score}}"

def on_update(dt):
    # Keep label in sync with a value
    # self.text = f"HP: {{world.find('Player').props['hp']}}"
    pass
"""

    if obj_type == "UIBar":
        return f"""\
# Script attached to {name} (UIBar)
#
# self.value      — current fill amount
# self.max_value  — maximum value
# self.color      — fill colour

def on_start():
    self.value     = 100
    self.max_value = 100

def on_update(dt):
    # Sync with a world object's prop
    player = world.find("Player")
    if player and "hp" in player.props:
        self.value = player.props["hp"]
"""

    if obj_type == "UISlider":
        return f"""\
# Script attached to {name} (UISlider)
#
# self.value      — current value (between min_value and max_value)
# on_slider_change fires whenever the slider is dragged

def on_start():
    self.min_value = 0.0
    self.max_value = 1.0
    self.value     = 0.5

def on_slider_change(slider_name, value):
    if slider_name == "{name}":
        print(f"Slider value: {{value:.2f}}")
        # Example: control volume, speed etc.
"""

    if obj_type == "UIImage":
        return f"""\
# Script attached to {name} (UIImage)
#
# self.image_path — path to image file
# self.scale_mode — stretch / fit / fill / tile / none
# self.alpha      — transparency 0-255
# self.visible    — show/hide

def on_start():
    pass

def on_update(dt):
    pass
"""

    if obj_type == "UICheckbox":
        return f"""\
# Script attached to {name} (UICheckbox)
# Read/write self.value. This fires when the checkbox is clicked.

def on_start():
    self.text = "Enable option"
    self.value = False

def on_change(value):
    print("Enabled:", value)
"""

    if obj_type == "UIDropdown":
        return f"""\
# Script attached to {name} (UIDropdown)
# Set options with a | separated string; read the selected self.value.

def on_start():
    self.options_text = "Easy | Normal | Hard"

def on_change(value):
    print("Selected:", value)
"""

    if obj_type == "UIPanel":
        return f"""\
# Script attached to {name} (UIPanel)
#
# self.visible — show/hide the panel AND all its children
# self.x, self.y — panel position (can be tweened)
# on_panel_close fires when the X button is clicked

def on_start():
    self.visible = True

def on_panel_close(panel_name):
    if panel_name == "{name}":
        print("Panel closed")

def on_button_click(button_name):
    # React to buttons that are children of this panel
    if button_name == "CloseBtn":
        tween(self, "alpha", 0, 0.3, "ease_in", on_done=lambda: hide(self))
    if button_name == "PlayBtn":
        self.visible = False

def hide(panel):
    panel.visible = False
"""

    if obj_type == "Camera":
        return f"""\
# Script for {name} (Camera)

def on_start():
    self.follow_target = "Player"   # object name to follow
    self.follow_speed  = 5.0        # 0 = instant, higher = smoother lag
    self.deadzone_w    = 80
    self.deadzone_h    = 40

def on_update(dt):
    pass

def on_keydown(key):
    if key == "r": self.shake(10.0)
    if key == "z": self.set_zoom(2.0)
    if key == "x": self.set_zoom(1.0)
"""

    # Default — Part/Sprite
    return f"""\
# Script for {name}
#
# LIFECYCLE:
#   on_start()                       — runs once when Play is pressed
#   on_update(dt)                    — runs every frame
#   on_keydown(key)                  — key just pressed
#   on_collision_enter(other, side)  — first frame touching an object
#   on_collision_exit(other, side)   — first frame after leaving
#
# GLOBALS:
#   self, world, input, math, prop(), tween(), tween_cancel()

SPEED = 200

def on_start():
    pass

def on_update(dt):
    if input.key("right"): self.x += SPEED * dt
    if input.key("left"):  self.x -= SPEED * dt
    if input.key("up"):    self.y -= SPEED * dt
    if input.key("down"):  self.y += SPEED * dt

def on_keydown(key):
    pass

def on_collision_enter(other, side):
    pass
"""


TEMPLATE_SCRIPT = _make_template("Part", "{name}")


# ─── Script API knowledge base (autocomplete / parameter hints / hover docs) ──

from engine_api import (
    API_GLOBALS, API_MEMBERS, API_SIGNATURES, API_DOCS,
)


class ScriptEditorPanel:
    """
    Full-screen overlay code editor for writing scripts on game objects.
    Opened by clicking 'Edit Script' in the Properties panel or pressing F2.
    """

    LINE_H = 20
    GUTTER_W = 46
    PADDING = 8

    def __init__(self):
        self.visible = False
        self.obj = None
        self.lines = [""]
        self.cursor_line = 0
        self.cursor_col = 0
        self.scroll_y = 0
        self.font = None
        self._undo_stack = []
        self._rect = None
        self._saved_callback = None
        # Text selection
        self._sel_start  = None   # (line, col) anchor
        self._sel_end    = None   # (line, col) active end
        self._selecting  = False  # mouse-drag selection
        self._code_rect_cache = None  # code area rect, refreshed each click
        # Internal clipboard (separate from OS clipboard)
        self._clipboard  = ""
        self._comp       = None   # ScriptComponent being edited, or None

        # ── AI Assistant State ────────────────────────────────────────────────
        self._ai_prompt_open = False
        self._ai_input = ""
        self._ai_status = ""
        self._ai_loading = False
        self._ai_result = None       # ("code", str) | ("error", str) set by worker
        self._ai_cancelled = False

        # ── Snippet library dropdown ──────────────────────────────────────────
        self._snippets_open = False
        self._snippets_items = []        # loaded lazily from ScriptLibrary
        self._snippets_rect = None       # toggle button rect, set each draw
        self._snippet_item_rects = {}    # snippet name -> row rect
        self._snippet_scroll = 0         # scroll offset into the item list

        # ── Autocomplete / parameter hints / hover docs / error underline ──────
        self._autocomplete_items = []
        self._autocomplete_index = 0
        self._autocomplete_active = False
        self._autocomplete_base = None
        self._autocomplete_prefix = ""
        self._autocomplete_start_col = 0
        self._syntax_error = None            # (line_no, message) or None
        self._last_checked_source = None     # throttle: only recompile when text actually changed
        self._hover_tooltip = None           # (text, screen_x, screen_y) computed each draw()

    def open(self, obj, on_save_callback=None):
        """Open editor for a given object (or a WorldScript — anything
        with .script/.name works)."""
        self.obj = obj
        self._comp = None   # clear any stale component ref from a previous open_component()
        self._saved_callback = on_save_callback
        obj_type = getattr(obj, "object_type", "Part")
        if obj.script.strip():
            script = obj.script
        else:
            script = _make_template(obj_type, obj.name)
        self.lines = script.split("\n")
        self.cursor_line = 0
        self.cursor_col = 0
        self.scroll_y = 0
        self._undo_stack = []
        self._sel_start = None   # (line, col) selection start
        self._sel_end   = None   # (line, col) selection end
        self._reset_assist_state()
        self.visible = True

    def close(self):
        self.visible = False
        self.obj = None
        self._comp = None

    def open_component(self, obj, comp, on_save_callback=None):
        """Open editor for a component script."""
        self.obj  = obj
        self._comp = comp
        self._saved_callback = on_save_callback
        obj_type = getattr(obj, "object_type", "Part")
        if comp.script.strip():
            script = comp.script
        else:
            from ui import _make_template
            script = _make_template(obj_type, obj.name)
        self.lines = script.split("\n")
        self.cursor_line = 0
        self.cursor_col  = 0
        self.scroll_y    = 0
        self._undo_stack = []
        self._sel_start  = None
        self._sel_end    = None
        self._reset_assist_state()
        self.visible     = True

    def _reset_assist_state(self):
        self._autocomplete_active = False
        self._autocomplete_items = []
        self._syntax_error = None
        self._last_checked_source = None
        self._hover_tooltip = None
        self._snippets_open = False
        self._snippet_scroll = 0

    def _get_rect(self, screen_w, screen_h):
        pad = 40
        return pygame.Rect(pad, pad, screen_w - pad * 2, screen_h - pad * 2)

    def draw(self, surface):
        if not self.visible:
            return
        self._poll_ai_result()
        if not self.font:
            self.font = pygame.font.SysFont("Courier New", 16)

        sw, sh = surface.get_size()
        rect = self._get_rect(sw, sh)
        self._rect = rect
        line_h = self.LINE_H

        # Dim background overlay
        overlay = pygame.Surface((sw, sh), pygame.SRCALPHA)
        overlay.fill((0, 0, 0, 180))
        surface.blit(overlay, (0, 0))

        # Editor background
        pygame.draw.rect(surface, (25, 25, 25), rect, border_radius=6)
        pygame.draw.rect(surface, ACCENT, rect, 2, border_radius=6)

        # ── Title bar ─────────────────────────────────────────────────────────
        title_rect = pygame.Rect(rect.x, rect.y, rect.width, 32)
        pygame.draw.rect(surface, (35, 35, 50), title_rect,
                         border_top_left_radius=6, border_top_right_radius=6)
        name = self.obj.name if self.obj else "Script"
        comp = getattr(self, "_comp", None)
        if comp:
            title_str = f"  Script Editor — {name} / {comp.name}  |  Ctrl+S to apply  |  Esc to close"
        else:
            title_str = f"  Script Editor — {name}  |  Ctrl+S to apply  |  Esc to close"
        title_font = pygame.font.SysFont("Segoe UI", 13)
        tl = title_font.render(title_str, True, TEXT_DIM)
        surface.blit(tl, (rect.x + 10, title_rect.centery - tl.get_height() // 2))

        # Close button
        close_rect = pygame.Rect(rect.right - 30, rect.y + 6, 20, 20)
        mx, my = pygame.mouse.get_pos()
        close_hover = close_rect.collidepoint(mx, my)
        pygame.draw.rect(surface, (180, 60, 60) if close_hover else (80, 40, 40),
                         close_rect, border_radius=3)
        xl = title_font.render("✕", True, TEXT_WHITE)
        surface.blit(xl, (close_rect.centerx - xl.get_width() // 2,
                           close_rect.centery - xl.get_height() // 2))

        # ── Apply button ──────────────────────────────────────────────────────
        apply_rect = pygame.Rect(rect.right - 120, rect.y + 6, 82, 20)
        apply_hover = apply_rect.collidepoint(mx, my)
        pygame.draw.rect(surface, (30, 100, 30) if apply_hover else (20, 70, 20),
                         apply_rect, border_radius=3)
        al = title_font.render("▶ Apply", True, (100, 255, 100))
        surface.blit(al, (apply_rect.centerx - al.get_width() // 2,
                           apply_rect.centery - al.get_height() // 2))

        # ── AI Assistant button ───────────────────────────────────────────────
        ai_rect = pygame.Rect(rect.right - 326, rect.y + 6, 102, 20)
        ai_hover = ai_rect.collidepoint(mx, my)
        pygame.draw.rect(surface, (80, 50, 100) if ai_hover else (55, 30, 75),
                         ai_rect, border_radius=3)
        ail = title_font.render("✨ AI Assist (Ctrl+K)", True, (230, 180, 255))
        surface.blit(ail, (ai_rect.centerx - ail.get_width() // 2,
                           ai_rect.centery - ail.get_height() // 2))
        self._ai_btn_rect = ai_rect

        # ── Save to Library button ──────────────────────────────────────────────
        save_lib_rect = pygame.Rect(rect.right - 424, rect.y + 6, 90, 20)
        save_lib_hover = save_lib_rect.collidepoint(mx, my)
        pygame.draw.rect(surface, (60, 40, 90) if save_lib_hover else (42, 28, 62),
                         save_lib_rect, border_radius=3)
        sl = title_font.render("📚 Save", True, (210, 180, 255))
        surface.blit(sl, (save_lib_rect.centerx - sl.get_width() // 2,
                          save_lib_rect.centery - sl.get_height() // 2))
        self._save_lib_rect = save_lib_rect

        # ── Asset Library button (opens the library on top of the editor) ──────
        assets_rect = pygame.Rect(rect.right - 616, rect.y + 6, 86, 20)
        assets_hover = assets_rect.collidepoint(mx, my)
        pygame.draw.rect(surface, (44, 70, 96) if assets_hover else (30, 48, 66),
                         assets_rect, border_radius=3)
        asl = title_font.render("📦 Assets", True, (170, 215, 255))
        surface.blit(asl, (assets_rect.centerx - asl.get_width() // 2,
                           assets_rect.centery - asl.get_height() // 2))
        self._assets_rect = assets_rect

        # ── Snippets dropdown button (inserts a built-in / saved snippet) ──────
        snip_rect = pygame.Rect(rect.right - 522, rect.y + 6, 90, 20)
        snip_hover = snip_rect.collidepoint(mx, my)
        pygame.draw.rect(surface, (52, 82, 46) if snip_hover else (36, 56, 32),
                         snip_rect, border_radius=3)
        snl = title_font.render("🧩 Snippets", True, (200, 255, 190))
        surface.blit(snl, (snip_rect.centerx - snl.get_width() // 2,
                           snip_rect.centery - snl.get_height() // 2))
        self._snippets_rect = snip_rect

        # Dropdown list of available snippets
        if self._snippets_open:
            self._draw_snippet_list(surface, rect)

        # ── Code area ─────────────────────────────────────────────────────────
        code_rect = pygame.Rect(rect.x, rect.y + 32, rect.width, rect.height - 32)
        surface.set_clip(code_rect)

        visible_lines = (code_rect.height) // line_h
        gw = self.GUTTER_W

        for i in range(visible_lines + 2):
            li = i + self.scroll_y
            if li >= len(self.lines):
                break
            y = code_rect.y + i * line_h + 2

            # Highlight current line background
            if li == self.cursor_line:
                pygame.draw.rect(surface, (40, 44, 52),
                                 (code_rect.x + gw, y - 1, code_rect.width - gw, line_h))

            # Selection highlight
            sel_s, sel_e = self._norm_sel() if hasattr(self,'_norm_sel') else (None,None)
            if sel_s and sel_e and sel_s != sel_e:
                ssl, ssc = sel_s; sel, sec = sel_e
                if ssl <= li <= sel:
                    line_text_full = self.lines[li]
                    # Compute highlight x range
                    if li == ssl:
                        hx_start = self.font.size(line_text_full[:ssc])[0]
                    else:
                        hx_start = 0
                    if li == sel:
                        hx_end = self.font.size(line_text_full[:sec])[0]
                    else:
                        hx_end = self.font.size(line_text_full)[0] + 4
                    hx = code_rect.x + gw + self.PADDING + hx_start
                    hw = max(4, hx_end - hx_start)
                    hs = pygame.Surface((hw, line_h), pygame.SRCALPHA)
                    hs.fill((80, 140, 220, 90))
                    surface.blit(hs, (hx, y))

            # Line number
            ln_surf = self.font.render(str(li + 1), True, (80, 80, 80))
            surface.blit(ln_surf, (code_rect.x + gw - ln_surf.get_width() - 4, y))

            # Gutter separator
            pygame.draw.line(surface, (50, 50, 50),
                             (code_rect.x + gw - 1, y),
                             (code_rect.x + gw - 1, y + line_h))

            # Syntax-highlighted tokens
            line_text = self.lines[li]
            tx = code_rect.x + gw + self.PADDING
            for tok, col in _tokenize_line(line_text):
                tok_surf = self.font.render(tok, True, col)
                surface.blit(tok_surf, (tx, y))
                tx += tok_surf.get_width()

            # Error underline — a wavy red line under the whole line's
            # text, plus a small gutter marker, when this is the line
            # compile() is currently failing on (see _check_syntax).
            if self._syntax_error and self._syntax_error[0] - 1 == li:
                err_x0 = code_rect.x + gw + self.PADDING
                err_y = y + line_h - 3
                seg = 4
                x = err_x0
                up = True
                while x < tx:
                    x2 = min(tx, x + seg)
                    y1 = err_y - (2 if up else 0)
                    y2 = err_y - (0 if up else 2)
                    pygame.draw.line(surface, (230, 80, 80), (x, y1), (x2, y2), 1)
                    x = x2
                    up = not up
                marker = self.font.render("❗", True, (230, 80, 80))
                surface.blit(marker, (code_rect.x + 2, y))

            # Draw cursor on current line
            if li == self.cursor_line:
                pre = self.lines[li][:self.cursor_col]
                pre_w = self.font.size(pre)[0]
                cx = code_rect.x + gw + self.PADDING + pre_w
                # Blinking cursor
                if (pygame.time.get_ticks() // 500) % 2 == 0:
                    pygame.draw.line(surface, TEXT_WHITE,
                                     (cx, y), (cx, y + line_h - 2), 2)

        surface.set_clip(None)

        # ── Autocomplete popup ───────────────────────────────────────────────────
        if self._autocomplete_active and self._autocomplete_items:
            self._draw_autocomplete_popup(surface, code_rect)
        else:
            # Parameter hint (only when the popup isn't covering the same area)
            self._draw_param_hint(surface, code_rect)

        # ── Hover documentation tooltip ───────────────────────────────────────────
        mx, my = pygame.mouse.get_pos()
        if code_rect.collidepoint(mx, my):
            hover = self._pos_to_line_col((mx, my), code_rect)
            if hover:
                hli, hcol = hover
                hbase, hprefix, _ = self._word_context_at(hli, hcol)
                key = f"{hbase}.{hprefix}" if hbase else hprefix
                doc = API_DOCS.get(key) or (API_DOCS.get(hprefix) if not hbase else None)
                if doc and (hbase or hprefix in API_GLOBALS or hprefix in API_DOCS):
                    self._draw_tooltip(surface, mx + 14, my + 16, key, doc)

        # Scrollbar
        total_h = len(self.lines) * line_h
        if total_h > code_rect.height:
            bar_h = max(20, int(code_rect.height * code_rect.height / total_h))
            max_scroll_px = total_h - code_rect.height
            bar_y = code_rect.y + int(self.scroll_y * line_h / max_scroll_px *
                                      (code_rect.height - bar_h))
            pygame.draw.rect(surface, (70, 70, 70),
                             (rect.right - 8, bar_y, 6, bar_h), border_radius=3)

        # Bottom status bar
        if self._syntax_error:
            eline, emsg = self._syntax_error
            status = f"⚠ Line {eline}: {emsg}"
            sf = pygame.font.SysFont("Courier New", 11)
            ss = sf.render(status, True, (255, 140, 140))
        else:
            status = f"Ln {self.cursor_line + 1}, Col {self.cursor_col + 1}  |  {len(self.lines)} lines"
            sf = pygame.font.SysFont("Courier New", 11)
            ss = sf.render(status, True, TEXT_DIM)
        surface.blit(ss, (rect.x + 8, rect.bottom - ss.get_height() - 4))

        # ── AI modal overlay ──────────────────────────────────────────────────
        if getattr(self, "_ai_prompt_open", False):
            self._draw_ai_modal(surface, rect)

    def _cursor_screen_pos(self, code_rect):
        """Top-left screen pixel of the text cursor's current position,
        for anchoring the autocomplete popup / parameter hint box."""
        li = self.cursor_line
        row_on_screen = li - self.scroll_y
        y = code_rect.y + row_on_screen * self.LINE_H + 2
        pre = self.lines[li][:self.cursor_col]
        x = code_rect.x + self.GUTTER_W + self.PADDING + self.font.size(pre)[0]
        return x, y

    def _draw_autocomplete_popup(self, surface, code_rect):
        cx, cy = self._cursor_screen_pos(code_rect)
        row_h = 18
        w = max(120, max(self.font.size(it)[0] for it in self._autocomplete_items) + 20)
        h = len(self._autocomplete_items) * row_h + 4
        px, py = cx, cy + self.LINE_H
        sw, sh = surface.get_size()
        if py + h > sh:
            py = cy - h  # flip above the cursor if it wouldn't fit below
        if px + w > sw:
            px = sw - w - 4
        pop_r = pygame.Rect(px, py, w, h)
        pygame.draw.rect(surface, (32, 32, 40), pop_r, border_radius=4)
        pygame.draw.rect(surface, ACCENT, pop_r, 1, border_radius=4)
        small = pygame.font.SysFont("Consolas", 13)
        for i, item in enumerate(self._autocomplete_items):
            row_r = pygame.Rect(pop_r.x + 2, pop_r.y + 2 + i * row_h, pop_r.width - 4, row_h)
            if i == self._autocomplete_index:
                pygame.draw.rect(surface, ACCENT_DARK, row_r, border_radius=3)
            label = small.render(item, True, TEXT_WHITE if i == self._autocomplete_index else TEXT)
            surface.blit(label, (row_r.x + 4, row_r.centery - label.get_height() // 2))

    def _draw_param_hint(self, surface, code_rect):
        ctx = self._current_call_context()
        if not ctx:
            return
        name, arg_index = ctx
        sig = API_SIGNATURES.get(name)
        if not sig:
            return
        doc = API_DOCS.get(name)
        cx, cy = self._cursor_screen_pos(code_rect)
        text = f"{name}{sig}"
        small = pygame.font.SysFont("Consolas", 12)
        lines = [text] + ([doc] if doc else [])
        w = max(small.size(l)[0] for l in lines) + 16
        h = len(lines) * 16 + 8
        py = cy - h - 4
        if py < code_rect.y:
            py = cy + self.LINE_H
        box = pygame.Rect(cx, py, w, h)
        sw, sh = surface.get_size()
        if box.right > sw:
            box.x = sw - w - 4
        pygame.draw.rect(surface, (30, 40, 30), box, border_radius=4)
        pygame.draw.rect(surface, (90, 180, 100), box, 1, border_radius=4)
        for i, l in enumerate(lines):
            col = (170, 255, 180) if i == 0 else TEXT_DIM
            ls = small.render(l, True, col)
            surface.blit(ls, (box.x + 8, box.y + 4 + i * 16))

    def _draw_tooltip(self, surface, x, y, title, doc):
        small = pygame.font.SysFont("Segoe UI", 11)
        title_s = small.render(title, True, (200, 220, 255))
        doc_s = small.render(doc, True, TEXT_DIM)
        w = max(title_s.get_width(), doc_s.get_width()) + 16
        h = 36
        sw, sh = surface.get_size()
        if x + w > sw:
            x = sw - w - 4
        if y + h > sh:
            y = y - h - 20
        box = pygame.Rect(x, y, w, h)
        pygame.draw.rect(surface, (26, 30, 42), box, border_radius=4)
        pygame.draw.rect(surface, (80, 110, 160), box, 1, border_radius=4)
        surface.blit(title_s, (box.x + 8, box.y + 4))
        surface.blit(doc_s, (box.x + 8, box.y + 19))

    def _reset_ai_modal_state(self):
        self._ai_input = ""
        self._ai_status = ""
        self._ai_loading = False
        self._ai_cancelled = False
        self._ai_result = None

    def _handle_ai_event(self, event):
        """Handle keyboard/mouse events while the AI prompt modal is open."""
        if event.type == pygame.MOUSEBUTTONDOWN:
            sw, sh = pygame.display.get_surface().get_size()
            rect = self._get_rect(sw, sh)
            modal_w, modal_h = 460, 195
            mx_box = pygame.Rect(rect.centerx - modal_w // 2, rect.centery - modal_h // 2, modal_w, modal_h)
            if not mx_box.collidepoint(event.pos):
                self._ai_prompt_open = False
            return None
        if event.type == pygame.KEYDOWN:
            if event.key == pygame.K_ESCAPE:
                if self._ai_loading:
                    self._ai_cancelled = True
                    self._ai_status = "Cancelling…"
                else:
                    self._ai_prompt_open = False
                return None
            if self._ai_loading:
                return None  # ignore typing while Gemini is generating
            if event.key == pygame.K_RETURN:
                self._run_ai_generation()
                return None
            if event.key == pygame.K_BACKSPACE:
                self._ai_input = self._ai_input[:-1]
                return None
            if event.unicode and ord(event.unicode) >= 32:
                self._ai_input += event.unicode
                return None
        return None

    def _run_ai_generation(self):
        """Generate script code from the prompt.

        Uses the Gemini API when a key is configured (run on a background
        thread so the editor stays responsive); otherwise falls back to the
        built-in keyword templates.
        """
        prompt = self._ai_input.strip()
        if not prompt:
            return
        try:
            import gemini_ai
            has_api = gemini_ai.available()
        except Exception:
            has_api = False

        if has_api:
            comp_types = []
            if self.obj is not None:
                comp_types = [c.comp_type for c in getattr(self.obj, "components", [])]
            comp = getattr(self, "_comp", None)
            context = (
                f"Object name: {self.obj.name if self.obj else '?'}\n"
                f"Object type: {self.obj.object_type if self.obj else '?'}\n"
                f"Components on this object: {', '.join(comp_types) or 'none'}\n"
                f"Script component being edited: {comp.name if comp else '(object script)'}\n"
                f"Existing script lines: {len(self.lines)}"
            )
            self._ai_status = "Generating with Gemini…"
            self._ai_loading = True
            self._ai_cancelled = False
            self._ai_result = None
            threading.Thread(target=self._ai_fetch, args=(prompt, context),
                             daemon=True).start()
        else:
            self._insert_code(self._generate_templates(prompt))
            self._ai_prompt_open = False
            self._ai_input = ""

    def _ai_fetch(self, prompt, context):
        """Worker thread: call Gemini and stash the result on the main panel."""
        try:
            import gemini_ai
            code = gemini_ai.generate_script(prompt, context=context)
        except Exception as e:
            self._ai_result = ("error", str(e))
        else:
            self._ai_result = ("code", code)
        finally:
            self._ai_loading = False

    def _poll_ai_result(self):
        """Called every frame on the main thread; applies finished results."""
        if self._ai_cancelled:
            self._ai_cancelled = False
            self._ai_result = None
            self._ai_status = "Cancelled"
            self._ai_loading = False
            return
        if not self._ai_result:
            return
        kind, payload = self._ai_result
        self._ai_result = None
        if kind == "code" and payload.strip():
            self._insert_code(payload)
            self._ai_prompt_open = False
            self._ai_input = ""
            self._ai_status = "Code inserted"
        else:
            self._ai_status = "⚠ " + (payload if kind == "error" else "Empty response")

    def _insert_code(self, code):
        new_lines = code.split("\n")
        self.lines[self.cursor_line:self.cursor_line + 1] = new_lines
        self.cursor_line = min(self.cursor_line + len(new_lines),
                               max(0, len(self.lines) - 1))
        self.cursor_col = 0

    @staticmethod
    def _normalize_code(code):
        return (code or "").replace("\r\n", "\n").replace("\r", "\n")

    def replace_script(self, code):
        """Replace the entire editor buffer with `code` (undoable)."""
        self._push_undo()
        text = self._normalize_code(code).rstrip("\n")
        self.lines = text.split("\n") if text else [""]
        self.cursor_line = 0
        self.cursor_col = 0
        self.scroll_y = 0
        self._sel_start = None
        self._sel_end = None
        self._syntax_error = None
        self._last_checked_source = None

    def append_code(self, code):
        """Append `code` to the end of the editor buffer (undoable)."""
        self._push_undo()
        text = self._normalize_code(code).rstrip("\n")
        if not text:
            return
        current = "\n".join(self.lines)
        sep = "" if not current.strip() else "\n\n"
        self.lines = (current + sep + text).split("\n")
        self.cursor_line = len(self.lines) - 1
        self.cursor_col = len(self.lines[-1])
        self._sel_start = None
        self._sel_end = None
        self._syntax_error = None
        self._last_checked_source = None

    def _generate_templates(self, prompt):
        """Offline keyword-based fallback when no Gemini API key exists."""
        pl = (prompt or "").lower()
        if "patrol" in pl or "move" in pl or "walk" in pl:
            return '''# AI Generated: Patrol back and forth
SPEED = 120
direction = 1
start_x = self.x

def on_update(dt):
    global direction, start_x
    self.x += SPEED * direction * dt
    if abs(self.x - start_x) > 200:
        direction *= -1
'''
        if "jump" in pl or "gravity" in pl or "platformer" in pl:
            return '''# AI Generated: Platformer jump controller
JUMP_FORCE = -450
SPEED = 200

def on_update(dt):
    # Apply gravity
    self.velocity_y += 800 * dt
    self.y += self.velocity_y * dt

def on_keydown(key):
    if key == "space":
        self.velocity_y = JUMP_FORCE
'''
        if "spin" in pl or "rotate" in pl:
            return '''# AI Generated: Continuous rotation
SPEED = 90.0  # degrees per second

def on_update(dt):
    self.rotation += SPEED * dt
'''
        if "shoot" in pl or "projectile" in pl or "bullet" in pl:
            return '''# AI Generated: Spawner / Projectile firing
def on_keydown(key):
    if key == "space":
        spawner = self.get_component("Spawner")
        if spawner:
            spawner.spawn_now()
'''
        return f'''# AI Generated for: "{prompt}"
def on_start():
    print("AI Script initialized for {getattr(self.obj, 'name', 'Object')}")

def on_update(dt):
    # TODO: implement logic here
    pass
'''

    def _draw_ai_modal(self, surface, rect):
        """Draw the AI Script Assistant modal overlay."""
        sw, sh = surface.get_size()
        modal_w = 460
        modal_h = 195
        mx_box = pygame.Rect(rect.centerx - modal_w // 2, rect.centery - modal_h // 2, modal_w, modal_h)

        overlay = pygame.Surface((sw, sh), pygame.SRCALPHA)
        overlay.fill((0, 0, 0, 140))
        surface.blit(overlay, (0, 0))

        pygame.draw.rect(surface, (32, 28, 44), mx_box, border_radius=8)
        pygame.draw.rect(surface, (150, 90, 200), mx_box, 2, border_radius=8)

        font = pygame.font.SysFont("Segoe UI", 13)
        t = font.render("✨ AI Script Assistant (Prompt)", True, (230, 200, 255))
        surface.blit(t, (mx_box.x + 16, mx_box.y + 14))

        in_r = pygame.Rect(mx_box.x + 16, mx_box.y + 44, modal_w - 32, 32)
        pygame.draw.rect(surface, (20, 18, 28), in_r, border_radius=4)
        if self._ai_loading:
            pygame.draw.rect(surface, (160, 120, 200), in_r, 2, border_radius=4)
        else:
            pygame.draw.rect(surface, (100, 70, 130), in_r, 1, border_radius=4)

        prompt_text = self._ai_input or ""
        it = font.render(prompt_text + "█", True, TEXT_WHITE)
        surface.blit(it, (in_r.x + 8, in_r.centery - it.get_height() // 2))

        if self._ai_loading:
            line, col = "✨ Generating with Gemini… (Esc to cancel)", (230, 180, 255)
        elif self._ai_status.startswith("⚠"):
            line, col = self._ai_status, (255, 140, 140)
        elif self._ai_status:
            line, col = self._ai_status, (150, 255, 170)
        else:
            line, col = "Press Enter to generate code, Esc to cancel", TEXT_DIM
        hint = font.render(line, True, col)
        surface.blit(hint, (mx_box.x + 16, mx_box.y + 105))

    def _load_snippet_items(self):
        """Refresh the snippet list from ScriptLibrary (user files + built-ins)."""
        try:
            from script_library import ScriptLibrary
            self._snippets_items = ScriptLibrary().list_scripts()
        except Exception:
            self._snippets_items = []

    def _insert_snippet(self, name):
        """Insert a snippet from the library at the cursor position."""
        code = None
        try:
            from script_library import ScriptLibrary
            code = ScriptLibrary().load_script(name)
        except Exception:
            code = None
        if not code:
            return
        self._push_undo()
        if self._sel_start and self._sel_end and self._sel_start != self._sel_end:
            self._delete_selection()
        self._insert_text(code.replace("\r\n", "\n").replace("\r", "\n").rstrip("\n"))
        self._snippets_open = False

    def _draw_snippet_list(self, surface, rect):
        """Draw the dropdown panel listing available snippets."""
        sw = surface.get_width()
        small = pygame.font.SysFont("Segoe UI", 12)
        mx, my = pygame.mouse.get_pos()
        if not self._snippets_items:
            self._load_snippet_items()
        item_h = 22
        vis = min(len(self._snippets_items), 14)
        list_w = 280
        list_h = vis * item_h + 8
        btn = self._snippets_rect or pygame.Rect(rect.right - 522, rect.y + 6, 90, 20)
        list_r = pygame.Rect(btn.right - list_w, rect.y + 30, list_w, list_h)
        if list_r.right > sw - 8:
            list_r.x = sw - 8 - list_w
        if not self._snippets_items:
            empty = small.render("(no snippets found)", True, (150, 150, 160))
            pygame.draw.rect(surface, (38, 38, 52), list_r, border_radius=6)
            pygame.draw.rect(surface, ACCENT, list_r, 1, border_radius=6)
            surface.blit(empty, (list_r.x + 10, list_r.centery - empty.get_height() // 2))
            return

        pygame.draw.rect(surface, (38, 38, 54), list_r, border_radius=6)
        pygame.draw.rect(surface, ACCENT, list_r, 1, border_radius=6)
        surface.set_clip(list_r)
        self._snippet_item_rects = {}
        for i in range(vis):
            idx = i + self._snippet_scroll
            if idx >= len(self._snippets_items):
                break
            name = self._snippets_items[idx]
            ir = pygame.Rect(list_r.x, list_r.y + 4 + i * item_h, list_w, item_h)
            hover = ir.collidepoint(mx, my)
            if hover:
                pygame.draw.rect(surface, (70, 70, 105),
                                 (list_r.x + 2, ir.y, list_w - 4, item_h), border_radius=3)
            label = small.render(name, True, (238, 238, 250) if hover else (185, 190, 210))
            surface.blit(label, (list_r.x + 10, ir.centery - label.get_height() // 2))
            self._snippet_item_rects[name] = ir
        surface.set_clip(None)

    def handle_event(self, event):
        """
        Handle all keyboard/mouse input for the editor.
        Returns 'save', 'close', or None.
        """
        self._poll_ai_result()
        result = self._handle_event_inner(event)
        if self.visible:
            self._update_autocomplete()
            self._check_syntax()
        return result

    def _handle_event_inner(self, event):
        if not self.visible:
            return None

        if getattr(self, "_ai_prompt_open", False):
            return self._handle_ai_event(event)

        sw, sh = pygame.display.get_surface().get_size()
        rect = self._get_rect(sw, sh)
        close_rect = pygame.Rect(rect.right - 30, rect.y + 6, 20, 20)
        apply_rect = pygame.Rect(rect.right - 120, rect.y + 6, 82, 20)
        save_lib_rect = pygame.Rect(rect.right - 424, rect.y + 6, 90, 20)

        if event.type == pygame.MOUSEBUTTONDOWN:
            if event.button == 1:
                snip_btn = getattr(self, "_snippets_rect", None)
                if snip_btn and snip_btn.collidepoint(event.pos):
                    self._snippets_open = not self._snippets_open
                    if self._snippets_open and not self._snippets_items:
                        self._load_snippet_items()
                    return None
                # A click inside the snippet dropdown inserts that snippet
                if self._snippets_open:
                    for name, ir in getattr(self, "_snippet_item_rects", {}).items():
                        if ir.collidepoint(event.pos):
                            self._insert_snippet(name)
                            return None
                    # Any other click closes the dropdown, then falls through
                    self._snippets_open = False

                assets_btn = getattr(self, "_assets_rect", None)
                if assets_btn and assets_btn.collidepoint(event.pos):
                    return "open_assets"

                ai_btn = getattr(self, "_ai_btn_rect", None)
                if ai_btn and ai_btn.collidepoint(event.pos):
                    self._ai_prompt_open = not self._ai_prompt_open
                    self._reset_ai_modal_state()
                    return None

                if close_rect.collidepoint(event.pos):
                    return "close"
                if apply_rect.collidepoint(event.pos):
                    self._apply()
                    return "save"
                if save_lib_rect.collidepoint(event.pos):
                    return "save_to_library"
                # Click in code area --> move cursor AND start a drag-selection
                code_rect = pygame.Rect(rect.x, rect.y + 32,
                                        rect.width, rect.height - 32)
                if code_rect.collidepoint(event.pos):
                    self._click_to_cursor(event.pos, code_rect)
                    self._sel_start = (self.cursor_line, self.cursor_col)
                    self._sel_end   = (self.cursor_line, self.cursor_col)
                    self._selecting = True
                    self._code_rect_cache = code_rect
            if event.button == 4:
                if self._snippets_open and self._snippets_items:
                    self._snippet_scroll = max(0, self._snippet_scroll - 3)
                    return None
                self.scroll_y = max(0, self.scroll_y - 3)
            if event.button == 5:
                if self._snippets_open and self._snippets_items:
                    max_s = max(0, len(self._snippets_items) - 14)
                    self._snippet_scroll = min(max_s, self._snippet_scroll + 3)
                    return None
                max_s = max(0, len(self.lines) - 10)
                self.scroll_y = min(max_s, self.scroll_y + 3)
            return None

        if event.type == pygame.MOUSEMOTION:
            if self._selecting and getattr(self, "_code_rect_cache", None):
                self._click_to_cursor(event.pos, self._code_rect_cache)
                self._sel_end = (self.cursor_line, self.cursor_col)
            return None

        if event.type == pygame.MOUSEBUTTONUP:
            if event.button == 1 and self._selecting:
                self._selecting = False
                # A click with no actual drag leaves start==end — treat as "no selection"
                if self._sel_start == self._sel_end:
                    self._sel_start = None
                    self._sel_end   = None
            return None

        if event.type == pygame.KEYDOWN:
            mods = pygame.key.get_mods()
            ctrl = mods & pygame.KMOD_CTRL

            # Autocomplete popup intercepts navigation/accept/dismiss first
            if self._autocomplete_active and self._autocomplete_items and not ctrl:
                if event.key == pygame.K_UP:
                    self._autocomplete_index = max(0, self._autocomplete_index - 1)
                    return None
                if event.key == pygame.K_DOWN:
                    self._autocomplete_index = min(len(self._autocomplete_items) - 1,
                                                   self._autocomplete_index + 1)
                    return None
                if event.key in (pygame.K_TAB, pygame.K_RETURN):
                    self._accept_autocomplete()
                    return None
                if event.key == pygame.K_ESCAPE:
                    self._autocomplete_active = False
                    return None

            if event.key == pygame.K_ESCAPE:
                return "close"

            if event.key == pygame.K_F4:
                # Open the Asset Library over the editor so a saved script
                # snippet can be inserted without closing the script first.
                return "open_assets"

            if ctrl and event.key == pygame.K_s:
                self._apply()
                return "save"

            if ctrl and event.key == pygame.K_k:
                self._ai_prompt_open = not self._ai_prompt_open
                self._reset_ai_modal_state()
                return None

            if ctrl and event.key == pygame.K_z:
                self._undo()
                return None

            if ctrl and event.key == pygame.K_a:
                # Select all
                self._sel_start = (0, 0)
                last = len(self.lines) - 1
                self._sel_end = (last, len(self.lines[last]))
                self.cursor_line = last
                self.cursor_col  = len(self.lines[last])
                return None

            if ctrl and event.key == pygame.K_c:
                # Copy selected text
                text = self._get_selection_text()
                if text:
                    self._clipboard = text
                    # Also try OS clipboard
                    try: pygame.scrap.put(pygame.SCRAP_TEXT, text.encode())
                    except Exception: pass
                return None

            if ctrl and event.key == pygame.K_x:
                # Cut selected text
                text = self._get_selection_text()
                if text:
                    self._clipboard = text
                    try: pygame.scrap.put(pygame.SCRAP_TEXT, text.encode())
                    except Exception: pass
                    self._push_undo()
                    self._delete_selection()
                return None

            if ctrl and event.key == pygame.K_v:
                # Paste — try OS clipboard first, fall back to internal
                pasted = ""
                try:
                    raw = pygame.scrap.get(pygame.SCRAP_TEXT)
                    if raw:
                        pasted = raw.decode("utf-8", errors="ignore").replace("\r\n","\n").replace("\r","\n")
                        # Windows clipboard text (CF_TEXT/CF_UNICODETEXT) is
                        # null-terminated — that \x00 survives decode() and
                        # later crashes font.render() ("A null character was
                        # found in the text"). Strip it and any other
                        # embedded null bytes.
                        pasted = pasted.replace("\x00", "")
                except Exception:
                    pass
                if not pasted:
                    pasted = self._clipboard.replace("\x00", "")
                if pasted:
                    self._push_undo()
                    if self._sel_start and self._sel_end:
                        self._delete_selection()
                    self._insert_text(pasted)
                return None

            if event.key == pygame.K_RETURN:
                self._push_undo()
                # Auto-indent
                cur = self.lines[self.cursor_line]
                indent = len(cur) - len(cur.lstrip())
                if cur.rstrip().endswith(":"):
                    indent += 4
                indent_str = " " * indent
                rest = cur[self.cursor_col:]
                self.lines[self.cursor_line] = cur[:self.cursor_col]
                self.lines.insert(self.cursor_line + 1, indent_str + rest)
                self.cursor_line += 1
                self.cursor_col = indent
                self._ensure_visible()
                return None

            if event.key == pygame.K_BACKSPACE:
                self._push_undo()
                if self._sel_start and self._sel_end and self._sel_start != self._sel_end:
                    self._delete_selection()
                elif self.cursor_col > 0:
                    line = self.lines[self.cursor_line]
                    # Delete 4 spaces if preceded by indent block
                    if self.cursor_col >= 4 and line[self.cursor_col-4:self.cursor_col] == "    ":
                        self.lines[self.cursor_line] = line[:self.cursor_col-4] + line[self.cursor_col:]
                        self.cursor_col -= 4
                    else:
                        self.lines[self.cursor_line] = line[:self.cursor_col-1] + line[self.cursor_col:]
                        self.cursor_col -= 1
                elif self.cursor_line > 0:
                    prev = self.lines[self.cursor_line - 1]
                    self.lines[self.cursor_line - 1] = prev + self.lines[self.cursor_line]
                    self.lines.pop(self.cursor_line)
                    self.cursor_line -= 1
                    self.cursor_col = len(prev)
                self._ensure_visible()
                return None

            if event.key == pygame.K_DELETE:
                self._push_undo()
                line = self.lines[self.cursor_line]
                if self.cursor_col < len(line):
                    self.lines[self.cursor_line] = line[:self.cursor_col] + line[self.cursor_col+1:]
                elif self.cursor_line < len(self.lines) - 1:
                    self.lines[self.cursor_line] += self.lines[self.cursor_line + 1]
                    self.lines.pop(self.cursor_line + 1)
                return None

            if event.key == pygame.K_TAB:
                self._push_undo()
                line = self.lines[self.cursor_line]
                self.lines[self.cursor_line] = line[:self.cursor_col] + "    " + line[self.cursor_col:]
                self.cursor_col += 4
                return None

            if event.key == pygame.K_LEFT:
                shift = mods & pygame.KMOD_SHIFT
                if shift and self._sel_start is None:
                    self._sel_start = (self.cursor_line, self.cursor_col)
                if self.cursor_col > 0:
                    self.cursor_col -= 1
                elif self.cursor_line > 0:
                    self.cursor_line -= 1
                    self.cursor_col = len(self.lines[self.cursor_line])
                if shift:
                    self._sel_end = (self.cursor_line, self.cursor_col)
                else:
                    self._sel_start = None; self._sel_end = None
                self._ensure_visible()
                return None

            if event.key == pygame.K_RIGHT:
                shift = mods & pygame.KMOD_SHIFT
                if shift and self._sel_start is None:
                    self._sel_start = (self.cursor_line, self.cursor_col)
                line = self.lines[self.cursor_line]
                if self.cursor_col < len(line):
                    self.cursor_col += 1
                elif self.cursor_line < len(self.lines) - 1:
                    self.cursor_line += 1
                    self.cursor_col = 0
                if shift:
                    self._sel_end = (self.cursor_line, self.cursor_col)
                else:
                    self._sel_start = None; self._sel_end = None
                self._ensure_visible()
                return None

            if event.key == pygame.K_UP:
                shift = mods & pygame.KMOD_SHIFT
                if shift and self._sel_start is None:
                    self._sel_start = (self.cursor_line, self.cursor_col)
                if self.cursor_line > 0:
                    self.cursor_line -= 1
                    self.cursor_col = min(self.cursor_col, len(self.lines[self.cursor_line]))
                if shift:
                    self._sel_end = (self.cursor_line, self.cursor_col)
                else:
                    self._sel_start = None; self._sel_end = None
                self._ensure_visible()
                return None

            if event.key == pygame.K_DOWN:
                shift = mods & pygame.KMOD_SHIFT
                if shift and self._sel_start is None:
                    self._sel_start = (self.cursor_line, self.cursor_col)
                if self.cursor_line < len(self.lines) - 1:
                    self.cursor_line += 1
                    self.cursor_col = min(self.cursor_col, len(self.lines[self.cursor_line]))
                if shift:
                    self._sel_end = (self.cursor_line, self.cursor_col)
                else:
                    self._sel_start = None; self._sel_end = None
                self._ensure_visible()
                return None

            if event.key == pygame.K_HOME:
                line = self.lines[self.cursor_line]
                stripped_start = len(line) - len(line.lstrip())
                self.cursor_col = 0 if self.cursor_col != stripped_start else stripped_start
                return None

            if event.key == pygame.K_END:
                self.cursor_col = len(self.lines[self.cursor_line])
                return None

            if event.key == pygame.K_PAGEUP:
                self.cursor_line = max(0, self.cursor_line - 20)
                self.cursor_col = min(self.cursor_col, len(self.lines[self.cursor_line]))
                self._ensure_visible()
                return None

            if event.key == pygame.K_PAGEDOWN:
                self.cursor_line = min(len(self.lines) - 1, self.cursor_line + 20)
                self.cursor_col = min(self.cursor_col, len(self.lines[self.cursor_line]))
                self._ensure_visible()
                return None

            # Regular character input
            if event.unicode and event.unicode.isprintable() and not ctrl:
                self._push_undo()
                if self._sel_start and self._sel_end:
                    self._delete_selection()
                line = self.lines[self.cursor_line]
                self.lines[self.cursor_line] = line[:self.cursor_col] + event.unicode + line[self.cursor_col:]
                self.cursor_col += len(event.unicode)
                self._sel_start = None; self._sel_end = None
                return None

        return None

    # ── Selection helpers ──────────────────────────────────────────────────────

    def _norm_sel(self):
        """Return (start, end) in document order, or (None, None)."""
        if not self._sel_start or not self._sel_end:
            return None, None
        a, b = self._sel_start, self._sel_end
        if a > b:
            a, b = b, a
        return a, b

    def _get_selection_text(self):
        start, end = self._norm_sel()
        if start is None:
            return ""
        sl, sc = start
        el, ec = end
        if sl == el:
            return self.lines[sl][sc:ec]
        parts = [self.lines[sl][sc:]]
        for l in range(sl+1, el):
            parts.append(self.lines[l])
        parts.append(self.lines[el][:ec])
        return "\n".join(parts)

    def _delete_selection(self):
        start, end = self._norm_sel()
        if start is None:
            return
        sl, sc = start
        el, ec = end
        if sl == el:
            self.lines[sl] = self.lines[sl][:sc] + self.lines[sl][ec:]
        else:
            self.lines[sl] = self.lines[sl][:sc] + self.lines[el][ec:]
            del self.lines[sl+1:el+1]
        self.cursor_line = sl
        self.cursor_col  = sc
        self._sel_start  = None
        self._sel_end    = None

    def _insert_text(self, text):
        """Insert multi-line text at the current cursor position."""
        parts = text.split("\n")
        cur   = self.lines[self.cursor_line]
        before = cur[:self.cursor_col]
        after  = cur[self.cursor_col:]
        if len(parts) == 1:
            self.lines[self.cursor_line] = before + parts[0] + after
            self.cursor_col += len(parts[0])
        else:
            self.lines[self.cursor_line] = before + parts[0]
            for i, part in enumerate(parts[1:], 1):
                self.lines.insert(self.cursor_line + i,
                                  part if i < len(parts)-1 else part + after)
            self.cursor_line += len(parts) - 1
            self.cursor_col   = len(parts[-1])

    def _click_to_cursor(self, pos, code_rect):
        """Move cursor to the line/col closest to the mouse click."""
        if not self.font:
            return
        ry = pos[1] - code_rect.y - 2
        li = self.scroll_y + ry // self.LINE_H
        li = max(0, min(li, len(self.lines) - 1))
        self.cursor_line = li
        
        rx = pos[0] - code_rect.x - self.GUTTER_W - self.PADDING
        rx = max(0, rx)
        line = self.lines[li]
        # Find closest character position
        best_col = 0
        for col in range(len(line) + 1):
            w = self.font.size(line[:col])[0]
            if w > rx:
                break
            best_col = col
        self.cursor_col = best_col

    def _ensure_visible(self):
        """Scroll so cursor line is visible."""
        sw, sh = pygame.display.get_surface().get_size()
        rect = self._get_rect(sw, sh)
        code_h = rect.height - 32
        vis = code_h // self.LINE_H
        if self.cursor_line < self.scroll_y:
            self.scroll_y = self.cursor_line
        elif self.cursor_line >= self.scroll_y + vis:
            self.scroll_y = self.cursor_line - vis + 1

    def goto_line(self, line_no):
        """Move the cursor to (1-indexed) line_no and scroll it into
        view — used by jump-to-error (clicking an error in the Console)."""
        if not self.lines:
            return
        idx = max(0, min(len(self.lines) - 1, line_no - 1))
        self.cursor_line = idx
        self.cursor_col = 0
        self._sel_start = None
        self._sel_end = None
        self._autocomplete_active = False
        # Center it vertically rather than just barely scrolling it into
        # view, so the error line isn't hugging the very edge of the pane.
        sw, sh = pygame.display.get_surface().get_size()
        rect = self._get_rect(sw, sh)
        code_h = rect.height - 32
        vis = max(1, code_h // self.LINE_H)
        self.scroll_y = max(0, idx - vis // 2)

    def _push_undo(self):
        state = (list(self.lines), self.cursor_line, self.cursor_col)
        self._undo_stack.append(state)
        if len(self._undo_stack) > 100:
            self._undo_stack.pop(0)

    def _undo(self):
        if self._undo_stack:
            lines, cl, cc = self._undo_stack.pop()
            self.lines = lines
            self.cursor_line = cl
            self.cursor_col = cc

    # ── Autocomplete / parameter hints / hover docs / error underline ─────────

    def _word_context_at(self, line_idx=None, col=None):
        """(base, prefix, start_col) for the identifier chain ending at
        (line_idx, col) — defaults to the current cursor. base is the
        dotted prefix before the last '.' (e.g. "self" in "self.rot"),
        prefix is the partial word being typed ("rot"), start_col is
        where prefix begins (for replacement on autocomplete-accept)."""
        if line_idx is None:
            line_idx = self.cursor_line
        if col is None:
            col = self.cursor_col
        if line_idx < 0 or line_idx >= len(self.lines):
            return None, "", 0
        line = self.lines[line_idx]
        col = max(0, min(col, len(line)))
        i = col
        while i > 0 and (line[i - 1].isalnum() or line[i - 1] == "_"):
            i -= 1
        prefix = line[i:col]
        start_col = i
        base = None
        if i > 0 and line[i - 1] == ".":
            k = i - 1
            while k > 0 and (line[k - 1].isalnum() or line[k - 1] in "_."):
                k -= 1
            base = line[k:i - 1]
        return base, prefix, start_col

    def _update_autocomplete(self):
        base, prefix, start_col = self._word_context_at()
        self._autocomplete_base = base
        self._autocomplete_start_col = start_col
        candidates = []
        if base:
            members = API_MEMBERS.get(base, [])
            candidates = [m for m in members if m.lower().startswith(prefix.lower())]
        elif prefix and len(prefix) >= 1:
            pool = list(API_GLOBALS)
            for l in self.lines:
                ls = l.strip()
                if ls.startswith("def "):
                    fname = ls[4:].split("(")[0].strip()
                    if fname and fname not in pool:
                        pool.append(fname)
            candidates = sorted({m for m in pool
                                 if m.lower().startswith(prefix.lower()) and m.lower() != prefix.lower()})
        self._autocomplete_items = candidates[:8]
        self._autocomplete_active = bool(self._autocomplete_items)
        self._autocomplete_index = min(self._autocomplete_index, max(0, len(self._autocomplete_items) - 1))

    def _accept_autocomplete(self):
        if not self._autocomplete_items:
            return
        choice = self._autocomplete_items[self._autocomplete_index]
        self._push_undo()
        line = self.lines[self.cursor_line]
        start = self._autocomplete_start_col
        end = self.cursor_col
        self.lines[self.cursor_line] = line[:start] + choice + line[end:]
        self.cursor_col = start + len(choice)
        self._autocomplete_active = False
        self._autocomplete_items = []

    def _current_call_context(self):
        """(full_name, arg_index) for the function/method call the
        cursor is currently inside, or None — used for parameter hints.
        Only looks at the current line (a call spanning multiple lines
        won't show a hint; a reasonable, simple scope)."""
        line = self.lines[self.cursor_line][:self.cursor_col]
        depth = 0
        i = len(line) - 1
        arg_index = 0
        while i >= 0:
            ch = line[i]
            if ch == ")":
                depth += 1
            elif ch == "(":
                if depth == 0:
                    j = i - 1
                    while j >= 0 and (line[j].isalnum() or line[j] in "_."):
                        j -= 1
                    name = line[j + 1:i]
                    return (name, arg_index) if name else None
                depth -= 1
            elif ch == "," and depth == 0:
                arg_index += 1
            i -= 1
        return None

    def _check_syntax(self):
        """Recompile on every text change (throttled by comparing to the
        last-checked source, so pure cursor-movement events are free) to
        find and underline syntax errors live, without waiting for Play."""
        source = "\n".join(self.lines)
        if source == self._last_checked_source:
            return
        self._last_checked_source = source
        try:
            import ast
            tree = ast.parse(source)
            self._syntax_error = None
            
            obj_type = getattr(self.obj, "type", type(self.obj).__name__)
            expected_args = {
                "on_start": 0, "on_update": 1, "on_keydown": 1, "on_keyup": 1,
                "on_collision_enter": 2, "on_collision_exit": 2,
            }
            if obj_type in ("UIButton", "UIPanel", "UILabel", "UIBar"):
                expected_args.update({"on_click": 0, "on_hover_enter": 0, "on_hover_exit": 0})
                
            for node in ast.walk(tree):
                if isinstance(node, ast.FunctionDef) and node.name in expected_args:
                    num = len(node.args.args)
                    expected = expected_args[node.name]
                    if num != expected:
                        self._syntax_error = (node.lineno, f"{node.name}() takes {expected} argument(s), but you gave {num}.")
                        break
                elif isinstance(node, ast.Call):
                    fn_name = None
                    if isinstance(node.func, ast.Name):
                        fn_name = node.func.id
                    elif isinstance(node.func, ast.Attribute) and getattr(node.func, "attr", "") == "prop":
                        fn_name = "prop"
                        
                    if fn_name:
                        num_args = len(node.args)
                        total_args = num_args + len(node.keywords)
                        if fn_name == "prop" and (total_args < 1 or total_args > 4):
                            self._syntax_error = (node.lineno, f"prop() takes 1 to 4 arguments, you gave {total_args}.")
                            break
                        elif fn_name == "emit" and total_args < 1:
                            self._syntax_error = (node.lineno, f"emit() requires at least 1 argument (the event name).")
                            break
                        elif fn_name == "spawn" and (num_args < 1 or num_args > 3):
                            self._syntax_error = (node.lineno, f"spawn() takes 1 to 3 positional arguments (template, x, y).")
                            break
                        elif fn_name == "destroy" and total_args > 1:
                            self._syntax_error = (node.lineno, f"destroy() takes 0 or 1 arguments (the object to destroy).")
                            break
                        elif fn_name == "after" and num_args != 2:
                            self._syntax_error = (node.lineno, f"after() takes exactly 2 arguments (seconds, function).")
                            break
                        elif fn_name == "tween" and (num_args < 4 or num_args > 6):
                            self._syntax_error = (node.lineno, f"tween() takes 4 to 6 positional arguments.")
                            break
                        elif fn_name == "tween_cancel" and (num_args < 1 or num_args > 2):
                            self._syntax_error = (node.lineno, f"tween_cancel() takes 1 or 2 arguments.")
                            break
        except SyntaxError as e:
            self._syntax_error = (e.lineno or 1, e.msg or "Syntax error")
        except Exception:
            self._syntax_error = None   # only flag genuine syntax errors here

    def _pos_to_line_col(self, pos, code_rect):
        """Screen position -> (line_idx, col) in the document, or None if
        outside the text area. Read-only (doesn't move the real cursor) —
        used for hover documentation."""
        if not self.font:
            return None
        ry = pos[1] - code_rect.y - 2
        li = self.scroll_y + ry // self.LINE_H
        if li < 0 or li >= len(self.lines):
            return None
        line = self.lines[li]
        rx = pos[0] - code_rect.x - self.GUTTER_W - self.PADDING
        if rx < 0:
            return None
        best_col = 0
        for col in range(len(line) + 1):
            w = self.font.size(line[:col])[0]
            if w > rx:
                break
            best_col = col
        return li, best_col

    def _apply(self):
        """Write current editor content back to the object or component's script field."""
        text = "\n".join(self.lines)
        comp = getattr(self, "_comp", None)
        if comp is not None:
            comp.script = text
            if self._saved_callback:
                self._saved_callback(self.obj, comp)
        elif self.obj:
            self.obj.script = text
            if self._saved_callback:
                self._saved_callback(self.obj)

    def get_script_text(self):
        return "\n".join(self.lines)


# ─── Asset Browser Panel ──────────────────────────────────────────────────────

try:
    import tkinter as tk
    from tkinter import filedialog as _filedialog
    _TK_AVAILABLE = True
except ImportError:
    tk = None  # type: ignore[assignment]
    _filedialog = None  # type: ignore[assignment]
    _TK_AVAILABLE = False

_TK_ROOT = None

def _open_file_dialog(title="Open Image", filetypes=None):
    """Open a native OS file picker and return the selected path or ''."""
    global _TK_ROOT
    if not _TK_AVAILABLE:
        return ""
    try:
        if _TK_ROOT is None:
            _TK_ROOT = tk.Tk()
            _TK_ROOT.withdraw()
        if filetypes is None:
            filetypes = [("Image files", "*.png *.jpg *.jpeg *.bmp *.gif *.webp"),
                         ("All files", "*.*")]
        path = _filedialog.askopenfilename(title=title, filetypes=filetypes)
        return path or ""
    except Exception:
        return ""


def _open_folder_dialog(title="Select Folder"):
    """Open a native OS folder picker and return the selected path or ''. """
    global _TK_ROOT
    if not _TK_AVAILABLE:
        return ""
    try:
        if _TK_ROOT is None:
            _TK_ROOT = tk.Tk()
            _TK_ROOT.withdraw()
        return _filedialog.askdirectory(title=title) or ""
    except Exception:
        return ""


ASSETS_DIR = "assets"


def import_asset(path, subdir=None):
    """Copy an externally-picked file (an absolute path from the native
    OS file dialog) into the project-local assets/ folder, and return a
    PROJECT-RELATIVE path like 'assets/bg.png' for everything else in
    the engine to store and reference instead — same idea as projects/
    and saves/, which are always relative to wherever the project runs
    from, never tied to one person's machine. This is what makes a
    saved project (and its Play build) portable to another computer.

    subdir lets a caller group imports (e.g. import_asset(p, "tilesets"))
    — the result would be 'assets/tilesets/name.png'. If the source file
    is already inside assets/ (re-importing something already local),
    it's returned unchanged rather than copied again.

    On any failure (e.g. no write permission), falls back to returning
    the original path unchanged rather than raising — a project that
    can't be made portable is still better than one that crashes.
    """
    if not path:
        return path
    try:
        dest_dir = os.path.join(ASSETS_DIR, subdir) if subdir else ASSETS_DIR
        os.makedirs(dest_dir, exist_ok=True)

        abs_path = os.path.abspath(path)
        abs_assets = os.path.abspath(ASSETS_DIR)
        if abs_path.startswith(abs_assets + os.sep) or abs_path == abs_assets:
            # Already inside the project's assets/ folder — just
            # normalize to a relative, forward-slash path.
            rel = os.path.relpath(abs_path, os.getcwd())
            return rel.replace("\\", "/")

        filename = os.path.basename(path)
        dest = os.path.join(dest_dir, filename)

        if os.path.exists(dest):
            try:
                same_file = filecmp.cmp(path, dest, shallow=False)
            except Exception:
                same_file = False
            if not same_file:
                base, ext = os.path.splitext(filename)
                n = 1
                while os.path.exists(dest):
                    dest = os.path.join(dest_dir, f"{base}_{n}{ext}")
                    n += 1

        if not os.path.exists(dest):
            shutil.copy2(path, dest)

        return dest.replace("\\", "/")
    except Exception as e:
        print(f"[import_asset] Couldn't copy '{path}' into assets/: {e}")
        return path


THUMB_SIZE = 56
THUMB_PAD  = 6

class AssetBrowserPanel:
    """
    Full-screen overlay asset browser.
    Lets the user import images and assign them to a Sprite (image_path,
    via load_image()) OR to any other object's attribute — e.g. a
    UIButton/UIPanel's bg_image_path (a custom texture/skin) or a
    UIImage's image_path. Shows thumbnails of all loaded assets.
    Clicking an asset assigns it to whichever target is currently set.
    """

    def __init__(self):
        self.visible = False
        self.assets = []          # list of {"path": str, "thumb": Surface|None}
        self._selected_asset = None
        self._target_sprite = None
        self._target_obj = None       # generic target (non-Sprite)
        self._target_attr = "image_path"
        self._on_assign = None    # callback(target, path)
        self.scroll_y = 0
        self.font = None
        self.small_font = None
        self._rect = None

    def open(self, sprite=None, target=None, target_attr="image_path", on_assign=None):
        """sprite=... assigns via Sprite.load_image() (existing behavior).
        target=..., target_attr=... assigns via setattr(target, attr, path)
        instead — use this for UIButton/UIPanel.bg_image_path, a UIImage's
        image_path, or anything else with a plain path attribute."""
        self.visible = True
        self._target_sprite = sprite
        self._target_obj = target
        self._target_attr = target_attr
        self._on_assign = on_assign
        self._reload_thumbs()

    def close(self):
        self.visible = False

    def _reload_thumbs(self):
        """Refresh thumbnails from the asset registry."""
        from animation import ASSETS
        known = set(a["path"] for a in self.assets)
        for path in ASSETS.all_paths():
            if path not in known:
                surf = ASSETS.load(path)
                thumb = None
                if surf:
                    try:
                        thumb = pygame.transform.smoothscale(surf, (THUMB_SIZE, THUMB_SIZE))
                    except Exception:
                        thumb = None
                self.assets.append({"path": path, "thumb": thumb})

    def import_image(self):
        """Open file dialog, copy the picked file into the project's
        assets/ folder, and load it from THAT path — so everything
        downstream (Sprite.image_path, tileset_path, bg_image_path, ...)
        stores a portable 'assets/name.png' path instead of the raw
        location on this specific computer."""
        path = _open_file_dialog("Import Image")
        if not path:
            return None
        local_path = import_asset(path)
        from animation import ASSETS
        surf = ASSETS.load(local_path)
        if surf:
            # Add to local list
            known = set(a["path"] for a in self.assets)
            if local_path not in known:
                try:
                    thumb = pygame.transform.smoothscale(surf, (THUMB_SIZE, THUMB_SIZE))
                except Exception:
                    thumb = None
                self.assets.append({"path": local_path, "thumb": thumb})
            return local_path
        return None

    def draw(self, surface):
        if not self.visible:
            return
        if not self.font:
            self.font = pygame.font.SysFont("Segoe UI", 12)
            self.small_font = pygame.font.SysFont("Segoe UI", 10)

        sw, sh = surface.get_size()
        pad = 50
        rect = pygame.Rect(pad, pad, sw - pad * 2, sh - pad * 2)
        self._rect = rect

        # Dim overlay
        overlay = pygame.Surface((sw, sh), pygame.SRCALPHA)
        overlay.fill((0, 0, 0, 190))
        surface.blit(overlay, (0, 0))

        # Panel bg
        pygame.draw.rect(surface, (28, 28, 32), rect, border_radius=6)
        pygame.draw.rect(surface, ACCENT, rect, 2, border_radius=6)

        # Title bar
        title_rect = pygame.Rect(rect.x, rect.y, rect.width, 34)
        pygame.draw.rect(surface, (35, 35, 50), title_rect,
                         border_top_left_radius=6, border_top_right_radius=6)
        tf = self.font.render("  Asset Browser  |  Click an image to assign it",
                              True, TEXT_DIM)
        surface.blit(tf, (rect.x + 8, title_rect.centery - tf.get_height() // 2))

        # Buttons in title bar
        mx, my = pygame.mouse.get_pos()

        # Close
        close_r = pygame.Rect(rect.right - 30, rect.y + 7, 20, 20)
        pygame.draw.rect(surface, (180, 60, 60) if close_r.collidepoint(mx, my) else (80,40,40),
                         close_r, border_radius=3)
        xl = self.font.render("✕", True, TEXT_WHITE)
        surface.blit(xl, (close_r.centerx - xl.get_width()//2, close_r.centery - xl.get_height()//2))

        # Import button
        import_r = pygame.Rect(rect.right - 140, rect.y + 7, 100, 20)
        pygame.draw.rect(surface, (30,90,30) if import_r.collidepoint(mx,my) else (20,65,20),
                         import_r, border_radius=3)
        il = self.font.render("+ Import Image", True, (100,255,100))
        surface.blit(il, (import_r.centerx - il.get_width()//2, import_r.centery - il.get_height()//2))

        # Grid of thumbnails
        grid_rect = pygame.Rect(rect.x + 8, rect.y + 42, rect.width - 16, rect.height - 50)
        surface.set_clip(grid_rect)

        cell_w = THUMB_SIZE + THUMB_PAD * 2 + 4
        cell_h = THUMB_SIZE + THUMB_PAD * 2 + 18
        cols = max(1, grid_rect.width // cell_w)

        for i, asset in enumerate(self.assets):
            col = i % cols
            row = i // cols
            cx = grid_rect.x + col * cell_w
            cy = grid_rect.y + row * cell_h - self.scroll_y

            if cy + cell_h < grid_rect.y or cy > grid_rect.bottom:
                continue

            cell_r = pygame.Rect(cx, cy, cell_w - 4, cell_h - 2)
            selected = (asset["path"] == self._selected_asset)
            hover = cell_r.collidepoint(mx, my)

            bg = ACCENT_DARK if selected else (BTN_HOVER if hover else (40, 40, 44))
            pygame.draw.rect(surface, bg, cell_r, border_radius=4)
            if selected:
                pygame.draw.rect(surface, ACCENT, cell_r, 2, border_radius=4)

            # Thumbnail
            if asset["thumb"]:
                th_x = cx + THUMB_PAD
                th_y = cy + THUMB_PAD
                # Checkerboard background for transparency
                chk = pygame.Surface((THUMB_SIZE, THUMB_SIZE))
                for r2 in range(0, THUMB_SIZE, 8):
                    for c2 in range(0, THUMB_SIZE, 8):
                        col2 = (80,80,80) if (r2+c2)//8 % 2 == 0 else (50,50,50)
                        pygame.draw.rect(chk, col2, (c2, r2, 8, 8))
                surface.blit(chk, (th_x, th_y))
                surface.blit(asset["thumb"], (th_x, th_y))
            else:
                # No thumb placeholder
                ph = pygame.Rect(cx + THUMB_PAD, cy + THUMB_PAD, THUMB_SIZE, THUMB_SIZE)
                pygame.draw.rect(surface, (60,60,60), ph)
                ql = self.font.render("?", True, TEXT_DIM)
                surface.blit(ql, (ph.centerx - ql.get_width()//2, ph.centery - ql.get_height()//2))

            # Filename label
            fname = os.path.basename(asset["path"])
            if len(fname) > 12:
                fname = fname[:10] + "…"
            nl = self.small_font.render(fname, True, TEXT if selected else TEXT_DIM)
            surface.blit(nl, (cx + THUMB_PAD, cy + THUMB_PAD + THUMB_SIZE + 2))

        surface.set_clip(None)

        # Scrollbar
        total_rows = max(1, (len(self.assets) + cols - 1) // cols) if self.assets else 1
        total_h = total_rows * cell_h
        if total_h > grid_rect.height:
            bar_h = max(20, int(grid_rect.height * grid_rect.height / total_h))
            max_s = total_h - grid_rect.height
            bar_y = grid_rect.y + int(self.scroll_y / max_s * (grid_rect.height - bar_h))
            pygame.draw.rect(surface, SCROLLBAR, (rect.right - 10, bar_y, 6, bar_h), border_radius=3)

        # Store button rects for handle_event
        self._close_r = close_r
        self._import_r = import_r
        self._grid_rect = grid_rect
        self._cols = cols
        self._cell_w = cell_w
        self._cell_h = cell_h

    def handle_event(self, event):
        """Returns 'close', 'imported:<path>', 'assigned:<path>', or None."""
        if not self.visible:
            return None

        if event.type == pygame.MOUSEBUTTONDOWN:
            mx, my = event.pos
            if event.button == 4:
                self.scroll_y = max(0, self.scroll_y - self._cell_h if hasattr(self, "_cell_h") else 0)
                return None
            if event.button == 5:
                if hasattr(self, "_cell_h") and self.assets:
                    cols = max(1, self._cols)
                    rows = (len(self.assets) + cols - 1) // cols
                    total_h = rows * self._cell_h
                    grid_h = self._grid_rect.height if hasattr(self, "_grid_rect") else 400
                    max_s = max(0, total_h - grid_h)
                    self.scroll_y = min(max_s, self.scroll_y + self._cell_h)
                return None
            if event.button == 1:
                if hasattr(self, "_close_r") and self._close_r.collidepoint(mx, my):
                    self.close()
                    return "close"
                if hasattr(self, "_import_r") and self._import_r.collidepoint(mx, my):
                    path = self.import_image()
                    if path:
                        return f"imported:{path}"
                    return None
                # Click on thumbnail
                if hasattr(self, "_grid_rect") and self._grid_rect.collidepoint(mx, my):
                    cols = max(1, self._cols)
                    for i, asset in enumerate(self.assets):
                        col = i % cols
                        row = i // cols
                        cx = self._grid_rect.x + col * self._cell_w
                        cy = self._grid_rect.y + row * self._cell_h - self.scroll_y
                        cell_r = pygame.Rect(cx, cy, self._cell_w - 4, self._cell_h - 2)
                        if cell_r.collidepoint(mx, my):
                            self._selected_asset = asset["path"]
                            # Assign to sprite
                            if self._target_sprite:
                                self._target_sprite.load_image(asset["path"])
                                if self._on_assign:
                                    self._on_assign(self._target_sprite, asset["path"])
                                return f"assigned:{asset['path']}"
                            if self._target_obj is not None:
                                setattr(self._target_obj, self._target_attr, asset["path"])
                                if self._on_assign:
                                    self._on_assign(self._target_obj, asset["path"])
                                return f"assigned:{asset['path']}"
                            return f"selected:{asset['path']}"

        if event.type == pygame.KEYDOWN and event.key == pygame.K_ESCAPE:
            self.close()
            return "close"
        return None


# ─── Animation Editor Panel ───────────────────────────────────────────────────

class AnimationEditorPanel:
    """
    Animation editor with two tabs:
      Tab 1 — Sprite Sheet (one image sliced into a grid)
      Tab 2 — Image Sequence (multiple individual images)

    Both produce AnimationClip objects attached to the selected Sprite.
    """

    PREVIEW_SIZE = 128

    def __init__(self):
        self.visible = False
        self.sprite   = None
        self._on_save = None
        self.font      = None
        self.small_font = None
        self._rect     = None

        # Tab: "sheet" or "sequence"
        self._tab = "sheet"

        # ── Sheet tab state ───────────────────────────────────────────────────
        self._sheet_path = ""
        self._sheet_surf = None
        self._cols = 0
        self._rows = 0
        self._inputs = {
            "clip_name":   "idle",
            "frame_w":     "32",
            "frame_h":     "32",
            "fps":         "12",
            "frame_start": "0",
            "frame_end":   "0",
        }

        # ── Sequence tab state ────────────────────────────────────────────────
        self._seq_clip_name = "idle"
        self._seq_fps       = "12"
        self._seq_loop      = True
        self._seq_frames    = []   # list of {"path":str, "surf":Surface|None}
        self._seq_focused   = None   # "clip_name" | "fps" | None
        self._seq_inputs    = {"clip_name": "idle", "fps": "12"}
        self._seq_scroll    = 0

        # ── Shared ───────────────────────────────────────────────────────────
        self._clip_loop     = True
        self._clip_scroll   = 0
        self._preview_clip  = None
        self._preview_time  = 0.0
        self._preview_frame = 0
        self._last_tick     = 0
        self._focused       = None
        self._input_rects   = {}

    # ── Open / Close ─────────────────────────────────────────────────────────

    def open(self, sprite, on_save=None):
        self.sprite   = sprite
        self._on_save = on_save
        self.visible  = True
        self._preview_clip = None
        self._preview_frame = 0
        self._last_tick = pygame.time.get_ticks()
        self._focused  = None
        self._seq_focused = None
        # If sprite already has clips, try to restore sheet path
        if sprite.animator.clips:
            first = next(iter(sprite.animator.clips.values()))
            src = first.source
            from animation import SpriteSheet, ImageSequence
            if isinstance(src, SpriteSheet):
                self._sheet_path = src.path
                self._load_sheet(self._sheet_path)
                self._tab = "sheet"
            elif isinstance(src, ImageSequence):
                self._seq_frames = [
                    {"path": p, "surf": self._load_thumb(p)}
                    for p in src._paths
                ]
                self._tab = "sequence"

    def close(self):
        self.visible = False

    def _load_sheet(self, path):
        from animation import ASSETS
        surf = ASSETS.load(path)
        if surf:
            self._sheet_surf = surf
            self._sheet_path = path
            self._recalc_grid()

    def _recalc_grid(self):
        if self._sheet_surf:
            try:
                fw = max(1, int(self._inputs.get("frame_w","32") or 32))
                fh = max(1, int(self._inputs.get("frame_h","32") or 32))
            except ValueError:
                fw, fh = 32, 32
            self._cols = self._sheet_surf.get_width()  // fw
            self._rows = self._sheet_surf.get_height() // fh
            total = self._cols * self._rows
            try:
                if not self._inputs["frame_end"] or int(self._inputs["frame_end"]) >= total:
                    self._inputs["frame_end"] = str(max(0, total - 1))
            except ValueError:
                self._inputs["frame_end"] = str(max(0, total - 1))

    def _load_thumb(self, path, size=48):
        from animation import ASSETS
        surf = ASSETS.load(path)
        if surf:
            try:
                return pygame.transform.smoothscale(surf, (size, size))
            except Exception:
                pass
        return None

    # ── Commit clips ─────────────────────────────────────────────────────────

    def _commit_sheet_clip(self):
        if not self._sheet_path or not self.sprite:
            return False
        name = self._inputs["clip_name"].strip()
        if not name:
            return False
        try:
            fw  = int(self._inputs["frame_w"])
            fh  = int(self._inputs["frame_h"])
            fps = float(self._inputs["fps"])
            fs  = int(self._inputs["frame_start"])
            fe  = int(self._inputs["frame_end"])
        except ValueError:
            return False
        from animation import SpriteSheet, AnimationClip, ASSETS
        ASSETS.load(self._sheet_path)
        sheet = SpriteSheet(self._sheet_path, frame_w=fw, frame_h=fh)
        sheet.load()
        clip = AnimationClip(name, sheet, list(range(fs, fe + 1)),
                             fps=fps, loop=self._clip_loop)
        self.sprite.animator.add_clip(clip)
        if self._on_save:
            self._on_save(self.sprite)
        return True

    def _commit_sequence_clip(self):
        if not self._seq_frames or not self.sprite:
            return False
        name = self._seq_inputs["clip_name"].strip()
        if not name:
            return False
        try:
            fps = float(self._seq_inputs["fps"])
        except ValueError:
            return False
        from animation import ImageSequence, AnimationClip
        paths = [f["path"] for f in self._seq_frames]
        seq = ImageSequence(paths=paths)
        seq.load()
        if seq.frame_count == 0:
            return False
        clip = AnimationClip(name, seq, list(range(seq.frame_count)),
                             fps=fps, loop=self._seq_loop)
        self.sprite.animator.add_clip(clip)
        if self._on_save:
            self._on_save(self.sprite)
        return True

    def _remove_clip(self, name):
        if self.sprite:
            self.sprite.animator.remove_clip(name)
            if self._preview_clip == name:
                self._preview_clip = None

    # ── Draw ─────────────────────────────────────────────────────────────────

    def draw(self, surface):
        if not self.visible:
            return
        if not self.font:
            self.font       = pygame.font.SysFont("Segoe UI", 12)
            self.small_font = pygame.font.SysFont("Segoe UI", 11)

        sw, sh = surface.get_size()
        pad  = 38
        rect = pygame.Rect(pad, pad, sw - pad*2, sh - pad*2)
        self._rect = rect
        mx, my = pygame.mouse.get_pos()

        # Backdrop
        ov = pygame.Surface((sw, sh), pygame.SRCALPHA)
        ov.fill((0,0,0,180))
        surface.blit(ov, (0,0))

        pygame.draw.rect(surface, (26,26,30), rect, border_radius=6)
        pygame.draw.rect(surface, ACCENT,     rect, 2, border_radius=6)

        # ── Title bar ─────────────────────────────────────────────────────────
        tb = pygame.Rect(rect.x, rect.y, rect.width, 32)
        pygame.draw.rect(surface, (35,35,50), tb,
                         border_top_left_radius=6, border_top_right_radius=6)
        sname = self.sprite.name if self.sprite else "?"
        tl = self.font.render(f"  Animation Editor — {sname}  |  Esc to close", True, TEXT_DIM)
        surface.blit(tl, (rect.x+8, tb.centery - tl.get_height()//2))

        self._close_r = pygame.Rect(rect.right-28, rect.y+6, 20, 20)
        pygame.draw.rect(surface,
                         (180,60,60) if self._close_r.collidepoint(mx,my) else (80,40,40),
                         self._close_r, border_radius=3)
        xl = self.font.render("✕", True, TEXT_WHITE)
        surface.blit(xl, (self._close_r.centerx - xl.get_width()//2,
                          self._close_r.centery - xl.get_height()//2))

        # ── Tabs ──────────────────────────────────────────────────────────────
        tab_y = rect.y + 36
        tab_h = 26
        tabs = [("sheet", "🗋  Sprite Sheet"), ("sequence", "🖼  Image Sequence")]
        self._tab_rects = {}
        tx = rect.x + 8
        for tid, tlabel in tabs:
            tw = self.font.size(tlabel)[0] + 20
            tr = pygame.Rect(tx, tab_y, tw, tab_h)
            active = (self._tab == tid)
            pygame.draw.rect(surface, ACCENT if active else BTN, tr, border_radius=4)
            if active:
                pygame.draw.rect(surface, ACCENT, tr, 2, border_radius=4)
            tls = self.font.render(tlabel, True, TEXT_WHITE if active else TEXT_DIM)
            surface.blit(tls, (tr.centerx - tls.get_width()//2,
                               tr.centery - tls.get_height()//2))
            self._tab_rects[tid] = tr
            tx += tw + 6

        body_y = tab_y + tab_h + 6
        body = pygame.Rect(rect.x+6, body_y, rect.width-12, rect.bottom - body_y - 6)

        # ── Draw active tab ───────────────────────────────────────────────────
        if self._tab == "sheet":
            self._draw_sheet_tab(surface, body, mx, my)
        else:
            self._draw_sequence_tab(surface, body, mx, my)

    # ── Sheet tab ─────────────────────────────────────────────────────────────

    def _draw_sheet_tab(self, surface, body, mx, my):
        left_w  = 230
        right_x = body.x + left_w + 10
        right_w = body.right - right_x
        y = body.y

        # Sheet row
        self._draw_label(surface, "Sheet:", body.x, y)
        sheet_r = pygame.Rect(body.x+50, y, left_w-108, 20)
        pygame.draw.rect(surface, INPUT_BG,  sheet_r, border_radius=3)
        pygame.draw.rect(surface, BORDER,    sheet_r, 1,  border_radius=3)
        short = os.path.basename(self._sheet_path) if self._sheet_path else "None"
        sl = self.small_font.render(short, True, TEXT)
        surface.blit(sl, (sheet_r.x+4, sheet_r.centery - sl.get_height()//2))
        self._browse_r = pygame.Rect(sheet_r.right+4, y, 55, 20)
        pygame.draw.rect(surface,
                         BTN_HOVER if self._browse_r.collidepoint(mx,my) else BTN,
                         self._browse_r, border_radius=3)
        bl = self.small_font.render("Browse…", True, TEXT)
        surface.blit(bl, (self._browse_r.centerx - bl.get_width()//2,
                          self._browse_r.centery - bl.get_height()//2))
        y += 28

        # Frame size
        self._draw_label(surface, "Frame W:", body.x, y)
        self._draw_input(surface, "frame_w", body.x+64, y, 45)
        self._draw_label(surface, "H:", body.x+115, y)
        self._draw_input(surface, "frame_h", body.x+128, y, 45)
        if self._sheet_surf:
            gi = self.small_font.render(
                f"→ {self._cols}×{self._rows} = {self._cols*self._rows} frames",
                True, TEXT_DIM)
            surface.blit(gi, (body.x+180, y+4))
        y += 28

        # Clip name + FPS
        self._draw_label(surface, "Clip:", body.x, y)
        self._draw_input(surface, "clip_name", body.x+40, y, 110)
        self._draw_label(surface, "FPS:", body.x+158, y)
        self._draw_input(surface, "fps", body.x+185, y, 40)
        y += 28

        # Frame range
        self._draw_label(surface, "Frames:", body.x, y)
        self._draw_input(surface, "frame_start", body.x+52, y, 40)
        self._draw_label(surface, "→", body.x+97, y)
        self._draw_input(surface, "frame_end", body.x+108, y, 40)
        self._loop_r = pygame.Rect(body.x+155, y, 68, 20)
        lc = (30,90,30) if self._clip_loop else BTN
        if self._loop_r.collidepoint(mx,my): lc = (50,130,50) if self._clip_loop else BTN_HOVER
        pygame.draw.rect(surface, lc, self._loop_r, border_radius=3)
        ll = self.small_font.render("⟳ Loop" if self._clip_loop else "→ Once", True, TEXT)
        surface.blit(ll, (self._loop_r.centerx-ll.get_width()//2,
                          self._loop_r.centery-ll.get_height()//2))
        y += 28

        # Add clip button
        self._add_sheet_r = pygame.Rect(body.x, y, left_w, 26)
        ac = (30,100,30) if self._add_sheet_r.collidepoint(mx,my) else (20,70,20)
        pygame.draw.rect(surface, ac, self._add_sheet_r, border_radius=4)
        al = self.font.render("+ Add / Update Clip", True, (100,255,100))
        surface.blit(al, (self._add_sheet_r.centerx-al.get_width()//2,
                          self._add_sheet_r.centery-al.get_height()//2))
        y += 34

        # Clip list (shared)
        clip_list_r = pygame.Rect(body.x, y, left_w, body.bottom-y-2)
        self._draw_clip_list(surface, clip_list_r, mx, my)

        # Right side: sheet preview + anim preview
        self._draw_sheet_preview(surface, pygame.Rect(right_x, body.y, right_w, 160), mx, my)
        self._draw_anim_preview(surface, right_x, body.y+168)

    # ── Sequence tab ──────────────────────────────────────────────────────────

    def _draw_sequence_tab(self, surface, body, mx, my):
        left_w  = 240
        right_x = body.x + left_w + 10
        right_w = body.right - right_x
        y = body.y

        # Clip name + FPS row
        self._draw_label(surface, "Clip:", body.x, y)
        self._draw_seq_input(surface, "clip_name", body.x+40, y, 110)
        self._draw_label(surface, "FPS:", body.x+158, y)
        self._draw_seq_input(surface, "fps", body.x+185, y, 40)
        y += 28

        # Loop toggle
        self._seq_loop_r = pygame.Rect(body.x, y, left_w, 22)
        lc = (30,90,30) if self._seq_loop else BTN
        if self._seq_loop_r.collidepoint(mx,my): lc = (50,130,50) if self._seq_loop else BTN_HOVER
        pygame.draw.rect(surface, lc, self._seq_loop_r, border_radius=3)
        ll = self.small_font.render("⟳ Loop  (click to toggle)" if self._seq_loop else "→ Play Once  (click to toggle)", True, TEXT)
        surface.blit(ll, (self._seq_loop_r.centerx-ll.get_width()//2,
                          self._seq_loop_r.centery-ll.get_height()//2))
        y += 26

        # Add images button (full width)
        self._seq_add_img_r = pygame.Rect(body.x, y, left_w, 22)
        ac2 = (BTN_HOVER if self._seq_add_img_r.collidepoint(mx,my) else BTN)
        pygame.draw.rect(surface, ac2, self._seq_add_img_r, border_radius=3)
        a2l = self.small_font.render("+ Add Images…  (select multiple files)", True, TEXT)
        surface.blit(a2l, (self._seq_add_img_r.centerx-a2l.get_width()//2,
                           self._seq_add_img_r.centery-a2l.get_height()//2))
        y += 26

        # Add folder button (full width, different color so it's obvious)
        self._seq_add_folder_r = pygame.Rect(body.x, y, left_w, 22)
        ac3 = (40,70,40) if not self._seq_add_folder_r.collidepoint(mx,my) else (60,110,60)
        pygame.draw.rect(surface, ac3, self._seq_add_folder_r, border_radius=3)
        pygame.draw.rect(surface, (80,150,80), self._seq_add_folder_r, 1, border_radius=3)
        a3l = self.small_font.render("📁  Add Entire Folder…  (auto-loads all images)", True, (140,220,140))
        surface.blit(a3l, (self._seq_add_folder_r.centerx-a3l.get_width()//2,
                           self._seq_add_folder_r.centery-a3l.get_height()//2))
        y += 30

        # Frame list
        fl_label = self.font.render(f"Frames ({len(self._seq_frames)}):", True, TEXT_DIM)
        surface.blit(fl_label, (body.x, y))
        y += 18
        frame_list_r = pygame.Rect(body.x, y, left_w, body.bottom-y-36)
        self._draw_seq_frame_list(surface, frame_list_r, mx, my)

        # Commit button
        commit_r = pygame.Rect(body.x, body.bottom-30, left_w, 26)
        cc = (30,100,30) if commit_r.collidepoint(mx,my) else (20,70,20)
        pygame.draw.rect(surface, cc, commit_r, border_radius=4)
        cl2 = self.font.render("+ Add / Update Clip from Sequence", True, (100,255,100))
        surface.blit(cl2, (commit_r.centerx-cl2.get_width()//2,
                           commit_r.centery-cl2.get_height()//2))
        self._seq_commit_r = commit_r

        # Right side: clip list + preview
        clips_r = pygame.Rect(right_x, body.y, right_w, 160)
        self._draw_clip_list(surface, clips_r, mx, my)
        self._draw_anim_preview(surface, right_x, body.y+168)

    def _draw_seq_frame_list(self, surface, rect, mx, my):
        """Draw the scrollable list of individual frames in sequence tab."""
        pygame.draw.rect(surface, PANEL_DARK, rect)
        pygame.draw.rect(surface, BORDER, rect, 1)
        surface.set_clip(rect)
        row_h = 52
        self._seq_frame_rects    = {}
        self._seq_frame_del_rects = {}
        self._seq_frame_up_rects  = {}
        self._seq_frame_dn_rects  = {}

        for i, frame in enumerate(self._seq_frames):
            ry = rect.y + i*row_h - self._seq_scroll
            if ry + row_h < rect.y or ry > rect.bottom:
                continue
            row_r = pygame.Rect(rect.x+2, ry+2, rect.width-4, row_h-4)
            hover = row_r.collidepoint(mx,my)
            pygame.draw.rect(surface, BTN_HOVER if hover else (38,38,42), row_r, border_radius=3)

            # Thumbnail
            thumb = frame.get("surf") or frame.get("_thumb")
            if not thumb:
                frame["surf"] = self._load_thumb(frame["path"])
                thumb = frame["surf"]
            if thumb:
                surface.blit(thumb, (row_r.x+4, row_r.y+2))
            else:
                ph = pygame.Rect(row_r.x+4, row_r.y+2, 48, 48)
                pygame.draw.rect(surface, (60,60,60), ph)

            # Filename
            fname = os.path.basename(frame["path"])
            if len(fname) > 28: fname = fname[:26]+"…"
            nl = self.small_font.render(fname, True, TEXT)
            surface.blit(nl, (row_r.x+58, row_r.y+4))
            idx_l = self.small_font.render(f"#{i+1}", True, TEXT_DIM)
            surface.blit(idx_l, (row_r.x+58, row_r.y+18))

            # Up / Down / Delete buttons
            btn_x = row_r.right - 26
            up_r = pygame.Rect(btn_x, row_r.y+2,  22, 20)
            dn_r = pygame.Rect(btn_x, row_r.y+24, 22, 20)
            dl_r = pygame.Rect(btn_x-28, row_r.y+12, 22, 22)

            pygame.draw.rect(surface, (50,50,80), up_r, border_radius=2)
            pygame.draw.rect(surface, (50,50,80), dn_r, border_radius=2)
            pygame.draw.rect(surface, (70,30,30), dl_r, border_radius=2)
            surface.blit(self.small_font.render("▲", True, TEXT), (up_r.x+3, up_r.y+2))
            surface.blit(self.small_font.render("▼", True, TEXT), (dn_r.x+3, dn_r.y+2))
            surface.blit(self.small_font.render("✕", True, (255,100,100)), (dl_r.x+4, dl_r.y+3))

            self._seq_frame_rects[i]    = row_r
            self._seq_frame_del_rects[i] = dl_r
            self._seq_frame_up_rects[i]  = up_r
            self._seq_frame_dn_rects[i]  = dn_r

        surface.set_clip(None)
        # Scroll indicator
        total_h = len(self._seq_frames) * row_h
        if total_h > rect.height:
            bar_h = max(16, int(rect.height * rect.height / total_h))
            max_s = total_h - rect.height
            bar_y = rect.y + int(self._seq_scroll / max(1,max_s) * (rect.height-bar_h))
            pygame.draw.rect(surface, SCROLLBAR, (rect.right-6, bar_y, 4, bar_h), border_radius=2)
        self._seq_frame_list_r = rect

    # ── Shared drawing helpers ────────────────────────────────────────────────

    def _draw_clip_list(self, surface, rect, mx, my):
        """Shared clip list (right column or bottom-left)."""
        lbl = self.font.render("Clips:", True, TEXT_DIM)
        surface.blit(lbl, (rect.x, rect.y - 16))
        pygame.draw.rect(surface, PANEL_DARK, rect)
        pygame.draw.rect(surface, BORDER,     rect, 1)
        surface.set_clip(rect)
        clips = list(self.sprite.animator.clips.keys()) if self.sprite else []
        row_h = 24
        self._clip_rects     = {}
        self._clip_del_rects = {}

        for i, cname in enumerate(clips):
            ry  = rect.y + i*row_h - self._clip_scroll
            row = pygame.Rect(rect.x, ry, rect.width-2, row_h)
            is_prev = (cname == self._preview_clip)
            bg = ACCENT_DARK if is_prev else (BTN_HOVER if row.collidepoint(mx,my) else PANEL_DARK)
            pygame.draw.rect(surface, bg, row)
            cl = self.font.render(cname, True, TEXT_WHITE if is_prev else TEXT)
            surface.blit(cl, (rect.x+6, ry+(row_h-cl.get_height())//2))

            pr = pygame.Rect(rect.right-56, ry+2, 26, row_h-4)
            dr = pygame.Rect(rect.right-26, ry+2, 24, row_h-4)
            pygame.draw.rect(surface, (20,60,20), pr, border_radius=3)
            pygame.draw.rect(surface, (60,20,20), dr, border_radius=3)
            surface.blit(self.small_font.render("▶", True, GREEN),
                         (pr.centerx-5, pr.centery-6))
            surface.blit(self.small_font.render("✕", True, (255,100,100)),
                         (dr.centerx-5, dr.centery-6))
            self._clip_rects[cname]     = pr
            self._clip_del_rects[cname] = dr

        surface.set_clip(None)
        self._clip_list_r = rect

    def _draw_sheet_preview(self, surface, rect, mx, my):
        pygame.draw.rect(surface, PANEL_DARK, rect)
        pygame.draw.rect(surface, BORDER, rect, 1)
        if self._sheet_surf:
            sw2, sh2 = self._sheet_surf.get_size()
            scale = min((rect.width-8)/sw2, (rect.height-8)/sh2)
            dw = max(1, int(sw2*scale)); dh = max(1, int(sh2*scale))
            try:
                thumb = pygame.transform.smoothscale(self._sheet_surf, (dw, dh))
                bx = rect.x + (rect.width-dw)//2
                by = rect.y + (rect.height-dh)//2
                surface.blit(thumb, (bx, by))
                # Grid overlay
                try:
                    fw = int(self._inputs.get("frame_w","32") or 32)
                    fh = int(self._inputs.get("frame_h","32") or 32)
                    csw = fw*scale; csh = fh*scale
                    for c in range(int(dw/csw)+1):
                        pygame.draw.line(surface, (80,200,80),
                                         (bx+int(c*csw), by), (bx+int(c*csw), by+dh))
                    for r2 in range(int(dh/csh)+1):
                        pygame.draw.line(surface, (80,200,80),
                                         (bx, by+int(r2*csh)), (bx+dw, by+int(r2*csh)))
                except Exception:
                    pass
            except Exception:
                pass
        else:
            pl = self.font.render("No sheet loaded", True, TEXT_DIM)
            surface.blit(pl, (rect.centerx-pl.get_width()//2, rect.centery-pl.get_height()//2))

    def _draw_anim_preview(self, surface, rx, ry):
        label = self.font.render(f"Preview: {self._preview_clip or 'none'}", True, TEXT_DIM)
        surface.blit(label, (rx, ry))
        ry += 18
        pr = pygame.Rect(rx, ry, self.PREVIEW_SIZE, self.PREVIEW_SIZE)
        chk = pygame.Surface((self.PREVIEW_SIZE, self.PREVIEW_SIZE))
        for r4 in range(0, self.PREVIEW_SIZE, 8):
            for c4 in range(0, self.PREVIEW_SIZE, 8):
                col4 = (70,70,70) if (r4+c4)//8%2==0 else (45,45,45)
                pygame.draw.rect(chk, col4, (c4, r4, 8, 8))
        surface.blit(chk, (rx, ry))

        now = pygame.time.get_ticks()
        dt2 = min(0.1, (now - self._last_tick) / 1000.0)
        self._last_tick = now
        if self._preview_clip and self.sprite and self._preview_clip in self.sprite.animator.clips:
            clip = self.sprite.animator.clips[self._preview_clip]
            if clip.frame_indices:
                self._preview_time += dt2
                spf = 1.0 / max(1, clip.fps)
                while self._preview_time >= spf:
                    self._preview_time -= spf
                    self._preview_frame = (self._preview_frame+1) % len(clip.frame_indices)
                fs = clip.get_frame_surface(self._preview_frame)
                if fs:
                    try:
                        scaled = pygame.transform.scale(fs, (self.PREVIEW_SIZE, self.PREVIEW_SIZE))
                        surface.blit(scaled, (rx, ry))
                    except Exception:
                        pass
        pygame.draw.rect(surface, BORDER, pr, 1)

    def _draw_label(self, surface, text, x, y):
        lbl = self.small_font.render(text, True, TEXT_DIM)
        surface.blit(lbl, (x, y+4))

    def _draw_input(self, surface, key, x, y, w):
        r = pygame.Rect(x, y, w, 20)
        focused = (self._focused == key)
        pygame.draw.rect(surface, INPUT_FOCUS if focused else INPUT_BG, r, border_radius=3)
        pygame.draw.rect(surface, ACCENT if focused else BORDER,        r, 1, border_radius=3)
        val = self._inputs.get(key,"")
        if focused and (pygame.time.get_ticks()//500)%2==0:
            val = val+"|"
        lbl = self.small_font.render(val, True, TEXT_WHITE if focused else TEXT)
        old = surface.get_clip()
        surface.set_clip(r.inflate(-2,0))
        surface.blit(lbl, (r.x+3, r.centery-lbl.get_height()//2))
        surface.set_clip(old)
        if not hasattr(self, "_input_rects"): self._input_rects = {}
        self._input_rects[key] = r

    def _draw_seq_input(self, surface, key, x, y, w):
        r = pygame.Rect(x, y, w, 20)
        focused = (self._seq_focused == key)
        pygame.draw.rect(surface, INPUT_FOCUS if focused else INPUT_BG, r, border_radius=3)
        pygame.draw.rect(surface, ACCENT if focused else BORDER,        r, 1, border_radius=3)
        val = self._seq_inputs.get(key,"")
        if focused and (pygame.time.get_ticks()//500)%2==0:
            val = val+"|"
        lbl = self.small_font.render(val, True, TEXT_WHITE if focused else TEXT)
        old = surface.get_clip()
        surface.set_clip(r.inflate(-2,0))
        surface.blit(lbl, (r.x+3, r.centery-lbl.get_height()//2))
        surface.set_clip(old)
        if not hasattr(self, "_seq_input_rects"): self._seq_input_rects = {}
        self._seq_input_rects[key] = r

    # ── Events ───────────────────────────────────────────────────────────────

    def handle_event(self, event):
        if not self.visible:
            return None

        if event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
            mx, my = event.pos

            # Close button
            if hasattr(self, "_close_r") and self._close_r.collidepoint(mx,my):
                self.close(); return "close"

            # Tab switching
            for tid, tr in getattr(self, "_tab_rects", {}).items():
                if tr.collidepoint(mx,my):
                    self._tab = tid
                    self._focused = None
                    self._seq_focused = None
                    return None

            # ── Sheet tab events ───────────────────────────────────────────────
            if self._tab == "sheet":
                if hasattr(self,"_browse_r") and self._browse_r.collidepoint(mx,my):
                    path = _open_file_dialog("Open Sprite Sheet")
                    if path:
                        local_path = import_asset(path)
                        from animation import ASSETS
                        ASSETS.load(local_path)
                        self._load_sheet(local_path)
                    return None
                if hasattr(self,"_loop_r") and self._loop_r.collidepoint(mx,my):
                    self._clip_loop = not self._clip_loop; return None
                if hasattr(self,"_add_sheet_r") and self._add_sheet_r.collidepoint(mx,my):
                    self._recalc_grid()
                    ok = self._commit_sheet_clip()
                    return "clip_added" if ok else None
                # Input focus
                if hasattr(self,"_input_rects"):
                    hit = False
                    for k,r in self._input_rects.items():
                        if r.collidepoint(mx,my):
                            self._focused = k; hit = True; break
                    if not hit: self._focused = None

            # ── Sequence tab events ────────────────────────────────────────────
            else:
                if hasattr(self,"_seq_loop_r") and self._seq_loop_r.collidepoint(mx,my):
                    self._seq_loop = not self._seq_loop; return None

                if hasattr(self,"_seq_add_img_r") and self._seq_add_img_r.collidepoint(mx,my):
                    paths = self._open_multi_file_dialog()
                    for p in paths:
                        if not p:
                            continue
                        local_p = import_asset(p)
                        if not any(f["path"] == local_p for f in self._seq_frames):
                            self._seq_frames.append({"path": local_p, "surf": self._load_thumb(local_p)})
                    return None

                if hasattr(self,"_seq_add_folder_r") and self._seq_add_folder_r.collidepoint(mx,my):
                    from animation import ImageSequence, ASSETS
                    folder = self._open_folder_dialog()
                    if folder:
                        seq = ImageSequence(folder=folder)
                        seq.load()
                        folder_name = os.path.basename(os.path.normpath(folder)) or "sequence"
                        for p in seq._paths:
                            local_p = import_asset(p, subdir=folder_name)
                            if not any(f["path"] == local_p for f in self._seq_frames):
                                self._seq_frames.append({"path": local_p, "surf": self._load_thumb(local_p)})
                    return None

                if hasattr(self,"_seq_commit_r") and self._seq_commit_r.collidepoint(mx,my):
                    ok = self._commit_sequence_clip()
                    return "clip_added" if ok else None

                # Frame list buttons
                for i, dr in getattr(self,"_seq_frame_del_rects",{}).items():
                    if dr.collidepoint(mx,my) and i < len(self._seq_frames):
                        self._seq_frames.pop(i); return None
                for i, ur in getattr(self,"_seq_frame_up_rects",{}).items():
                    if ur.collidepoint(mx,my) and i > 0:
                        self._seq_frames[i], self._seq_frames[i-1] = \
                            self._seq_frames[i-1], self._seq_frames[i]
                        return None
                for i, dr2 in getattr(self,"_seq_frame_dn_rects",{}).items():
                    if dr2.collidepoint(mx,my) and i < len(self._seq_frames)-1:
                        self._seq_frames[i], self._seq_frames[i+1] = \
                            self._seq_frames[i+1], self._seq_frames[i]
                        return None

                # Seq input focus
                if hasattr(self,"_seq_input_rects"):
                    hit = False
                    for k,r in self._seq_input_rects.items():
                        if r.collidepoint(mx,my):
                            self._seq_focused = k; hit = True; break
                    if not hit: self._seq_focused = None

            # ── Shared: clip list ──────────────────────────────────────────────
            for cname, pr in getattr(self,"_clip_rects",{}).items():
                if pr.collidepoint(mx,my):
                    self._preview_clip  = cname
                    self._preview_frame = 0
                    self._preview_time  = 0.0
                    return None
            for cname, dr in getattr(self,"_clip_del_rects",{}).items():
                if dr.collidepoint(mx,my):
                    self._remove_clip(cname); return "clip_removed"

        # Scroll
        if event.type == pygame.MOUSEBUTTONDOWN:
            if event.button == 4:
                if hasattr(self,"_seq_frame_list_r") and \
                   self._seq_frame_list_r.collidepoint(event.pos):
                    self._seq_scroll = max(0, self._seq_scroll-52)
                elif hasattr(self,"_clip_list_r") and \
                     self._clip_list_r.collidepoint(event.pos):
                    self._clip_scroll = max(0, self._clip_scroll-24)
            if event.button == 5:
                if hasattr(self,"_seq_frame_list_r") and \
                   self._seq_frame_list_r.collidepoint(event.pos):
                    max_s = max(0, len(self._seq_frames)*52 - \
                                getattr(self,"_seq_frame_list_r",pygame.Rect(0,0,0,200)).height)
                    self._seq_scroll = min(max_s, self._seq_scroll+52)
                elif hasattr(self,"_clip_list_r") and \
                     self._clip_list_r.collidepoint(event.pos):
                    n = len(self.sprite.animator.clips) if self.sprite else 0
                    self._clip_scroll = min(max(0,n*24-80), self._clip_scroll+24)

        # Keyboard
        if event.type == pygame.KEYDOWN:
            if event.key == pygame.K_ESCAPE:
                self.close(); return "close"

            # Sheet tab inputs
            if self._tab == "sheet" and self._focused:
                k = self._focused
                if event.key == pygame.K_BACKSPACE:
                    self._inputs[k] = self._inputs[k][:-1]
                elif event.key in (pygame.K_RETURN, pygame.K_TAB):
                    self._focused = None; self._recalc_grid()
                elif event.unicode and event.unicode.isprintable():
                    self._inputs[k] += event.unicode

            # Sequence tab inputs
            elif self._tab == "sequence" and self._seq_focused:
                k = self._seq_focused
                if event.key == pygame.K_BACKSPACE:
                    self._seq_inputs[k] = self._seq_inputs[k][:-1]
                elif event.key in (pygame.K_RETURN, pygame.K_TAB):
                    self._seq_focused = None
                elif event.unicode and event.unicode.isprintable():
                    self._seq_inputs[k] += event.unicode

        return None

    # ── File dialogs ─────────────────────────────────────────────────────────

    def _open_multi_file_dialog(self):
        """Open a multi-select file dialog. Returns list of paths."""
        global _TK_ROOT
        try:
            if _TK_ROOT is None:
                import tkinter as tk
                _TK_ROOT = tk.Tk(); _TK_ROOT.withdraw()
            from tkinter import filedialog
            paths = filedialog.askopenfilenames(
                title="Select Images",
                filetypes=[("Image files","*.png *.jpg *.jpeg *.bmp *.gif *.webp"),
                           ("All files","*.*")]
            )
            return list(paths)
        except Exception:
            return []

    def _open_folder_dialog(self):
        """Open a folder picker dialog."""
        global _TK_ROOT
        try:
            if _TK_ROOT is None:
                import tkinter as tk
                _TK_ROOT = tk.Tk(); _TK_ROOT.withdraw()
            from tkinter import filedialog
            folder = filedialog.askdirectory(title="Select Image Folder")
            return folder or ""
        except Exception:
            return ""
