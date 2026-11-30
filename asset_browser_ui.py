"""
asset_browser_ui.py — Asset Library (F4 / the toolbar "Assets" button).

A full-screen modal browsing every kind of reusable content in the
project: Images, Audio, Fonts, Animations, Prefabs, and Scripts — plus a
Favorites tab aggregating starred items across all of them, and a search
box that filters whichever tab is open.

Assigning an item (clicking it) does whatever makes sense for the
current selection, same idea as the old image-only browser: assign an
image_path/bg_image_path, an AudioSource's audio_path, a UI object's
font_name, apply a saved animation clip to a Sprite, instantiate a
prefab into the scene, or insert a saved script snippet into the open
Script Editor (or into the selected object's script, which opens the
editor for it). See open()'s `targets` parameter.
"""

import os
import pygame

from ui import InputField, PANEL_DARK, BORDER, TEXT, TEXT_DIM, TEXT_WHITE, \
    ACCENT, ACCENT_DARK, BTN, BTN_HOVER, SCROLLBAR, _open_file_dialog, \
    _open_folder_dialog, import_asset
from asset_favorites import FavoritesManager
from animation_assets import AnimationAssetManager
from script_library import ScriptLibrary


THUMB = 56
PAD = 6

AUDIO_EXTS = {".wav", ".mp3", ".ogg", ".flac"}
FONT_EXTS = {".ttf", ".otf"}
IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".bmp", ".gif", ".webp"}


class AssetLibraryPanel:
    TABS = ["Images", "Audio", "Fonts", "Animations", "Prefabs", "Scripts", "Favorites"]

    def __init__(self):
        self.visible = False
        self.font = None
        self.small_font = None
        self._rect = None

        self.tab = "Images"
        self._search = InputField((0, 0, 10, 10), "")
        self._rects = {}
        self._scroll = 0

        self.favorites = FavoritesManager()
        self.anim_assets = AnimationAssetManager()
        self.scripts = ScriptLibrary()

        # Injected each time the panel opens
        self._targets = {}          # {"image":(obj,attr), "audio":(comp,attr), "font":(obj,attr), "sprite":obj}
        self._world = None
        self._prefab_manager = None
        self._on_assign = None
        self._on_place_prefab = None
        self._on_insert_script = None

        self._playing_channel = None
        self._playing_path = None

        self._images = []   # cache: [{"path","thumb"}]

    # ── Open / close ─────────────────────────────────────────────────────────

    def open(self, targets=None, world=None, prefab_manager=None,
             on_assign=None, on_place_prefab=None, on_insert_script=None, tab=None):
        self.visible = True
        self._targets = targets or {}
        self._world = world
        self._prefab_manager = prefab_manager
        self._on_assign = on_assign
        self._on_place_prefab = on_place_prefab
        self._on_insert_script = on_insert_script
        if tab:
            self.tab = tab
        self._search.value = ""
        self._scroll = 0
        self._reload_images()

    def close(self):
        self.visible = False
        self._stop_preview()
        self._search.focused = False

    def is_text_editing(self):
        return self.visible and self._search.focused

    def _reload_images(self):
        """Rebuild the image grid from the registry + assets/ on disk.

        Paths are de-duplicated on a normalised key: the registry stores
        ``os.path.normpath`` paths (backslashes on Windows) while the disk
        scan builds them with ``/``, so without this the same file would
        appear twice — once per separator flavour.
        """
        from animation import ASSETS
        existing = {self._image_key(a["path"]): a for a in self._images}

        candidates = list(ASSETS.all_paths())
        # Also pick up any images already sitting in assets/ that haven't
        # been loaded into the registry yet (e.g. dropped in by hand).
        if os.path.isdir("assets"):
            for entry in sorted(os.listdir("assets")):
                ext = os.path.splitext(entry)[1].lower()
                if ext in IMAGE_EXTS:
                    candidates.append(os.path.join("assets", entry))

        images = []
        seen = set()
        for path in candidates:
            key = self._image_key(path)
            if key in seen:
                continue
            seen.add(key)
            display = path.replace("\\", "/")
            asset = existing.get(key)
            if asset is None:
                surf = ASSETS.load(display)
                thumb = None
                if surf:
                    try:
                        thumb = pygame.transform.smoothscale(surf, (THUMB, THUMB))
                    except Exception:
                        pass
                asset = {"path": display, "thumb": thumb}
            else:
                asset["path"] = display
            images.append(asset)
        self._images = images

    @staticmethod
    def _image_key(path):
        """Absolute, separator- and case-insensitive key for an asset path,
        so the same file can't be listed twice (relative vs. absolute, or
        ``/`` vs. ``\\`` on Windows)."""
        return os.path.normcase(os.path.abspath(str(path)))

    def _stop_preview(self):
        if self._playing_channel:
            try:
                self._playing_channel.stop()
            except Exception:
                pass
        self._playing_channel = None
        self._playing_path = None

    # ── File scanning helpers ───────────────────────────────────────────────

    def _list_files(self, exts, subdir=None):
        base = os.path.join("assets", subdir) if subdir else "assets"
        out = []
        if os.path.isdir(base):
            for root, _, files in os.walk(base):
                for fn in files:
                    if os.path.splitext(fn)[1].lower() in exts:
                        out.append(os.path.join(root, fn).replace("\\", "/"))
        return sorted(out)

    def _filtered(self, items):
        q = self._search.value.strip().lower()
        if not q:
            return items
        return [i for i in items if q in os.path.basename(i).lower() or q in str(i).lower()]

    # ── Draw ─────────────────────────────────────────────────────────────────

    def draw(self, surface):
        if not self.visible:
            return
        if not self.font:
            self.font = pygame.font.SysFont("Segoe UI", 12)
            self.small_font = pygame.font.SysFont("Segoe UI", 11)

        sw, sh = surface.get_size()
        pad = 50
        rect = pygame.Rect(pad, pad, sw - pad * 2, sh - pad * 2)
        self._rect = rect
        mx, my = pygame.mouse.get_pos()
        self._rects = {}

        ov = pygame.Surface((sw, sh), pygame.SRCALPHA)
        ov.fill((0, 0, 0, 190))
        surface.blit(ov, (0, 0))
        pygame.draw.rect(surface, (28, 28, 32), rect, border_radius=6)
        pygame.draw.rect(surface, ACCENT, rect, 2, border_radius=6)

        tb = pygame.Rect(rect.x, rect.y, rect.width, 34)
        pygame.draw.rect(surface, (35, 35, 50), tb,
                         border_top_left_radius=6, border_top_right_radius=6)
        tf = self.font.render("  📚 Asset Library", True, TEXT_DIM)
        surface.blit(tf, (rect.x + 8, tb.centery - tf.get_height() // 2))

        close_r = pygame.Rect(rect.right - 30, rect.y + 7, 20, 20)
        pygame.draw.rect(surface, (180, 60, 60) if close_r.collidepoint(mx, my) else (80, 40, 40),
                         close_r, border_radius=3)
        xl = self.font.render("✕", True, TEXT_WHITE)
        surface.blit(xl, (close_r.centerx - xl.get_width() // 2, close_r.centery - xl.get_height() // 2))
        self._rects["close"] = close_r

        # Search box
        search_r = pygame.Rect(rect.right - 220, rect.y + 6, 150, 22)
        self._search.rect = search_r
        self._search.draw(surface, self.small_font)
        self._rects["search"] = search_r
        if not self._search.value and not self._search.focused:
            hint = self.small_font.render("🔍 Search…", True, (100, 100, 110))
            surface.blit(hint, (search_r.x + 4, search_r.centery - hint.get_height() // 2))

        # Import buttons (Images/Audio/Fonts tabs only)
        import_r = None
        folder_r = None
        if self.tab in ("Images", "Audio", "Fonts"):
            folder_r = pygame.Rect(rect.right - 410, rect.y + 6, 86, 22)
            fhov = folder_r.collidepoint(mx, my)
            pygame.draw.rect(surface, (60, 70, 40) if not fhov else (110, 140, 60),
                             folder_r, border_radius=4)
            fl = self.small_font.render("+ Folder", True, (190, 230, 140))
            surface.blit(fl, (folder_r.centerx - fl.get_width() // 2,
                              folder_r.centery - fl.get_height() // 2))
            self._rects["import_folder"] = folder_r

            import_r = pygame.Rect(rect.right - 316, rect.y + 6, 88, 22)
            hov = import_r.collidepoint(mx, my)
            pygame.draw.rect(surface, (30, 90, 30) if not hov else (50, 130, 50), import_r, border_radius=4)
            il = self.small_font.render("+ Import", True, (150, 255, 150))
            surface.blit(il, (import_r.centerx - il.get_width() // 2, import_r.centery - il.get_height() // 2))
            self._rects["import"] = import_r

        # Tabs
        tab_y = tb.bottom + 6
        tx = rect.x + 8
        self._rects["tabs"] = {}
        for t in self.TABS:
            w = self.small_font.size(t)[0] + 18
            tr = pygame.Rect(tx, tab_y, w, 24)
            active = (t == self.tab)
            bg = ACCENT if active else (BTN_HOVER if tr.collidepoint(mx, my) else BTN)
            pygame.draw.rect(surface, bg, tr, border_radius=4)
            tl = self.small_font.render(t, True, TEXT_WHITE if active else TEXT_DIM)
            surface.blit(tl, (tr.centerx - tl.get_width() // 2, tr.centery - tl.get_height() // 2))
            self._rects["tabs"][t] = tr
            tx += w + 4

        body = pygame.Rect(rect.x + 6, tab_y + 30, rect.width - 12, rect.bottom - (tab_y + 30) - 6)
        pygame.draw.rect(surface, PANEL_DARK, body)
        pygame.draw.rect(surface, BORDER, body, 1)

        if self.tab == "Images":
            self._draw_images(surface, body, mx, my)
        elif self.tab == "Audio":
            self._draw_audio(surface, body, mx, my)
        elif self.tab == "Fonts":
            self._draw_fonts(surface, body, mx, my)
        elif self.tab == "Animations":
            self._draw_animations(surface, body, mx, my)
        elif self.tab == "Prefabs":
            self._draw_prefabs(surface, body, mx, my)
        elif self.tab == "Scripts":
            self._draw_scripts(surface, body, mx, my)
        elif self.tab == "Favorites":
            self._draw_favorites(surface, body, mx, my)

    # ── Images tab (grid) ────────────────────────────────────────────────────

    def _draw_images(self, surface, rect, mx, my):
        items = self._filtered([a["path"] for a in self._images])
        by_path = {a["path"]: a for a in self._images}
        cell = THUMB + PAD * 2 + 4
        cell_h = THUMB + PAD * 2 + 20
        cols = max(1, rect.width // cell)
        old_clip = surface.get_clip()
        surface.set_clip(rect)
        self._rects["grid_items"] = {}
        self._rects["grid_stars"] = {}
        for i, path in enumerate(items):
            col, row = i % cols, i // cols
            cx = rect.x + col * cell
            cy = rect.y + row * cell_h - self._scroll
            if cy + cell_h < rect.y or cy > rect.bottom:
                continue
            cell_r = pygame.Rect(cx + 2, cy + 2, cell - 4, cell_h - 4)
            hov = cell_r.collidepoint(mx, my)
            pygame.draw.rect(surface, (46, 46, 58) if hov else (36, 36, 42), cell_r, border_radius=4)
            asset = by_path.get(path)
            if asset and asset.get("thumb"):
                surface.blit(asset["thumb"], (cell_r.x + PAD, cell_r.y + PAD))
            fname = os.path.basename(path)
            if len(fname) > 10:
                fname = fname[:8] + "…"
            nl = self.small_font.render(fname, True, TEXT if hov else TEXT_DIM)
            surface.blit(nl, (cell_r.x + PAD, cell_r.y + THUMB + PAD + 2))
            self._draw_star(surface, cell_r.right - 16, cell_r.y + 4, "image", path)
            self._rects["grid_items"][path] = cell_r
        surface.set_clip(old_clip)
        if not items:
            self._draw_empty_hint(surface, rect, "No images yet — click + Import.")

    # ── Audio tab (list with preview) ───────────────────────────────────────

    def _draw_audio(self, surface, rect, mx, my):
        items = self._filtered(self._list_files(AUDIO_EXTS))
        row_h = 30
        old_clip = surface.get_clip()
        surface.set_clip(rect)
        self._rects["audio_rows"] = {}
        self._rects["audio_play"] = {}
        for i, path in enumerate(items):
            ry = rect.y + i * row_h - self._scroll
            if ry + row_h < rect.y or ry > rect.bottom:
                continue
            row_r = pygame.Rect(rect.x + 4, ry + 2, rect.width - 8, row_h - 4)
            hov = row_r.collidepoint(mx, my)
            pygame.draw.rect(surface, (40, 40, 50) if hov else (32, 32, 38), row_r, border_radius=3)

            playing = (self._playing_path == path)
            play_r = pygame.Rect(row_r.x + 4, row_r.y + 3, 22, row_h - 10)
            pygame.draw.rect(surface, (90, 40, 40) if playing else (30, 80, 40), play_r, border_radius=3)
            sym = self.small_font.render("⏹" if playing else "▶", True, TEXT_WHITE)
            surface.blit(sym, (play_r.centerx - sym.get_width() // 2, play_r.centery - sym.get_height() // 2))
            self._rects["audio_play"][path] = play_r

            nl = self.small_font.render(os.path.basename(path), True, TEXT)
            surface.blit(nl, (play_r.right + 8, row_r.centery - nl.get_height() // 2))
            self._draw_star(surface, row_r.right - 18, row_r.y + 4, "audio", path)
            self._rects["audio_rows"][path] = row_r
        surface.set_clip(old_clip)
        if not items:
            self._draw_empty_hint(surface, rect, "No audio yet — click + Import.")

    # ── Fonts tab (list with live preview) ──────────────────────────────────

    def _draw_fonts(self, surface, rect, mx, my):
        items = self._filtered(self._list_files(FONT_EXTS))
        row_h = 36
        old_clip = surface.get_clip()
        surface.set_clip(rect)
        self._rects["font_rows"] = {}
        for i, path in enumerate(items):
            ry = rect.y + i * row_h - self._scroll
            if ry + row_h < rect.y or ry > rect.bottom:
                continue
            row_r = pygame.Rect(rect.x + 4, ry + 2, rect.width - 8, row_h - 4)
            hov = row_r.collidepoint(mx, my)
            pygame.draw.rect(surface, (40, 40, 50) if hov else (32, 32, 38), row_r, border_radius=3)
            nl = self.small_font.render(os.path.basename(path), True, TEXT_DIM)
            surface.blit(nl, (row_r.x + 6, row_r.y + 3))
            try:
                f = pygame.font.Font(path, 16)
                preview = f.render("The quick brown fox", True, TEXT_WHITE)
                surface.blit(preview, (row_r.x + 6, row_r.y + 16))
            except Exception:
                err = self.small_font.render("(couldn't load preview)", True, (150, 90, 90))
                surface.blit(err, (row_r.x + 6, row_r.y + 16))
            self._draw_star(surface, row_r.right - 18, row_r.y + 4, "font", path)
            self._rects["font_rows"][path] = row_r
        surface.set_clip(old_clip)
        if not items:
            self._draw_empty_hint(surface, rect, "No custom fonts yet — click + Import (.ttf/.otf).")

    # ── Animations tab ───────────────────────────────────────────────────────

    def _draw_animations(self, surface, rect, mx, my):
        items = self._filtered(self.anim_assets.list_clips())
        row_h = 28
        old_clip = surface.get_clip()
        surface.set_clip(rect)
        self._rects["anim_rows"] = {}
        self._rects["anim_apply"] = {}
        self._rects["anim_del"] = {}
        for i, name in enumerate(items):
            ry = rect.y + i * row_h - self._scroll
            if ry + row_h < rect.y or ry > rect.bottom:
                continue
            row_r = pygame.Rect(rect.x + 4, ry + 2, rect.width - 8, row_h - 4)
            pygame.draw.rect(surface, (40, 40, 50) if row_r.collidepoint(mx, my) else (32, 32, 38),
                             row_r, border_radius=3)
            nl = self.small_font.render(f"🎞 {name}", True, TEXT)
            surface.blit(nl, (row_r.x + 6, row_r.centery - nl.get_height() // 2))

            has_target = "sprite" in self._targets
            apply_r = pygame.Rect(row_r.right - 96, row_r.y + 2, 70, row_h - 8)
            apc = (30, 90, 30) if has_target else (40, 40, 40)
            pygame.draw.rect(surface, apc, apply_r, border_radius=3)
            al = self.small_font.render("Apply" if has_target else "Apply*", True,
                                        (150, 255, 150) if has_target else TEXT_DIM)
            surface.blit(al, (apply_r.centerx - al.get_width() // 2, apply_r.centery - al.get_height() // 2))
            self._rects["anim_apply"][name] = apply_r

            del_r = pygame.Rect(row_r.right - 20, row_r.y + 2, 16, row_h - 8)
            pygame.draw.rect(surface, (100, 40, 40), del_r, border_radius=2)
            dl = self.small_font.render("✕", True, (255, 150, 150))
            surface.blit(dl, (del_r.centerx - dl.get_width() // 2, del_r.centery - dl.get_height() // 2))
            self._rects["anim_del"][name] = del_r
            self._draw_star(surface, apply_r.x - 18, row_r.y + 4, "animation", name)
            self._rects["anim_rows"][name] = row_r
        surface.set_clip(old_clip)
        if not items:
            self._draw_empty_hint(surface, rect,
                "No saved animations — save one from the Animation Editor (F3).")
        elif "sprite" not in self._targets:
            hint = self.small_font.render("* Select a Sprite first to enable Apply.", True, TEXT_DIM)
            surface.blit(hint, (rect.x + 4, rect.bottom - 16))

    # ── Prefabs tab ──────────────────────────────────────────────────────────

    def _draw_prefabs(self, surface, rect, mx, my):
        if self._prefab_manager is None:
            self._draw_empty_hint(surface, rect, "Prefab system not available.")
            return
        items = self._filtered(self._prefab_manager.list_prefabs())
        row_h = 28
        old_clip = surface.get_clip()
        surface.set_clip(rect)
        self._rects["prefab_rows"] = {}
        for i, name in enumerate(items):
            ry = rect.y + i * row_h - self._scroll
            if ry + row_h < rect.y or ry > rect.bottom:
                continue
            row_r = pygame.Rect(rect.x + 4, ry + 2, rect.width - 8, row_h - 4)
            pygame.draw.rect(surface, (40, 40, 50) if row_r.collidepoint(mx, my) else (32, 32, 38),
                             row_r, border_radius=3)
            nl = self.small_font.render(f"🧩 {name}", True, TEXT)
            surface.blit(nl, (row_r.x + 6, row_r.centery - nl.get_height() // 2))
            hint = self.small_font.render("click to place", True, TEXT_DIM)
            surface.blit(hint, (row_r.right - hint.get_width() - 8, row_r.centery - hint.get_height() // 2))
            self._draw_star(surface, row_r.right - 90, row_r.y + 4, "prefab", name)
            self._rects["prefab_rows"][name] = row_r
        surface.set_clip(old_clip)
        if not items:
            self._draw_empty_hint(surface, rect, "No prefabs yet — right-click an object → Save as Prefab.")

    # ── Scripts tab ──────────────────────────────────────────────────────────

    def _draw_scripts(self, surface, rect, mx, my):
        items = self._filtered(self.scripts.list_scripts())
        row_h = 28
        old_clip = surface.get_clip()
        surface.set_clip(rect)
        self._rects["script_rows"] = {}
        self._rects["script_insert"] = {}
        self._rects["script_del"] = {}
        for i, name in enumerate(items):
            ry = rect.y + i * row_h - self._scroll
            if ry + row_h < rect.y or ry > rect.bottom:
                continue
            row_r = pygame.Rect(rect.x + 4, ry + 2, rect.width - 8, row_h - 4)
            pygame.draw.rect(surface, (40, 40, 50) if row_r.collidepoint(mx, my) else (32, 32, 38),
                             row_r, border_radius=3)
            nl = self.small_font.render(f"📜 {name}", True, TEXT)
            surface.blit(nl, (row_r.x + 6, row_r.centery - nl.get_height() // 2))

            insert_r = pygame.Rect(row_r.right - 96, row_r.y + 2, 70, row_h - 8)
            pygame.draw.rect(surface, (30, 60, 100), insert_r, border_radius=3)
            il = self.small_font.render("Insert", True, (160, 200, 255))
            surface.blit(il, (insert_r.centerx - il.get_width() // 2, insert_r.centery - il.get_height() // 2))
            self._rects["script_insert"][name] = insert_r

            del_r = pygame.Rect(row_r.right - 20, row_r.y + 2, 16, row_h - 8)
            pygame.draw.rect(surface, (100, 40, 40), del_r, border_radius=2)
            dl = self.small_font.render("✕", True, (255, 150, 150))
            surface.blit(dl, (del_r.centerx - dl.get_width() // 2, del_r.centery - dl.get_height() // 2))
            self._rects["script_del"][name] = del_r
            self._draw_star(surface, insert_r.x - 18, row_r.y + 4, "script", name)
            self._rects["script_rows"][name] = row_r
        surface.set_clip(old_clip)
        if not items:
            self._draw_empty_hint(surface, rect,
                "No saved snippets — use 'Save to Library' in the Script Editor.")

    # ── Favorites tab ────────────────────────────────────────────────────────

    def _draw_favorites(self, surface, rect, mx, my):
        favs = self.favorites.list_favorites()
        q = self._search.value.strip().lower()
        if q:
            favs = [(c, n) for c, n in favs if q in n.lower()]
        row_h = 28
        icons = {"image": "🖼", "audio": "🔊", "font": "🔤", "animation": "🎞",
                 "prefab": "🧩", "script": "📜"}
        old_clip = surface.get_clip()
        surface.set_clip(rect)
        self._rects["fav_rows"] = {}
        for i, (cat, name) in enumerate(favs):
            ry = rect.y + i * row_h - self._scroll
            if ry + row_h < rect.y or ry > rect.bottom:
                continue
            row_r = pygame.Rect(rect.x + 4, ry + 2, rect.width - 8, row_h - 4)
            pygame.draw.rect(surface, (40, 40, 50) if row_r.collidepoint(mx, my) else (32, 32, 38),
                             row_r, border_radius=3)
            icon = icons.get(cat, "★")
            disp = os.path.basename(name) if cat in ("image", "audio", "font") else name
            nl = self.small_font.render(f"{icon} [{cat}] {disp}", True, TEXT)
            surface.blit(nl, (row_r.x + 6, row_r.centery - nl.get_height() // 2))
            self._draw_star(surface, row_r.right - 18, row_r.y + 4, cat, name)
            self._rects["fav_rows"][(cat, name)] = row_r
        surface.set_clip(old_clip)
        if not favs:
            self._draw_empty_hint(surface, rect, "No favorites yet — click ☆ on any asset to star it.")

    # ── Shared drawing helpers ────────────────────────────────────────────────

    def _draw_star(self, surface, x, y, category, name):
        is_fav = self.favorites.is_favorite(category, name)
        r = pygame.Rect(x, y, 16, 16)
        s = self.small_font.render("★" if is_fav else "☆", True,
                                   (255, 210, 80) if is_fav else (110, 110, 120))
        surface.blit(s, (r.x, r.y))
        self._rects.setdefault("stars", {})[(category, name)] = r

    def _draw_empty_hint(self, surface, rect, text):
        hint = self.small_font.render(text, True, TEXT_DIM)
        surface.blit(hint, (rect.x + 8, rect.y + 8))

    # ── Events ───────────────────────────────────────────────────────────────

    def handle_event(self, event):
        if not self.visible:
            return None

        if self._search.focused or (event.type == pygame.MOUSEBUTTONDOWN and
                                     self._rect and self._rects.get("search") and
                                     self._rects["search"].collidepoint(event.pos)):
            if event.type in (pygame.MOUSEBUTTONDOWN, pygame.KEYDOWN):
                self._search.handle_event(event)
                if event.type == pygame.MOUSEBUTTONDOWN and not self._rects["search"].collidepoint(event.pos):
                    pass
                else:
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

            for t, r in self._rects.get("tabs", {}).items():
                if r.collidepoint(mx, my):
                    self.tab = t
                    self._scroll = 0
                    return None

            if self._rects.get("import") and self._rects["import"].collidepoint(mx, my):
                self._do_import()
                return None

            if self._rects.get("import_folder") and self._rects["import_folder"].collidepoint(mx, my):
                return self._do_import_folder()

            for (cat, name), r in self._rects.get("stars", {}).items():
                if r.collidepoint(mx, my):
                    self.favorites.toggle(cat, name)
                    return None

            # Images
            for path, r in self._rects.get("grid_items", {}).items():
                if r.collidepoint(mx, my):
                    self._assign("image", path)
                    return None
            # Audio
            for path, r in self._rects.get("audio_play", {}).items():
                if r.collidepoint(mx, my):
                    self._toggle_preview(path)
                    return None
            for path, r in self._rects.get("audio_rows", {}).items():
                if r.collidepoint(mx, my):
                    self._assign("audio", path)
                    return None
            # Fonts
            for path, r in self._rects.get("font_rows", {}).items():
                if r.collidepoint(mx, my):
                    self._assign("font", path)
                    return None
            # Animations
            for name, r in self._rects.get("anim_apply", {}).items():
                if r.collidepoint(mx, my):
                    self._apply_animation(name)
                    return None
            for name, r in self._rects.get("anim_del", {}).items():
                if r.collidepoint(mx, my):
                    self.anim_assets.delete_clip(name)
                    return None
            # Prefabs
            for name, r in self._rects.get("prefab_rows", {}).items():
                if r.collidepoint(mx, my):
                    if self._on_place_prefab:
                        self._on_place_prefab(name)
                    return None
            # Scripts
            for name, r in self._rects.get("script_insert", {}).items():
                if r.collidepoint(mx, my):
                    text = self.scripts.load_script(name)
                    if text is not None and self._on_insert_script:
                        self._on_insert_script(text)
                    return None
            for name, r in self._rects.get("script_del", {}).items():
                if r.collidepoint(mx, my):
                    self.scripts.delete_script(name)
                    return None
            # Favorites (click = jump to that item's own tab/category)
            for (cat, name), r in self._rects.get("fav_rows", {}).items():
                if r.collidepoint(mx, my):
                    tab_map = {"image": "Images", "audio": "Audio", "font": "Fonts",
                              "animation": "Animations", "prefab": "Prefabs", "script": "Scripts"}
                    self.tab = tab_map.get(cat, self.tab)
                    self._scroll = 0
                    return None

        if event.type == pygame.MOUSEBUTTONDOWN and event.button in (4, 5):
            if self._rect and self._rect.collidepoint(event.pos):
                self._scroll = max(0, self._scroll + (-40 if event.button == 4 else 40))
                return None

        return None

    def _do_import(self):
        if self.tab == "Audio":
            path = _open_file_dialog("Import Audio", filetypes=[
                ("Audio files", "*.wav *.mp3 *.ogg *.flac"), ("All files", "*.*")])
            if path:
                import_asset(path, subdir="audio")
        elif self.tab == "Fonts":
            path = _open_file_dialog("Import Font", filetypes=[
                ("Font files", "*.ttf *.otf"), ("All files", "*.*")])
            if path:
                import_asset(path, subdir="fonts")
        else:
            path = _open_file_dialog("Import Image")
            if path:
                local_path = import_asset(path)
                from animation import ASSETS
                surf = ASSETS.load(local_path)
                if surf:
                    key = self._image_key(local_path)
                    if not any(self._image_key(a["path"]) == key for a in self._images):
                        try:
                            thumb = pygame.transform.smoothscale(surf, (THUMB, THUMB))
                        except Exception:
                            thumb = None
                        self._images.append({
                            "path": local_path.replace("\\", "/"), "thumb": thumb})

    def _do_import_folder(self):
        """Import every file of the current tab's type from a chosen folder
        (recursively). Returns ("imported", n) so the engine can log the
        result, or None if nothing was selected/importable."""
        exts_map = {"Images": IMAGE_EXTS, "Audio": AUDIO_EXTS, "Fonts": FONT_EXTS}
        exts = exts_map.get(self.tab)
        if not exts:
            return None
        folder = _open_folder_dialog(f"Import {self.tab} Folder")
        if not folder or not os.path.isdir(folder):
            return None
        count = 0
        for root, _, files in os.walk(folder):
            for fn in sorted(files):
                if os.path.splitext(fn)[1].lower() not in exts:
                    continue
                import_asset(os.path.join(root, fn))
                count += 1
        self._reload_images()
        return ("imported", count)

    def _assign(self, category, path):
        target = self._targets.get(category)
        if not target:
            return
        obj, attr = target
        setattr(obj, attr, path)
        if self._on_assign:
            self._on_assign(obj, attr, path)

    def _apply_animation(self, name):
        sprite = self._targets.get("sprite")
        if not sprite:
            return
        clip = self.anim_assets.apply_to_sprite(name, sprite)
        if clip and self._on_assign:
            self._on_assign(sprite, "animation", name)

    def _toggle_preview(self, path):
        if self._playing_path == path:
            self._stop_preview()
            return
        self._stop_preview()
        try:
            sound = pygame.mixer.Sound(path)
            self._playing_channel = sound.play()
            self._playing_path = path
        except Exception as e:
            print(f"[AssetLibrary] couldn't preview '{path}': {e}")
