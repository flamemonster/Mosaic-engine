"""
tilemap_editor.py — Visual Tilemap Painter (F8)

A full-screen modal editor for painting Tilemap objects, opened by
selecting a Tilemap and pressing F8 (see engine.py). Mirrors the other
modal editors (ScriptEditorPanel, AnimationEditorPanel) in structure.

Tools:
  Brush       — paint the selected tile, click-drag to paint a stroke
  Rect        — click-drag a rectangle, fills it with the selected tile
                on release
  Fill        — flood-fill the connected region of matching tiles
  Eraser      — like Brush but paints -1 (empty)
  Eyedropper  — click a tile to pick it up as the new selected tile

Layers:
  Multiple named layers per tilemap (Tilemap.layers — see objects.py),
  drawn bottom-to-top. Each has an independent visibility toggle. Add,
  remove, reorder, and duplicate layers from the Layers panel. Painting
  always affects the currently active layer.

Undo/Redo:
  Every completed stroke (brush drag, single fill, rect fill, single
  eraser click) pushes ONE undo step — dragging the brush across fifty
  tiles is one undo, not fifty.

Tile Palette:
  Sliced from Tilemap.tileset_path using the tilemap's tile_size (same
  convention as animation.SpriteSheet — left-to-right, top-to-bottom).
  Click a tile to select it for painting. If no tileset is set yet,
  tile id 0 is still paintable — it draws as the tilemap's plain color
  until a tileset is assigned (matches renderer.py's existing fallback).
"""

import pygame
import os

from ui import InputField, PANEL_DARK, BORDER, TEXT, TEXT_DIM, TEXT_WHITE, \
    ACCENT, BTN, BTN_HOVER, SCROLLBAR, _open_file_dialog, import_asset


TOOL_ICONS = {
    "Brush":      "🖌",
    "Rect":       "▭",
    "Fill":       "🪣",
    "Eraser":     "🧹",
    "Eyedropper": "💧",
}


class TilemapEditorPanel:
    TOOLS = ["Brush", "Rect", "Fill", "Eraser", "Eyedropper"]

    def __init__(self):
        self.visible = False
        self.tilemap = None
        self._on_save = None
        self.font = None
        self.small_font = None
        self._rect = None

        self.current_tool = "Brush"
        self.active_layer = 0
        self.selected_tile = 0

        # Undo/redo — list of (layer_index, snapshot_dict); snapshot_dict
        # is {"tile_data": [...], "terrain_data": [...]} so a terrain
        # stroke (which touches both arrays) undoes/redoes cleanly too.
        self._undo_stack = []
        self._redo_stack = []
        self._stroke_snapshot = None

        # Canvas camera (grid-pixel space: col*tile_size, row*tile_size)
        self.cam_x = 0.0
        self.cam_y = 0.0
        self.zoom = 1.0

        self._painting = False
        self._rect_start = None      # (col, row)
        self._rect_last = None       # (col, row) — live preview end
        self._last_paint_cell = None
        self._panning = False
        self._pan_last = (0, 0)

        self._palette_scroll = 0

        # Rename state (layers)
        self._rename_field = InputField((0, 0, 10, 10), "")
        self._renaming_index = None

        # Grid resize fields
        self._col_field = InputField((0, 0, 50, 20), "20")
        self._row_field = InputField((0, 0, 50, 20), "15")

        # ── Terrain / autotiling state ────────────────────────────────────────
        self.terrain_mode = False
        self.active_terrain = None       # terrain name currently painting
        self._armed_bitmask = None       # bitmask awaiting a palette-tile click to assign
        self._terrain_rename_field = InputField((0, 0, 10, 10), "")
        self._terrain_renaming = None    # terrain name currently being renamed
        self._terrain_scroll = 0

        self._rects = {}   # hit-test rects rebuilt every draw()

    # ── Open / close ─────────────────────────────────────────────────────────

    def open(self, tilemap, on_save=None):
        self.tilemap = tilemap
        self._on_save = on_save
        self.visible = True
        self.active_layer = 0
        self._undo_stack = []
        self._redo_stack = []
        self.current_tool = "Brush"
        self.selected_tile = 0
        self.zoom = 1.0
        self.cam_x = 0.0
        self.cam_y = 0.0
        self._renaming_index = None
        self._col_field.value = str(tilemap.columns)
        self._row_field.value = str(tilemap.rows)
        self.terrain_mode = False
        self.active_terrain = next(iter(tilemap.terrains), None)
        self._armed_bitmask = None
        self._terrain_renaming = None

    def close(self):
        self.visible = False
        self.tilemap = None
        self._renaming_index = None
        self._rename_field.focused = False
        self._terrain_renaming = None
        self._terrain_rename_field.focused = False

    def is_text_editing(self):
        """True while the layer/terrain-rename field has keyboard focus
        — the engine can use this to suppress its own shortcuts if needed."""
        return self.visible and (self._rename_field.focused or
                                  self._col_field.focused or self._row_field.focused or
                                  self._terrain_rename_field.focused)

    # ── Undo / redo ────────────────────────────────────────────────────────
    # Snapshots always capture BOTH tile_data and terrain_data for the
    # active layer, so a terrain stroke (which writes to both arrays)
    # undoes/redoes as a single clean step just like a plain tile stroke.

    def _snapshot(self, layer_idx):
        layer = self.tilemap.layers[layer_idx]
        return {
            "tile_data": list(layer["tile_data"]),
            "terrain_data": list(layer.get("terrain_data") or [None] * len(layer["tile_data"])),
        }

    def _restore(self, layer_idx, snap):
        layer = self.tilemap.layers[layer_idx]
        layer["tile_data"] = list(snap["tile_data"])
        layer["terrain_data"] = list(snap["terrain_data"])

    def _begin_stroke(self):
        self._stroke_snapshot = self._snapshot(self.active_layer)

    def _end_stroke(self):
        if self._stroke_snapshot is None:
            return
        after = self._snapshot(self.active_layer)
        if after != self._stroke_snapshot:
            self._undo_stack.append((self.active_layer, self._stroke_snapshot))
            if len(self._undo_stack) > 100:
                self._undo_stack.pop(0)
            self._redo_stack.clear()
        self._stroke_snapshot = None

    def undo(self):
        if not self._undo_stack:
            return
        layer_idx, snap = self._undo_stack.pop()
        if layer_idx >= len(self.tilemap.layers):
            return
        current = self._snapshot(layer_idx)
        self._redo_stack.append((layer_idx, current))
        self._restore(layer_idx, snap)

    def redo(self):
        if not self._redo_stack:
            return
        layer_idx, snap = self._redo_stack.pop()
        if layer_idx >= len(self.tilemap.layers):
            return
        current = self._snapshot(layer_idx)
        self._undo_stack.append((layer_idx, current))
        self._restore(layer_idx, snap)

    # ── Painting operations (plain tiles) ───────────────────────────────────

    def _paint_cell(self, col, row, tile_id):
        if 0 <= col < self.tilemap.columns and 0 <= row < self.tilemap.rows:
            # Local indices (not world tile coords) — the editor works in
            # window space even on streaming maps with a non-zero origin.
            self.tilemap._set_local(col, row, tile_id, layer=self.active_layer)

    def _flood_fill(self, start_col, start_row, new_id):
        tm = self.tilemap
        layer_data = tm.layers[self.active_layer]["tile_data"]
        cols, rows = tm.columns, tm.rows
        if not (0 <= start_col < cols and 0 <= start_row < rows):
            return
        target_id = layer_data[start_row * cols + start_col]
        if target_id == new_id:
            return
        stack = [(start_col, start_row)]
        visited = set()
        while stack:
            c, r = stack.pop()
            if not (0 <= c < cols and 0 <= r < rows):
                continue
            if (c, r) in visited:
                continue
            idx = r * cols + c
            if layer_data[idx] != target_id:
                continue
            visited.add((c, r))
            layer_data[idx] = new_id
            stack.append((c + 1, r)); stack.append((c - 1, r))
            stack.append((c, r + 1)); stack.append((c, r - 1))

    def _fill_rect(self, c0, r0, c1, r1, tile_id):
        c0, c1 = sorted((c0, c1))
        r0, r1 = sorted((r0, r1))
        for r in range(r0, r1 + 1):
            for c in range(c0, c1 + 1):
                self._paint_cell(c, r, tile_id)

    # ── Painting operations (terrain / autotile mode) ───────────────────────

    def _paint_terrain_cell(self, col, row):
        if self.active_terrain:
            self.tilemap.paint_terrain(col, row, self.active_terrain, layer=self.active_layer)

    def _erase_terrain_cell(self, col, row):
        self.tilemap.erase_terrain(col, row, layer=self.active_layer)

    def _flood_fill_terrain(self, start_col, start_row, new_terrain):
        tm = self.tilemap
        td = tm.layers[self.active_layer].get("terrain_data")
        cols, rows = tm.columns, tm.rows
        if not td or not (0 <= start_col < cols and 0 <= start_row < rows):
            return
        target = td[start_row * cols + start_col]
        if target == new_terrain:
            return
        stack = [(start_col, start_row)]
        visited = set()
        while stack:
            c, r = stack.pop()
            if not (0 <= c < cols and 0 <= r < rows) or (c, r) in visited:
                continue
            if td[r * cols + c] != target:
                continue
            visited.add((c, r))
            stack.append((c + 1, r)); stack.append((c - 1, r))
            stack.append((c, r + 1)); stack.append((c, r - 1))
        for c, r in visited:
            if new_terrain:
                tm.paint_terrain(c, r, new_terrain, layer=self.active_layer)
            else:
                tm.erase_terrain(c, r, layer=self.active_layer)

    def _fill_rect_terrain(self, c0, r0, c1, r1):
        c0, c1 = sorted((c0, c1))
        r0, r1 = sorted((r0, r1))
        for r in range(r0, r1 + 1):
            for c in range(c0, c1 + 1):
                if 0 <= c < self.tilemap.columns and 0 <= r < self.tilemap.rows:
                    if self.active_terrain:
                        self.tilemap.paint_terrain(c, r, self.active_terrain, layer=self.active_layer)

    # ── Coordinate transforms (grid-pixel space) ───────────────────────────

    def _w2s(self, wx, wy, canvas_rect):
        sx = (wx - self.cam_x) * self.zoom + canvas_rect.x
        sy = (wy - self.cam_y) * self.zoom + canvas_rect.y
        return sx, sy

    def _s2w(self, sx, sy, canvas_rect):
        wx = (sx - canvas_rect.x) / self.zoom + self.cam_x
        wy = (sy - canvas_rect.y) / self.zoom + self.cam_y
        return wx, wy

    def _cell_at(self, sx, sy, canvas_rect):
        wx, wy = self._s2w(sx, sy, canvas_rect)
        ts = self.tilemap.tile_size
        return int(wx // ts), int(wy // ts)

    def _zoom_at(self, sx, sy, canvas_rect, factor):
        wx, wy = self._s2w(sx, sy, canvas_rect)
        self.zoom = max(0.15, min(8.0, self.zoom * factor))
        self.cam_x = wx - (sx - canvas_rect.x) / self.zoom
        self.cam_y = wy - (sy - canvas_rect.y) / self.zoom

    # ── Draw ─────────────────────────────────────────────────────────────────

    def draw(self, surface):
        if not self.visible or not self.tilemap:
            return
        if not self.font:
            self.font = pygame.font.SysFont("Segoe UI", 12)
            self.small_font = pygame.font.SysFont("Segoe UI", 11)

        sw, sh = surface.get_size()
        pad = 36
        rect = pygame.Rect(pad, pad, sw - pad * 2, sh - pad * 2)
        self._rect = rect
        mx, my = pygame.mouse.get_pos()
        self._rects = {}

        ov = pygame.Surface((sw, sh), pygame.SRCALPHA)
        ov.fill((0, 0, 0, 180))
        surface.blit(ov, (0, 0))

        pygame.draw.rect(surface, (24, 24, 30), rect, border_radius=6)
        pygame.draw.rect(surface, ACCENT, rect, 2, border_radius=6)

        # ── Title bar ─────────────────────────────────────────────────────────
        tb = pygame.Rect(rect.x, rect.y, rect.width, 30)
        pygame.draw.rect(surface, (35, 35, 50), tb,
                         border_top_left_radius=6, border_top_right_radius=6)
        title = self.font.render(
            f"  🗺  Tilemap Painter — {self.tilemap.name}  |  Ctrl+Z/Y undo/redo  |  Esc close",
            True, TEXT_DIM)
        surface.blit(title, (rect.x + 6, tb.centery - title.get_height() // 2))

        close_r = pygame.Rect(rect.right - 28, rect.y + 5, 20, 20)
        pygame.draw.rect(surface, (180, 60, 60) if close_r.collidepoint(mx, my) else (80, 40, 40),
                         close_r, border_radius=3)
        xl = self.font.render("✕", True, TEXT_WHITE)
        surface.blit(xl, (close_r.centerx - xl.get_width() // 2, close_r.centery - xl.get_height() // 2))
        self._rects["close"] = close_r

        body = pygame.Rect(rect.x + 6, rect.y + 36, rect.width - 12, rect.height - 42)

        left_w = 200
        right_w = 170
        left = pygame.Rect(body.x, body.y, left_w, body.height)
        canvas_r = pygame.Rect(body.x + left_w + 6, body.y, body.width - left_w - right_w - 12, body.height)
        palette_r = pygame.Rect(canvas_r.right + 6, body.y, right_w, body.height)

        self._draw_left_panel(surface, left, mx, my)
        self._draw_canvas(surface, canvas_r, mx, my)
        self._draw_palette(surface, palette_r, mx, my)

    def _draw_left_panel(self, surface, rect, mx, my):
        pygame.draw.rect(surface, PANEL_DARK, rect)
        pygame.draw.rect(surface, BORDER, rect, 1)
        y = rect.y + 6

        # ── Tools ────────────────────────────────────────────────────────────
        hdr = self.small_font.render("Tools", True, (150, 170, 220))
        surface.blit(hdr, (rect.x + 6, y)); y += 16
        self._rects["tools"] = {}
        for tool in self.TOOLS:
            tr = pygame.Rect(rect.x + 6, y, rect.width - 12, 24)
            active = (tool == self.current_tool)
            bg = ACCENT if active else (BTN_HOVER if tr.collidepoint(mx, my) else BTN)
            pygame.draw.rect(surface, bg, tr, border_radius=4)
            icon = TOOL_ICONS.get(tool, "?")
            lbl = self.font.render(f"{icon}  {tool}", True, TEXT_WHITE if active else TEXT)
            surface.blit(lbl, (tr.x + 8, tr.centery - lbl.get_height() // 2))
            self._rects["tools"][tool] = tr
            y += 27

        y += 6
        pygame.draw.line(surface, BORDER, (rect.x + 4, y), (rect.right - 4, y))
        y += 8

        # ── Terrain mode toggle ─────────────────────────────────────────────────
        tt_r = pygame.Rect(rect.x + 6, y, rect.width - 12, 24)
        tt_bg = (60, 120, 80) if self.terrain_mode else (BTN_HOVER if tt_r.collidepoint(mx, my) else BTN)
        pygame.draw.rect(surface, tt_bg, tt_r, border_radius=4)
        tt_lbl = self.font.render(
            "🧩 Terrain Mode: ON" if self.terrain_mode else "🧩 Terrain Mode: OFF",
            True, TEXT_WHITE if self.terrain_mode else TEXT)
        surface.blit(tt_lbl, (tt_r.centerx - tt_lbl.get_width() // 2, tt_r.centery - tt_lbl.get_height() // 2))
        self._rects["terrain_toggle"] = tt_r
        y += 30

        pygame.draw.line(surface, BORDER, (rect.x + 4, y), (rect.right - 4, y))
        y += 8

        if self.terrain_mode:
            self._draw_terrain_section(surface, rect, y, mx, my)
            return

        # ── Grid resize ──────────────────────────────────────────────────────
        hdr2 = self.small_font.render(f"Grid  (tile {self.tilemap.tile_size}px)", True, (150, 170, 220))
        surface.blit(hdr2, (rect.x + 6, y)); y += 16
        lbl_c = self.small_font.render("Cols", True, TEXT_DIM)
        surface.blit(lbl_c, (rect.x + 6, y + 4))
        self._col_field.rect = pygame.Rect(rect.x + 42, y, 44, 20)
        self._col_field.draw(surface, self.font)
        lbl_r = self.small_font.render("Rows", True, TEXT_DIM)
        surface.blit(lbl_r, (rect.x + 92, y + 4))
        self._row_field.rect = pygame.Rect(rect.x + 130, y, 44, 20)
        self._row_field.draw(surface, self.font)
        y += 24
        resize_r = pygame.Rect(rect.x + 6, y, rect.width - 12, 22)
        pygame.draw.rect(surface, BTN_HOVER if resize_r.collidepoint(mx, my) else BTN,
                         resize_r, border_radius=4)
        rl = self.small_font.render("Resize Grid", True, TEXT)
        surface.blit(rl, (resize_r.centerx - rl.get_width() // 2, resize_r.centery - rl.get_height() // 2))
        self._rects["resize"] = resize_r
        y += 28

        # ── Tileset ──────────────────────────────────────────────────────────
        hdr3 = self.small_font.render("Tileset", True, (150, 170, 220))
        surface.blit(hdr3, (rect.x + 6, y)); y += 16
        short = os.path.basename(self.tilemap.tileset_path) if self.tilemap.tileset_path else "(none)"
        path_r = pygame.Rect(rect.x + 6, y, rect.width - 12, 20)
        pygame.draw.rect(surface, (30, 30, 38), path_r, border_radius=3)
        pygame.draw.rect(surface, BORDER, path_r, 1, border_radius=3)
        sl = self.small_font.render(short, True, TEXT)
        old_clip = surface.get_clip(); surface.set_clip(path_r.inflate(-4, 0))
        surface.blit(sl, (path_r.x + 4, path_r.centery - sl.get_height() // 2))
        surface.set_clip(old_clip)
        y += 24
        browse_r = pygame.Rect(rect.x + 6, y, rect.width - 12, 22)
        pygame.draw.rect(surface, BTN_HOVER if browse_r.collidepoint(mx, my) else BTN,
                         browse_r, border_radius=4)
        bl = self.small_font.render("Browse…", True, TEXT)
        surface.blit(bl, (browse_r.centerx - bl.get_width() // 2, browse_r.centery - bl.get_height() // 2))
        self._rects["browse"] = browse_r
        y += 30

        pygame.draw.line(surface, BORDER, (rect.x + 4, y), (rect.right - 4, y))
        y += 8

        # ── Layers ───────────────────────────────────────────────────────────
        hdr4 = self.small_font.render(f"Layers ({len(self.tilemap.layers)})", True, (150, 220, 160))
        surface.blit(hdr4, (rect.x + 6, y))
        add_r = pygame.Rect(rect.right - 50, y - 2, 44, 18)
        pygame.draw.rect(surface, (28, 55, 32) if not add_r.collidepoint(mx, my) else (44, 84, 48),
                         add_r, border_radius=3)
        al = self.small_font.render("+ Add", True, (150, 220, 160))
        surface.blit(al, (add_r.centerx - al.get_width() // 2, add_r.centery - al.get_height() // 2))
        self._rects["add_layer"] = add_r
        y += 20

        self._rects["layer_rows"] = {}
        self._rects["layer_eye"] = {}
        self._rects["layer_del"] = {}
        self._rects["layer_up"] = {}
        self._rects["layer_dn"] = {}
        self._rects["layer_dup"] = {}

        # Layers list top (index len-1) to bottom (index 0) — matches
        # drawing order visually (topmost layer shown first in the list).
        for i in reversed(range(len(self.tilemap.layers))):
            layer = self.tilemap.layers[i]
            row_r = pygame.Rect(rect.x + 4, y, rect.width - 8, 22)
            active = (i == self.active_layer)
            bg = (40, 60, 90) if active else (BTN_HOVER if row_r.collidepoint(mx, my) else (30, 30, 36))
            pygame.draw.rect(surface, bg, row_r, border_radius=3)

            eye_r = pygame.Rect(row_r.x + 2, row_r.y + 2, 18, 18)
            eye_col = (120, 220, 140) if layer["visible"] else (90, 90, 100)
            pygame.draw.rect(surface, (24, 24, 30), eye_r, border_radius=3)
            el = self.small_font.render("👁" if layer["visible"] else "–", True, eye_col)
            surface.blit(el, (eye_r.centerx - el.get_width() // 2, eye_r.centery - el.get_height() // 2))
            self._rects["layer_eye"][i] = eye_r

            if self._renaming_index == i:
                self._rename_field.rect = pygame.Rect(row_r.x + 22, row_r.y + 1, row_r.width - 90, 20)
                self._rename_field.draw(surface, self.small_font)
            else:
                nl = self.small_font.render(layer["name"], True, TEXT_WHITE if active else TEXT)
                old_clip = surface.get_clip()
                surface.set_clip(pygame.Rect(row_r.x + 22, row_r.y, row_r.width - 90, row_r.height))
                surface.blit(nl, (row_r.x + 22, row_r.centery - nl.get_height() // 2))
                surface.set_clip(old_clip)

            up_r = pygame.Rect(row_r.right - 66, row_r.y + 1, 16, 20)
            dn_r = pygame.Rect(row_r.right - 50, row_r.y + 1, 16, 20)
            dup_r = pygame.Rect(row_r.right - 34, row_r.y + 1, 16, 20)
            del_r = pygame.Rect(row_r.right - 18, row_r.y + 1, 16, 20)
            for r2, sym, col in ((up_r, "▲", (140, 160, 220)), (dn_r, "▼", (140, 160, 220)),
                                 (dup_r, "⧉", (160, 160, 200)), (del_r, "✕", (255, 140, 140))):
                hov = r2.collidepoint(mx, my)
                pygame.draw.rect(surface, (60, 60, 80) if hov else (40, 40, 50), r2, border_radius=2)
                s = self.small_font.render(sym, True, col)
                surface.blit(s, (r2.centerx - s.get_width() // 2, r2.centery - s.get_height() // 2))
            self._rects["layer_up"][i] = up_r
            self._rects["layer_dn"][i] = dn_r
            self._rects["layer_dup"][i] = dup_r
            self._rects["layer_del"][i] = del_r
            self._rects["layer_rows"][i] = row_r

            y += 24
            if y > rect.bottom - 10:
                break

    def _draw_terrain_section(self, surface, rect, y, mx, my):
        """Left-panel content shown while Terrain Mode is ON — a compact
        layer selector (the full Layers panel is hidden here to save
        space; toggle Terrain Mode off to reach it), the terrain list,
        and a 4x4 autotile rule grid for whichever terrain is active."""
        tm = self.tilemap

        # Compact layer selector
        lbl = self.small_font.render("Layer:", True, TEXT_DIM)
        surface.blit(lbl, (rect.x + 6, y + 4))
        layer_name = tm.layers[self.active_layer]["name"] if self.active_layer < len(tm.layers) else "?"
        name_r = pygame.Rect(rect.x + 48, y, rect.width - 92, 20)
        pygame.draw.rect(surface, (30, 30, 38), name_r, border_radius=3)
        pygame.draw.rect(surface, BORDER, name_r, 1, border_radius=3)
        nl = self.small_font.render(layer_name, True, TEXT)
        old_clip = surface.get_clip(); surface.set_clip(name_r.inflate(-4, 0))
        surface.blit(nl, (name_r.x + 4, name_r.centery - nl.get_height() // 2))
        surface.set_clip(old_clip)
        prev_r = pygame.Rect(rect.right - 42, y, 18, 20)
        next_r = pygame.Rect(rect.right - 22, y, 18, 20)
        for r2, sym in ((prev_r, "◀"), (next_r, "▶")):
            pygame.draw.rect(surface, BTN_HOVER if r2.collidepoint(mx, my) else BTN, r2, border_radius=3)
            s = self.small_font.render(sym, True, TEXT)
            surface.blit(s, (r2.centerx - s.get_width() // 2, r2.centery - s.get_height() // 2))
        self._rects["terrain_layer_prev"] = prev_r
        self._rects["terrain_layer_next"] = next_r
        y += 26

        pygame.draw.line(surface, BORDER, (rect.x + 4, y), (rect.right - 4, y))
        y += 8

        # Terrain list
        hdr = self.small_font.render(f"Terrains ({len(tm.terrains)})", True, (200, 160, 255))
        surface.blit(hdr, (rect.x + 6, y))
        add_r = pygame.Rect(rect.right - 50, y - 2, 44, 18)
        pygame.draw.rect(surface, (85, 55, 120) if add_r.collidepoint(mx, my) else (60, 40, 90),
                         add_r, border_radius=3)
        al = self.small_font.render("+ New", True, (210, 180, 255))
        surface.blit(al, (add_r.centerx - al.get_width() // 2, add_r.centery - al.get_height() // 2))
        self._rects["add_terrain"] = add_r
        y += 20

        self._rects["terrain_rows"] = {}
        self._rects["terrain_del"] = {}
        for name in list(tm.terrains.keys()):
            t = tm.terrains[name]
            row_r = pygame.Rect(rect.x + 4, y, rect.width - 8, 22)
            active = (name == self.active_terrain)
            bg = (60, 40, 90) if active else (BTN_HOVER if row_r.collidepoint(mx, my) else (30, 30, 36))
            pygame.draw.rect(surface, bg, row_r, border_radius=3)
            swatch_r = pygame.Rect(row_r.x + 3, row_r.y + 3, 16, 16)
            pygame.draw.rect(surface, t["color"], swatch_r, border_radius=2)

            if self._terrain_renaming == name:
                self._terrain_rename_field.rect = pygame.Rect(row_r.x + 24, row_r.y + 1, row_r.width - 46, 20)
                self._terrain_rename_field.draw(surface, self.small_font)
            else:
                nl2 = self.small_font.render(name, True, TEXT_WHITE if active else TEXT)
                old_clip = surface.get_clip()
                surface.set_clip(pygame.Rect(row_r.x + 24, row_r.y, row_r.width - 46, row_r.height))
                surface.blit(nl2, (row_r.x + 24, row_r.centery - nl2.get_height() // 2))
                surface.set_clip(old_clip)

            del_r = pygame.Rect(row_r.right - 18, row_r.y + 1, 16, 20)
            pygame.draw.rect(surface, (110, 40, 40) if del_r.collidepoint(mx, my) else (60, 30, 30),
                             del_r, border_radius=2)
            xs = self.small_font.render("✕", True, (255, 140, 140))
            surface.blit(xs, (del_r.centerx - xs.get_width() // 2, del_r.centery - xs.get_height() // 2))
            self._rects["terrain_rows"][name] = row_r
            self._rects["terrain_del"][name] = del_r
            y += 24
            if y > rect.bottom - 160:
                break

        y += 6
        pygame.draw.line(surface, BORDER, (rect.x + 4, y), (rect.right - 4, y))
        y += 8

        if self.active_terrain and self.active_terrain in tm.terrains:
            self._draw_rule_grid(surface, rect, y, mx, my)
        else:
            hint = self.small_font.render("Select or create a terrain", True, TEXT_DIM)
            hint2 = self.small_font.render("to edit its autotile rules.", True, TEXT_DIM)
            surface.blit(hint, (rect.x + 6, y))
            surface.blit(hint2, (rect.x + 6, y + 14))

    def _draw_rule_grid(self, surface, rect, y, mx, my):
        """4x4 grid — one cell per 4-bit neighbor bitmask (N=1,E=2,S=4,
        W=8). Click a cell to arm it, then click a tile in the palette
        (still visible on the right) to assign it. Right-click a cell to
        clear its rule. Small pips on each cell show which sides it
        represents a same-terrain connection on."""
        hdr = self.small_font.render("Rules — click cell, then", True, (200, 160, 255))
        hdr2 = self.small_font.render("a palette tile to assign", True, (200, 160, 255))
        surface.blit(hdr, (rect.x + 6, y))
        surface.blit(hdr2, (rect.x + 6, y + 13))
        y += 30

        terr = self.tilemap.terrains[self.active_terrain]
        cell = 30
        pad2 = 3
        grid_x = rect.x + 8
        self._rects["rule_cells"] = {}
        for mask in range(16):
            col = mask % 4
            row = mask // 4
            cx = grid_x + col * (cell + pad2)
            cy = y + row * (cell + pad2)
            cell_r = pygame.Rect(cx, cy, cell, cell)
            armed = (self._armed_bitmask == mask)
            tid = terr["rules"].get(mask)
            bg = (255, 210, 80) if armed else ((60, 60, 80) if cell_r.collidepoint(mx, my) else (26, 26, 32))
            pygame.draw.rect(surface, bg, cell_r, border_radius=3)
            if tid is not None and tid >= 0:
                frame = self.tilemap.get_frame(tid, animate=False)
                if frame:
                    try:
                        thumb = pygame.transform.smoothscale(frame, (cell - 4, cell - 4))
                        surface.blit(thumb, (cx + 2, cy + 2))
                    except Exception:
                        pass
                else:
                    pygame.draw.rect(surface, self.tilemap.color, (cx + 3, cy + 3, cell - 6, cell - 6))
            pip = (140, 220, 140)
            if mask & 1: pygame.draw.line(surface, pip, (cx + cell / 2, cy), (cx + cell / 2, cy + 4), 2)
            if mask & 2: pygame.draw.line(surface, pip, (cx + cell, cy + cell / 2), (cx + cell - 4, cy + cell / 2), 2)
            if mask & 4: pygame.draw.line(surface, pip, (cx + cell / 2, cy + cell), (cx + cell / 2, cy + cell - 4), 2)
            if mask & 8: pygame.draw.line(surface, pip, (cx, cy + cell / 2), (cx + 4, cy + cell / 2), 2)
            pygame.draw.rect(surface, BORDER, cell_r, 1, border_radius=3)
            self._rects["rule_cells"][mask] = cell_r
        y += 4 * (cell + pad2) + 8

        dl = self.small_font.render("Default (unmatched combo):", True, TEXT_DIM)
        surface.blit(dl, (rect.x + 6, y))
        y += 14
        dcell_r = pygame.Rect(rect.x + 8, y, cell, cell)
        armed = (self._armed_bitmask == "default")
        bg = (255, 210, 80) if armed else ((60, 60, 80) if dcell_r.collidepoint(mx, my) else (26, 26, 32))
        pygame.draw.rect(surface, bg, dcell_r, border_radius=3)
        dtid = terr.get("default_tile", -1)
        if dtid is not None and dtid >= 0:
            frame = self.tilemap.get_frame(dtid, animate=False)
            if frame:
                try:
                    thumb = pygame.transform.smoothscale(frame, (cell - 4, cell - 4))
                    surface.blit(thumb, (dcell_r.x + 2, dcell_r.y + 2))
                except Exception:
                    pass
        pygame.draw.rect(surface, BORDER, dcell_r, 1, border_radius=3)
        self._rects["rule_default_cell"] = dcell_r

    def _draw_canvas(self, surface, rect, mx, my):
        pygame.draw.rect(surface, (16, 16, 20), rect)
        old_clip = surface.get_clip()
        surface.set_clip(rect)

        tm = self.tilemap
        ts = tm.tile_size * self.zoom
        ox, oy = self._w2s(0, 0, rect)

        # Checkerboard background for the map bounds
        if ts >= 0.5:
            map_w = tm.columns * ts
            map_h = tm.rows * ts
            map_rect = pygame.Rect(int(ox), int(oy), max(1, int(map_w)), max(1, int(map_h)))
            chk = pygame.Surface((max(1, map_rect.width), max(1, map_rect.height)))
            step = max(4, int(ts))
            for ry in range(0, map_rect.height, step):
                for rx in range(0, map_rect.width, step):
                    c = (46, 46, 52) if ((rx // step) + (ry // step)) % 2 == 0 else (38, 38, 44)
                    pygame.draw.rect(chk, c, (rx, ry, step, step))
            surface.blit(chk, map_rect.topleft)
            pygame.draw.rect(surface, (90, 90, 110), map_rect, 1)

            col0 = max(0, int((rect.left - ox) / ts))
            row0 = max(0, int((rect.top - oy) / ts))
            col1 = min(tm.columns, int((rect.right - ox) / ts) + 2)
            row1 = min(tm.rows, int((rect.bottom - oy) / ts) + 2)
            tile_px = max(1, int(ts))

            for layer in tm.layers:
                if not layer.get("visible", True):
                    continue
                data = layer["tile_data"]
                for row in range(row0, row1):
                    base = row * tm.columns
                    for col in range(col0, col1):
                        tid = data[base + col]
                        if tid < 0:
                            continue
                        tx = ox + col * ts
                        ty = oy + row * ts
                        frame = tm.get_frame(tid)
                        if frame is not None:
                            try:
                                scaled = pygame.transform.scale(frame, (tile_px, tile_px))
                                surface.blit(scaled, (int(tx), int(ty)))
                            except Exception:
                                pass
                        else:
                            pygame.draw.rect(surface, tm.color, (int(tx), int(ty), tile_px, tile_px))

            # Grid lines (only when zoomed in enough to be legible)
            if ts >= 6:
                for col in range(col0, col1 + 1):
                    lx = int(ox + col * ts)
                    pygame.draw.line(surface, (60, 60, 70), (lx, max(rect.top, int(oy))),
                                     (lx, min(rect.bottom, int(oy + map_h))))
                for row in range(row0, row1 + 1):
                    ly = int(oy + row * ts)
                    pygame.draw.line(surface, (60, 60, 70), (max(rect.left, int(ox)), ly),
                                     (min(rect.right, int(ox + map_w)), ly))

            # Hover cell highlight
            if rect.collidepoint(mx, my):
                hc, hr = self._cell_at(mx, my, rect)
                if 0 <= hc < tm.columns and 0 <= hr < tm.rows:
                    hx = ox + hc * ts
                    hy = oy + hr * ts
                    pygame.draw.rect(surface, (255, 220, 80),
                                     (int(hx), int(hy), tile_px, tile_px), 2)

            # Terrain tint overlay (Terrain Mode only) — helps visualize
            # which cells on the active layer belong to which terrain,
            # independent of what the resulting autotiled sprite looks like
            if self.terrain_mode:
                td = tm.layers[self.active_layer].get("terrain_data")
                if td:
                    tint_surf = pygame.Surface((tile_px, tile_px), pygame.SRCALPHA)
                    for row in range(row0, row1):
                        base = row * tm.columns
                        for col in range(col0, col1):
                            terrain_name = td[base + col]
                            if not terrain_name or terrain_name not in tm.terrains:
                                continue
                            color = tm.terrains[terrain_name]["color"]
                            tint_surf.fill((*color, 90))
                            tx = ox + col * ts
                            ty = oy + row * ts
                            surface.blit(tint_surf, (int(tx), int(ty)))

            # Rect-tool live preview
            if self.current_tool == "Rect" and self._rect_start and self._rect_last:
                c0, r0 = self._rect_start
                c1, r1 = self._rect_last
                cc0, cc1 = sorted((c0, c1)); rr0, rr1 = sorted((r0, r1))
                px = ox + cc0 * ts
                py = oy + rr0 * ts
                pw = (cc1 - cc0 + 1) * ts
                ph = (rr1 - rr0 + 1) * ts
                prev = pygame.Surface((max(1, int(pw)), max(1, int(ph))), pygame.SRCALPHA)
                prev.fill((80, 180, 255, 70))
                surface.blit(prev, (int(px), int(py)))
                pygame.draw.rect(surface, (120, 200, 255), (int(px), int(py), int(pw), int(ph)), 2)

        surface.set_clip(old_clip)
        pygame.draw.rect(surface, BORDER, rect, 1)
        self._rects["canvas"] = rect

        # Status strip under canvas title area (drawn inside bottom-left corner)
        layer_name = tm.layers[self.active_layer]["name"] if self.active_layer < len(tm.layers) else "?"
        if self.terrain_mode:
            status = (f"Tool: {self.current_tool}   Layer: {layer_name}   "
                     f"Terrain: {self.active_terrain or '(none selected)'}   Zoom: {self.zoom:.2f}x   "
                     f"Undo: {len(self._undo_stack)}  Redo: {len(self._redo_stack)}")
        else:
            status = (f"Tool: {self.current_tool}   Layer: {layer_name}   "
                     f"Tile: {self.selected_tile}   Zoom: {self.zoom:.2f}x   "
                     f"Undo: {len(self._undo_stack)}  Redo: {len(self._redo_stack)}")
        sl = self.small_font.render(status, True, TEXT_DIM)
        surface.blit(sl, (rect.x + 4, rect.bottom + 2))

    def _draw_palette(self, surface, rect, mx, my):
        pygame.draw.rect(surface, PANEL_DARK, rect)
        pygame.draw.rect(surface, BORDER, rect, 1)
        if self._armed_bitmask is not None:
            hdr = self.small_font.render("Click a tile to assign →", True, (255, 210, 80))
        else:
            hdr = self.small_font.render("Tile Palette", True, (150, 170, 220))
        surface.blit(hdr, (rect.x + 6, rect.y + 4))

        tm = self.tilemap
        tm._ensure_sheet()
        grid_r = pygame.Rect(rect.x + 4, rect.y + 22, rect.width - 8, rect.height - 26)
        pygame.draw.rect(surface, (16, 16, 20), grid_r)

        if tm._sheet is None:
            msg = self.small_font.render("No tileset —", True, TEXT_DIM)
            msg2 = self.small_font.render("click Browse to load one.", True, TEXT_DIM)
            surface.blit(msg, (grid_r.x + 6, grid_r.y + 6))
            surface.blit(msg2, (grid_r.x + 6, grid_r.y + 20))
            note = self.small_font.render("(Tile 0 still paints —", True, (90, 90, 100))
            note2 = self.small_font.render("shows as the map color.)", True, (90, 90, 100))
            surface.blit(note, (grid_r.x + 6, grid_r.y + 44))
            surface.blit(note2, (grid_r.x + 6, grid_r.y + 58))
            self._rects["palette_items"] = {}
            self._rects["palette_grid"] = grid_r
            return

        frames = tm._sheet.frames
        cell = 40
        pad2 = 3
        cols = max(1, (grid_r.width - pad2) // (cell + pad2))

        old_clip = surface.get_clip()
        surface.set_clip(grid_r)
        self._rects["palette_items"] = {}
        for i, frame in enumerate(frames):
            col = i % cols
            row = i // cols
            cx = grid_r.x + pad2 + col * (cell + pad2)
            cy = grid_r.y + pad2 + row * (cell + pad2) - self._palette_scroll
            if cy + cell < grid_r.y or cy > grid_r.bottom:
                self._rects["palette_items"][i] = pygame.Rect(cx, cy, cell, cell)
                continue
            cell_r = pygame.Rect(cx, cy, cell, cell)
            selected = (i == self.selected_tile)
            bg = (40, 70, 110) if selected else ((50, 50, 60) if cell_r.collidepoint(mx, my) else (28, 28, 34))
            pygame.draw.rect(surface, bg, cell_r, border_radius=2)
            try:
                thumb = pygame.transform.smoothscale(frame, (cell - 4, cell - 4))
                surface.blit(thumb, (cx + 2, cy + 2))
            except Exception:
                pass
            if selected:
                pygame.draw.rect(surface, (120, 200, 255), cell_r, 2, border_radius=2)
            self._rects["palette_items"][i] = cell_r
        surface.set_clip(old_clip)
        self._rects["palette_grid"] = grid_r
        self._palette_cols = cols
        self._palette_cell = cell + pad2

        total_rows = max(1, (len(frames) + cols - 1) // cols)
        total_h = total_rows * (cell + pad2)
        if total_h > grid_r.height:
            bar_h = max(16, int(grid_r.height * grid_r.height / total_h))
            max_s = total_h - grid_r.height
            bar_y = grid_r.y + int(self._palette_scroll / max(1, max_s) * (grid_r.height - bar_h))
            pygame.draw.rect(surface, SCROLLBAR, (rect.right - 6, bar_y, 4, bar_h), border_radius=2)

    # ── Events ───────────────────────────────────────────────────────────────

    def handle_event(self, event):
        """Returns 'close' or None. Non-modal-breaking — caller (engine.py)
        should route ALL events here while visible and swallow them."""
        if not self.visible:
            return None

        # Rename fields take priority when focused (layer, then terrain)
        if self._renaming_index is not None:
            if event.type in (pygame.MOUSEBUTTONDOWN, pygame.KEYDOWN):
                was_focused = self._rename_field.focused
                targets_field = (event.type == pygame.MOUSEBUTTONDOWN and
                                 self._rename_field.rect.collidepoint(event.pos))
                if was_focused or targets_field:
                    self._rename_field.handle_event(event)
                    if was_focused and not self._rename_field.focused:
                        self._commit_rename()
                    if self._rename_field.focused:
                        return None
                else:
                    self._commit_rename()

        if self._terrain_renaming is not None:
            if event.type in (pygame.MOUSEBUTTONDOWN, pygame.KEYDOWN):
                was_focused = self._terrain_rename_field.focused
                targets_field = (event.type == pygame.MOUSEBUTTONDOWN and
                                 self._terrain_rename_field.rect.collidepoint(event.pos))
                if was_focused or targets_field:
                    self._terrain_rename_field.handle_event(event)
                    if was_focused and not self._terrain_rename_field.focused:
                        self._commit_terrain_rename()
                    if self._terrain_rename_field.focused:
                        return None
                else:
                    self._commit_terrain_rename()

        # Grid-size fields
        if self._col_field.focused or self._row_field.focused:
            if event.type in (pygame.MOUSEBUTTONDOWN, pygame.KEYDOWN):
                if self._col_field.focused:
                    self._col_field.handle_event(event)
                if self._row_field.focused:
                    self._row_field.handle_event(event)
                if event.type == pygame.KEYDOWN and event.key in (pygame.K_RETURN, pygame.K_TAB):
                    return None
                if event.type == pygame.MOUSEBUTTONDOWN and not (
                        self._col_field.rect.collidepoint(event.pos) or
                        self._row_field.rect.collidepoint(event.pos)):
                    pass  # fall through to normal handling below
                else:
                    return None

        if event.type == pygame.KEYDOWN and event.key == pygame.K_ESCAPE:
            self.close()
            return "close"

        if event.type == pygame.KEYDOWN:
            mods = pygame.key.get_mods()
            ctrl = mods & pygame.KMOD_CTRL
            if ctrl and event.key == pygame.K_z:
                self.undo(); return None
            if ctrl and event.key == pygame.K_y:
                self.redo(); return None
            for i, tool in enumerate(self.TOOLS):
                if event.key == getattr(pygame, f"K_{i+1}", None):
                    self.current_tool = tool
                    return None

        if event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
            mx, my = event.pos
            if not self._rect or not self._rect.collidepoint(mx, my):
                return None

            if self._rects.get("close") and self._rects["close"].collidepoint(mx, my):
                self.close(); return "close"

            for tool, r in self._rects.get("tools", {}).items():
                if r.collidepoint(mx, my):
                    self.current_tool = tool
                    return None

            if self._rects.get("terrain_toggle") and self._rects["terrain_toggle"].collidepoint(mx, my):
                self.terrain_mode = not self.terrain_mode
                self._armed_bitmask = None
                if self.terrain_mode and self.active_terrain is None:
                    self.active_terrain = next(iter(self.tilemap.terrains), None)
                return None

            if self.terrain_mode:
                if self._rects.get("terrain_layer_prev") and \
                   self._rects["terrain_layer_prev"].collidepoint(mx, my):
                    if len(self.tilemap.layers) > 1:
                        self.active_layer = (self.active_layer - 1) % len(self.tilemap.layers)
                    return None
                if self._rects.get("terrain_layer_next") and \
                   self._rects["terrain_layer_next"].collidepoint(mx, my):
                    if len(self.tilemap.layers) > 1:
                        self.active_layer = (self.active_layer + 1) % len(self.tilemap.layers)
                    return None

                if self._rects.get("add_terrain") and self._rects["add_terrain"].collidepoint(mx, my):
                    n = 1
                    while f"Terrain {n}" in self.tilemap.terrains:
                        n += 1
                    name = self.tilemap.add_terrain(f"Terrain {n}")
                    self.active_terrain = name
                    return None

                for name, r in self._rects.get("terrain_del", {}).items():
                    if r.collidepoint(mx, my):
                        self.tilemap.remove_terrain(name)
                        if self.active_terrain == name:
                            self.active_terrain = next(iter(self.tilemap.terrains), None)
                        self._armed_bitmask = None
                        return None
                for name, r in self._rects.get("terrain_rows", {}).items():
                    if r.collidepoint(mx, my):
                        if name == self.active_terrain:
                            self._terrain_renaming = name
                            self._terrain_rename_field.value = name
                            self._terrain_rename_field.cursor_pos = len(name)
                            self._terrain_rename_field.focused = True
                        self.active_terrain = name
                        self._armed_bitmask = None
                        return None

                for mask, r in self._rects.get("rule_cells", {}).items():
                    if r.collidepoint(mx, my):
                        self._armed_bitmask = None if self._armed_bitmask == mask else mask
                        return None
                if self._rects.get("rule_default_cell") and \
                   self._rects["rule_default_cell"].collidepoint(mx, my):
                    self._armed_bitmask = None if self._armed_bitmask == "default" else "default"
                    return None

            if self._rects.get("resize") and self._rects["resize"].collidepoint(mx, my):
                try:
                    c = max(1, int(self._col_field.value))
                    r = max(1, int(self._row_field.value))
                    self.tilemap.resize_grid(c, r)
                except ValueError:
                    pass
                return None

            if self._rects.get("browse") and self._rects["browse"].collidepoint(mx, my):
                path = _open_file_dialog("Select Tileset Image")
                if path:
                    local_path = import_asset(path)
                    from animation import ASSETS
                    ASSETS.load(local_path)
                    self.tilemap.tileset_path = local_path
                    self.tilemap._sheet = None
                    self.tilemap._sheet_loaded_path = None
                return None

            if self._rects.get("add_layer") and self._rects["add_layer"].collidepoint(mx, my):
                idx = self.tilemap.add_layer()
                self.active_layer = idx
                return None

            for i, r in self._rects.get("layer_eye", {}).items():
                if r.collidepoint(mx, my):
                    self.tilemap.layers[i]["visible"] = not self.tilemap.layers[i]["visible"]
                    return None
            for i, r in self._rects.get("layer_del", {}).items():
                if r.collidepoint(mx, my):
                    if self.tilemap.remove_layer(i):
                        if self.active_layer >= len(self.tilemap.layers):
                            self.active_layer = len(self.tilemap.layers) - 1
                    return None
            for i, r in self._rects.get("layer_up", {}).items():
                if r.collidepoint(mx, my):
                    self.tilemap.move_layer(i, 1)
                    if self.active_layer == i: self.active_layer += 1
                    elif self.active_layer == i + 1: self.active_layer -= 1
                    return None
            for i, r in self._rects.get("layer_dn", {}).items():
                if r.collidepoint(mx, my):
                    self.tilemap.move_layer(i, -1)
                    if self.active_layer == i: self.active_layer -= 1
                    elif self.active_layer == i - 1: self.active_layer += 1
                    return None
            for i, r in self._rects.get("layer_dup", {}).items():
                if r.collidepoint(mx, my):
                    new_idx = self.tilemap.duplicate_layer(i)
                    if new_idx is not None:
                        self.active_layer = new_idx
                    return None
            for i, r in self._rects.get("layer_rows", {}).items():
                if r.collidepoint(mx, my):
                    # Double-click-ish: single click on already-active row starts rename
                    if i == self.active_layer:
                        self._renaming_index = i
                        self._rename_field.value = self.tilemap.layers[i]["name"]
                        self._rename_field.cursor_pos = len(self._rename_field.value)
                        self._rename_field.focused = True
                    self.active_layer = i
                    return None

            for i, r in self._rects.get("palette_items", {}).items():
                if r.collidepoint(mx, my):
                    if self._armed_bitmask is not None and self.terrain_mode and self.active_terrain:
                        if self._armed_bitmask == "default":
                            self.tilemap.terrains[self.active_terrain]["default_tile"] = i
                        else:
                            self.tilemap.set_terrain_rule(self.active_terrain, self._armed_bitmask, i)
                        self._armed_bitmask = None
                        # Refresh any already-painted cells of this terrain so
                        # the rule change is visible immediately.
                        self._refresh_all_terrain_tiles(self.active_terrain)
                    else:
                        self.selected_tile = i
                    return None

            canvas_r = self._rects.get("canvas")
            if canvas_r and canvas_r.collidepoint(mx, my):
                col, row = self._cell_at(mx, my, canvas_r)

                if self.terrain_mode:
                    if self.current_tool == "Eyedropper":
                        self.active_terrain = self.tilemap.get_terrain(col, row, layer=self.active_layer)
                        return None
                    elif self.current_tool == "Fill":
                        self._begin_stroke()
                        self._flood_fill_terrain(col, row, self.active_terrain)
                        self._end_stroke()
                        return None
                    elif self.current_tool == "Rect":
                        self._rect_start = (col, row)
                        self._rect_last = (col, row)
                        self._begin_stroke()
                        return None
                    else:  # Brush / Eraser
                        self._painting = True
                        self._begin_stroke()
                        if self.current_tool == "Eraser":
                            self._erase_terrain_cell(col, row)
                        else:
                            self._paint_terrain_cell(col, row)
                        self._last_paint_cell = (col, row)
                        return None

                if self.current_tool == "Eyedropper":
                    tid = self.tilemap._get_local(col, row, layer=self.active_layer)
                    if tid >= 0:
                        self.selected_tile = tid
                    return None
                elif self.current_tool == "Fill":
                    self._begin_stroke()
                    self._flood_fill(col, row, self.selected_tile)
                    self._end_stroke()
                    return None
                elif self.current_tool == "Rect":
                    self._rect_start = (col, row)
                    self._rect_last = (col, row)
                    self._begin_stroke()
                    return None
                else:  # Brush / Eraser
                    self._painting = True
                    self._begin_stroke()
                    tid = -1 if self.current_tool == "Eraser" else self.selected_tile
                    self._paint_cell(col, row, tid)
                    self._last_paint_cell = (col, row)
                    return None

        if event.type == pygame.MOUSEBUTTONDOWN and event.button in (4, 5):
            grid = self._rects.get("palette_grid")
            if grid and grid.collidepoint(event.pos):
                step = getattr(self, "_palette_cell", 40)
                self._palette_scroll = max(0, self._palette_scroll + (-step if event.button == 4 else step))
                return None
            canvas_r = self._rects.get("canvas")
            if canvas_r and canvas_r.collidepoint(event.pos):
                self._zoom_at(event.pos[0], event.pos[1], canvas_r, 1.15 if event.button == 4 else (1/1.15))
                return None

        if event.type == pygame.MOUSEBUTTONDOWN and event.button == 3:
            # Right-click a rule cell to clear it, instead of panning
            if self.terrain_mode and self.active_terrain:
                for mask, r in self._rects.get("rule_cells", {}).items():
                    if r.collidepoint(event.pos):
                        self.tilemap.clear_terrain_rule(self.active_terrain, mask)
                        return None
                if self._rects.get("rule_default_cell") and \
                   self._rects["rule_default_cell"].collidepoint(event.pos):
                    self.tilemap.terrains[self.active_terrain]["default_tile"] = -1
                    return None
            canvas_r = self._rects.get("canvas")
            if canvas_r and canvas_r.collidepoint(event.pos):
                self._panning = True
                self._pan_last = event.pos
                return None

        if event.type == pygame.MOUSEMOTION:
            canvas_r = self._rects.get("canvas")
            if self._panning:
                dx = event.pos[0] - self._pan_last[0]
                dy = event.pos[1] - self._pan_last[1]
                self.cam_x -= dx / self.zoom
                self.cam_y -= dy / self.zoom
                self._pan_last = event.pos
                return None
            if canvas_r and canvas_r.collidepoint(event.pos):
                if self._painting and self.current_tool in ("Brush", "Eraser"):
                    col, row = self._cell_at(event.pos[0], event.pos[1], canvas_r)
                    if (col, row) != self._last_paint_cell:
                        if self.terrain_mode:
                            if self.current_tool == "Eraser":
                                self._erase_terrain_cell(col, row)
                            else:
                                self._paint_terrain_cell(col, row)
                        else:
                            tid = -1 if self.current_tool == "Eraser" else self.selected_tile
                            self._paint_cell(col, row, tid)
                        self._last_paint_cell = (col, row)
                elif self.current_tool == "Rect" and self._rect_start:
                    self._rect_last = self._cell_at(event.pos[0], event.pos[1], canvas_r)
            return None

        if event.type == pygame.MOUSEBUTTONUP:
            if event.button == 3:
                self._panning = False
                return None
            if event.button == 1:
                if self._painting:
                    self._painting = False
                    self._last_paint_cell = None
                    self._end_stroke()
                elif self.current_tool == "Rect" and self._rect_start:
                    canvas_r = self._rects.get("canvas")
                    if canvas_r:
                        col, row = self._cell_at(event.pos[0], event.pos[1], canvas_r)
                        if self.terrain_mode:
                            self._fill_rect_terrain(self._rect_start[0], self._rect_start[1], col, row)
                        else:
                            self._fill_rect(self._rect_start[0], self._rect_start[1], col, row,
                                            self.selected_tile)
                    self._rect_start = None
                    self._rect_last = None
                    self._end_stroke()
            return None

        return None

    def _refresh_all_terrain_tiles(self, terrain_name):
        """Recompute every cell painted with `terrain_name` on the active
        layer — used after a rule table edit so the map updates
        immediately instead of only on the next paint stroke."""
        td = self.tilemap.layers[self.active_layer].get("terrain_data")
        if not td:
            return
        for idx, t in enumerate(td):
            if t == terrain_name:
                col = idx % self.tilemap.columns
                row = idx // self.tilemap.columns
                self.tilemap._refresh_terrain_tile(self.active_layer, col, row)

    def _commit_rename(self):
        if self._renaming_index is not None and self._renaming_index < len(self.tilemap.layers):
            new_name = self._rename_field.value.strip()
            if new_name:
                self.tilemap.layers[self._renaming_index]["name"] = new_name
        self._renaming_index = None
        self._rename_field.focused = False

    def _commit_terrain_rename(self):
        if self._terrain_renaming is not None:
            new_name = self._terrain_rename_field.value.strip()
            if new_name and new_name != self._terrain_renaming:
                if self.tilemap.rename_terrain(self._terrain_renaming, new_name):
                    if self.active_terrain == self._terrain_renaming:
                        self.active_terrain = new_name
        self._terrain_renaming = None
        self._terrain_rename_field.focused = False
