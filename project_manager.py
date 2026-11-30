"""
project_manager.py — Multiple project save/load system

Projects are saved as JSON files in a "projects" folder.
Each project is a separate world.json file with a name.

API:
    pm = ProjectManager()
    pm.save_project("My Game")
    pm.load_project("My Game", world)
    pm.list_projects()          # → ["My Game", "Dino Game", ...]
    pm.delete_project("old")
    pm.rename_project("old", "new")

Scenes vs. games — every saved project is loadable via world.load_scene(),
which is how multi-level games work (menu → level1 → level2 → ...). But
the Launcher's home screen is meant to show one card per PLAYABLE GAME,
not one card per level. So a project can be flagged as a "scene" (a level
belonging to a bigger game, reached via load_scene() rather than played
directly) — flagged projects still load/save/appear in the Studio's own
Project Manager panel exactly as before, they're just hidden from the
Launcher's game list. See mark_as_scene() / is_scene().
"""

import os, json, shutil


PROJECTS_DIR = "projects"
SCENE_FLAGS_FILE = "_scene_flags.json"   # leading "_" keeps it out of list_projects()


class ProjectManager:

    def __init__(self, projects_dir=None):
        self.projects_dir = projects_dir or PROJECTS_DIR
        os.makedirs(self.projects_dir, exist_ok=True)

    def _safe_name(self, name):
        return "".join(c for c in name if c.isalnum() or c in " _-").strip()

    def _path(self, name):
        return os.path.join(self.projects_dir, self._safe_name(name) + ".json")

    def _thumb_path(self, name):
        return os.path.join(self.projects_dir, self._safe_name(name) + ".png")

    def thumbnail_path(self, name):
        """Public path for a project's thumbnail PNG (may not exist yet).
        Exposed so template builders / tools can render cards offline."""
        return self._thumb_path(name)

    # ── Scene flags — "is this a level in a bigger game, not its own game?" ────

    def _flags_path(self):
        return os.path.join(self.projects_dir, SCENE_FLAGS_FILE)

    def _load_scene_flags(self):
        path = self._flags_path()
        if os.path.exists(path):
            try:
                with open(path) as f:
                    return set(json.load(f))
            except Exception:
                return set()
        return set()

    def _save_scene_flags(self, flagged):
        try:
            with open(self._flags_path(), "w") as f:
                json.dump(sorted(flagged), f)
        except Exception:
            pass

    def mark_as_scene(self, name, is_scene=True):
        """Flag/unflag a project as a scene (level) rather than its own
        standalone game — flagged projects are hidden from the Launcher's
        home screen but remain fully loadable via world.load_scene(name)
        or the Studio's own Project Manager panel."""
        flagged = self._load_scene_flags()
        if is_scene:
            flagged.add(name)
        else:
            flagged.discard(name)
        self._save_scene_flags(flagged)

    def is_scene(self, name):
        return name in self._load_scene_flags()

    def save_thumbnail(self, name, surface):
        """Save a pygame.Surface as the project's thumbnail PNG."""
        import pygame
        try:
            pygame.image.save(surface, self._thumb_path(name))
            return True
        except Exception:
            return False

    def load_thumbnail(self, name):
        """Return a pygame.Surface for the project's thumbnail, or None."""
        import pygame
        path = self._thumb_path(name)
        if not os.path.exists(path):
            return None
        try:
            return pygame.image.load(path)
        except Exception:
            return None

    def has_thumbnail(self, name):
        return os.path.exists(self._thumb_path(name))

    def list_projects(self, include_scenes=True):
        """Return sorted list of project names. Pass include_scenes=False
        to get only the ones NOT flagged as a scene/level (this is what
        the Launcher's home screen uses)."""
        names = []
        for f in os.listdir(self.projects_dir):
            if f.endswith(".json") and not f.startswith("_") and ".bak." not in f:
                names.append(f[:-5])
        names = sorted(names)
        if not include_scenes:
            flagged = self._load_scene_flags()
            names = [n for n in names if n not in flagged]
        return names

    def save_project(self, name, world, overwrite=False):
        """Save current world to a named project.

        Existing projects are protected unless the caller explicitly opts
        into overwriting. The editor's Save As dialog confirms first; normal
        quick-save and autosave pass ``overwrite=True`` for their known target.
        """
        path = self._path(name)
        if os.path.exists(path) and not overwrite:
            return None
        return path if world.save(path) else None

    def autosave(self, name, world, max_backups=5):
        """Save `name`, first rotating the existing file into a small set
        of numbered backups (Name.bak.0.json, Name.bak.1.json, ...) so a
        bad edit or a crash never clobbers the last good version. Returns
        the saved path, or None on failure."""
        safe = self._safe_name(name)
        path = self._path(name)

        def _index(f):
            return int(f.split(".bak.")[1][:-len(".json")])

        def _baks():
            return sorted(g for g in os.listdir(self.projects_dir)
                          if g.startswith(safe + ".bak.") and g.endswith(".json"))

        if os.path.exists(path):
            backups = _baks()
            if len(backups) >= max_backups:
                # Shift every backup down one slot (1→0, 2→1, ...) so the
                # newest copy lands in the top slot and the oldest file is
                # dropped entirely — keeps exactly `max_backups` files.
                for f in backups:
                    idx = _index(f)
                    if idx > 0:
                        try:
                            os.replace(os.path.join(self.projects_dir, f),
                                       os.path.join(self.projects_dir,
                                                    f"{safe}.bak.{idx - 1}.json"))
                        except OSError:
                            pass
                backups = _baks()
                for f in backups:
                    if _index(f) >= max_backups:
                        try:
                            os.remove(os.path.join(self.projects_dir, f))
                        except OSError:
                            pass
                backups = _baks()
            slot = min(len(backups), max_backups - 1)
            try:
                shutil.copy2(path, os.path.join(self.projects_dir,
                                                f"{safe}.bak.{slot}.json"))
            except OSError:
                pass       # never let backup failure block the save itself
        return self.save_project(name, world, overwrite=True)

    def load_project(self, name, world):
        """Load a named project into world. Returns True on success."""
        path = self._path(name)
        if not os.path.exists(path):
            return False
        return world.load(path)

    def delete_project(self, name):
        path  = self._path(name)
        thumb = self._thumb_path(name)
        deleted = False
        if os.path.exists(path):
            os.remove(path)
            deleted = True
        if os.path.exists(thumb):
            os.remove(thumb)
        self.mark_as_scene(name, False)   # drop any leftover scene flag
        return deleted

    def rename_project(self, old_name, new_name):
        old = self._path(old_name)
        new = self._path(new_name)
        if os.path.exists(old) and not os.path.exists(new):
            os.rename(old, new)
            old_thumb = self._thumb_path(old_name)
            new_thumb = self._thumb_path(new_name)
            if os.path.exists(old_thumb) and not os.path.exists(new_thumb):
                os.rename(old_thumb, new_thumb)
            if self.is_scene(old_name):
                self.mark_as_scene(old_name, False)
                self.mark_as_scene(new_name, True)
            return True
        return False

    def project_exists(self, name):
        return os.path.exists(self._path(name))


class ProjectManagerPanel:
    """
    Full-screen overlay project manager panel.
    Shows all saved projects, allows save/load/rename/delete.
    """

    def __init__(self, pm):
        self.pm       = pm
        self.visible  = False
        self.font     = None
        self.small    = None
        self._projects    = []
        self._selected    = None
        self._name_input  = ""
        self._name_edited = False
        self._input_focused = False
        self._msg         = ""
        self._msg_color   = (100, 255, 100)
        self._scroll      = 0
        self._on_load     = None   # callback(project_name)
        self._on_save     = None   # callback(project_name)
        self._on_new      = None   # callback(project_name, template_key)
        self._templates   = []     # list of dicts: key/label/desc/color
        self._template_key = None
        self._tmpl_rects  = {}
        self._confirm_action = None
        self._confirm_rects = {}

    def open(self, on_load=None, on_save=None, on_new=None, templates=None):
        self.visible    = True
        self._on_load   = on_load
        self._on_save   = on_save
        self._on_new    = on_new
        self._templates = templates or []
        self._template_key = self._templates[0]["key"] if self._templates else None
        self._projects  = self.pm.list_projects()
        self._selected  = self._projects[0] if self._projects else None
        self._name_input= self._selected or "My Project"
        self._name_edited = False
        self._input_focused = False
        self._msg       = ""
        self._confirm_action = None
        self._confirm_rects = {}

    def close(self):
        self.visible = False
        self._confirm_action = None

    def draw(self, surface):
        if not self.visible: return
        if not self.font:
            self.font  = __import__('pygame').font.SysFont("Segoe UI", 13)
            self.small = __import__('pygame').font.SysFont("Segoe UI", 11)

        import pygame
        sw, sh = surface.get_size()
        pad = 60
        rect = pygame.Rect(pad, pad, sw-pad*2, sh-pad*2)

        # Backdrop
        ov = pygame.Surface((sw,sh), pygame.SRCALPHA)
        ov.fill((0,0,0,200)); surface.blit(ov,(0,0))

        pygame.draw.rect(surface, (22,22,30), rect, border_radius=8)
        pygame.draw.rect(surface, (80,120,200), rect, 2, border_radius=8)

        # Title
        tb = pygame.Rect(rect.x, rect.y, rect.width, 36)
        pygame.draw.rect(surface, (30,30,50), tb,
                         border_top_left_radius=8, border_top_right_radius=8)
        tl = self.font.render("  Project Manager", True, (180,200,255))
        surface.blit(tl, (rect.x+10, tb.centery-tl.get_height()//2))

        mx, my = pygame.mouse.get_pos()

        # Close
        cr = pygame.Rect(rect.right-28, rect.y+8, 20, 20)
        pygame.draw.rect(surface,(180,60,60) if cr.collidepoint(mx,my) else (80,40,40),cr,border_radius=3)
        xl = self.small.render("✕",True,(255,255,255))
        surface.blit(xl,(cr.centerx-xl.get_width()//2,cr.centery-xl.get_height()//2))
        self._close_r = cr

        body = pygame.Rect(rect.x+10, rect.y+46, rect.width-20, rect.height-56)

        # Left: project list
        list_w = int(body.width * 0.45)
        list_r = pygame.Rect(body.x, body.y, list_w, body.height-10)
        pygame.draw.rect(surface,(18,18,26), list_r, border_radius=4)
        pygame.draw.rect(surface,(60,60,90), list_r, 1, border_radius=4)

        # List header
        lh = self.small.render(f"Projects ({len(self._projects)})", True, (120,140,200))
        surface.blit(lh, (list_r.x+6, list_r.y+6))
        pygame.draw.line(surface,(50,50,80),(list_r.x+4,list_r.y+22),(list_r.right-4,list_r.y+22))

        row_h = 28
        surface.set_clip(pygame.Rect(list_r.x, list_r.y+24, list_r.width, list_r.height-24))
        self._item_rects = {}
        for i, name in enumerate(self._projects):
            ry = list_r.y + 26 + i*row_h - self._scroll
            if ry > list_r.bottom: break
            ir = pygame.Rect(list_r.x+2, ry, list_r.width-4, row_h-2)
            sel = (name == self._selected)
            bg  = (50,80,160) if sel else ((50,50,70) if ir.collidepoint(mx,my) else (28,28,38))
            pygame.draw.rect(surface, bg, ir, border_radius=3)
            nl = self.small.render(name, True, (255,255,255) if sel else (200,200,220))
            surface.blit(nl, (ir.x+8, ir.centery-nl.get_height()//2))
            if self.pm.is_scene(name):
                tag = self.small.render("(scene)", True, (140, 180, 140) if sel else (100, 130, 100))
                surface.blit(tag, (ir.x + 8 + nl.get_width() + 6, ir.centery - tag.get_height()//2))
            self._item_rects[name] = ir
        surface.set_clip(None)

        # Scrollbar
        total_h = len(self._projects)*row_h
        vis_h   = list_r.height - 26
        if total_h > vis_h:
            bar_h = max(16,int(vis_h*vis_h/total_h))
            max_s = total_h-vis_h
            bar_y = list_r.y+26+int(self._scroll/max(1,max_s)*(vis_h-bar_h))
            pygame.draw.rect(surface,(80,80,120),(list_r.right-6,bar_y,4,bar_h),border_radius=2)

        # Right: actions
        rx = body.x + list_w + 14
        ry = body.y
        rw = body.right - rx

        # Name input
        nl2 = self.small.render("Project Name:", True, (140,160,220))
        surface.blit(nl2, (rx, ry+4))
        ry += 22
        ni_r = pygame.Rect(rx, ry, rw, 28)
        pygame.draw.rect(surface,(40,40,60) if self._input_focused else (30,30,44),ni_r,border_radius=4)
        pygame.draw.rect(surface,(100,140,220) if self._input_focused else (60,60,90),ni_r,1,border_radius=4)
        disp = self._name_input + ("|" if self._input_focused and (__import__('pygame').time.get_ticks()//500)%2==0 else "")
        ns = self.small.render(disp, True, (255,255,255))
        surface.blit(ns,(ni_r.x+6,ni_r.centery-ns.get_height()//2))
        self._name_input_r = ni_r
        ry += 40

        # ── New-Project template picker ─────────────────────────────────────
        if self._templates:
            th = self.small.render("New Project Template:", True, (150, 190, 230))
            surface.blit(th, (rx, ry))
            ry += 20
            tile_w = (rw - 8) // len(self._templates)
            self._tmpl_rects = {}
            for i, tpl in enumerate(self._templates):
                key = tpl["key"]
                tr = pygame.Rect(rx + i * (tile_w + 4), ry, tile_w, 66)
                sel  = (key == self._template_key)
                hov  = tr.collidepoint(mx, my)
                base = tpl["color"]
                lift = 46 if sel else (18 if hov else 0)
                c = tuple(min(255, ch + lift) for ch in base)
                pygame.draw.rect(surface, c, tr, border_radius=5)
                pygame.draw.rect(surface, (255, 232, 160) if sel else (70, 70, 104),
                                 tr, 2 if sel else 1, border_radius=5)
                label = self.font.render(tpl["label"], True,
                                         (255, 255, 255) if (sel or hov) else (210, 210, 230))
                surface.blit(label, (tr.x + 8, tr.y + 7))
                desc = tpl["desc"]
                if len(desc) > 30:
                    desc = desc[:29] + "…"
                dl = self.small.render(desc, True, (170, 175, 195))
                surface.blit(dl, (tr.x + 8, tr.y + 30))
                self._tmpl_rects[key] = tr
            ry += 74

        # Buttons
        btns = [
            ("✨  New Project",   "new",   (52, 42, 84),  (82, 68, 128)),
            ("💾  Save Project",  "save",   (30,90,30),  (60,140,60)),
            ("📂  Load Project",  "load",   (30,60,100), (50,100,180)),
            ("✏  Rename",         "rename", (70,60,20),  (120,100,30)),
            ("🎬  Toggle Scene Flag", "togglescene", (25,50,70), (40,90,120)),
            ("🗑  Delete",         "delete", (90,25,25),  (160,50,50)),
        ]
        self._btn_rects = {}
        for label, key, bg, hover in btns:
            br = pygame.Rect(rx, ry, rw, 32)
            c  = hover if br.collidepoint(mx,my) else bg
            pygame.draw.rect(surface, c, br, border_radius=5)
            bl = self.font.render(label, True, (220,220,220))
            surface.blit(bl,(br.centerx-bl.get_width()//2,br.centery-bl.get_height()//2))
            self._btn_rects[key] = br
            ry += 38

        # Status message
        if self._msg:
            ml = self.small.render(self._msg, True, self._msg_color)
            surface.blit(ml, (rx, ry+8))

        # An explicit second step prevents Save As / New Project from
        # replacing an existing project when its name is selected by mistake.
        self._confirm_rects = {}
        if self._confirm_action:
            overlay = pygame.Surface((sw, sh), pygame.SRCALPHA)
            overlay.fill((0, 0, 0, 185))
            surface.blit(overlay, (0, 0))
            box = pygame.Rect(0, 0, min(440, sw - 32), 164)
            box.center = (sw // 2, sh // 2)
            pygame.draw.rect(surface, (31, 33, 44), box, border_radius=8)
            pygame.draw.rect(surface, (222, 166, 82), box, 2, border_radius=8)
            name = self._confirm_action[1]
            title = self.font.render("This project already exists", True,
                                     (255, 221, 156))
            surface.blit(title, (box.x + 18, box.y + 18))
            detail_text = f"Replace '{name}' with the current project?"
            if len(detail_text) > 48:
                detail_text = detail_text[:45] + "..."
            detail = self.small.render(detail_text, True, (220, 223, 232))
            surface.blit(detail, (box.x + 18, box.y + 54))
            cancel = pygame.Rect(box.x + 88, box.bottom - 48, 112, 30)
            replace = pygame.Rect(box.right - 200, box.bottom - 48, 112, 30)
            pygame.draw.rect(surface, (60, 65, 80), cancel, border_radius=4)
            pygame.draw.rect(surface, (143, 76, 39), replace, border_radius=4)
            cancel_text = self.small.render("Cancel (Esc)", True, (240, 240, 245))
            replace_text = self.small.render("Overwrite", True, (255, 242, 224))
            surface.blit(cancel_text, (cancel.centerx - cancel_text.get_width() // 2,
                                       cancel.centery - cancel_text.get_height() // 2))
            surface.blit(replace_text, (replace.centerx - replace_text.get_width() // 2,
                                        replace.centery - replace_text.get_height() // 2))
            self._confirm_rects = {"cancel": cancel, "replace": replace}

    def handle_event(self, event):
        """Returns action string or None."""
        if not self.visible: return None
        import pygame

        if self._confirm_action:
            if event.type == pygame.KEYDOWN and event.key == pygame.K_ESCAPE:
                self._confirm_action = None
                self._confirm_rects = {}
                self._msg = "Overwrite cancelled"
                self._msg_color = (190, 200, 220)
                return None
            if event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
                if self._confirm_rects.get("cancel", pygame.Rect(0, 0, 0, 0)).collidepoint(event.pos):
                    self._confirm_action = None
                    self._confirm_rects = {}
                    self._msg = "Overwrite cancelled"
                    self._msg_color = (190, 200, 220)
                    return None
                if self._confirm_rects.get("replace", pygame.Rect(0, 0, 0, 0)).collidepoint(event.pos):
                    action, name, extra = self._confirm_action
                    self._confirm_action = None
                    self._confirm_rects = {}
                    if action == "save":
                        return self._save_now(name)
                    return self._new_now(name, extra)
            return None

        if event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
            mx, my = event.pos

            if hasattr(self,"_close_r") and self._close_r.collidepoint(mx,my):
                self.close(); return "close"

            # Scroll
            if event.button in (4,5):
                pass

            # Name input focus
            if hasattr(self,"_name_input_r"):
                self._input_focused = self._name_input_r.collidepoint(mx,my)

            # Project list click
            for name, ir in getattr(self,"_item_rects",{}).items():
                if ir.collidepoint(mx,my):
                    self._selected  = name
                    self._name_input = name
                    self._name_edited = False
                    return None

            # Template picker click
            for key, tr in getattr(self, "_tmpl_rects", {}).items():
                if tr.collidepoint(mx, my):
                    self._template_key = key
                    return None

            # Action buttons
            for key, br in getattr(self,"_btn_rects",{}).items():
                if br.collidepoint(mx,my):
                    return self._handle_action(key)

        if event.type == pygame.MOUSEBUTTONDOWN:
            if event.button == 4:
                self._scroll = max(0, self._scroll-28)
            if event.button == 5:
                max_s = max(0, len(self._projects)*28 - 200)
                self._scroll = min(max_s, self._scroll+28)

        if event.type == pygame.KEYDOWN:
            if event.key == pygame.K_ESCAPE:
                self.close(); return "close"
            if self._input_focused:
                if event.key == pygame.K_BACKSPACE:
                    self._name_input = self._name_input[:-1]
                    self._name_edited = True
                elif event.key == pygame.K_RETURN:
                    self._input_focused = False
                elif event.unicode and event.unicode.isprintable():
                    self._name_input += event.unicode
                    self._name_edited = True

        return None

    def _handle_action(self, key):
        if key == "togglescene":
            if self._selected:
                cur = self.pm.is_scene(self._selected)
                self.pm.mark_as_scene(self._selected, not cur)
                state = "hidden from Launcher (now a scene)" if not cur else "visible in Launcher (now a game)"
                self._msg = f"{self._selected}: {state}"
                self._msg_color = (140, 190, 255)
            else:
                self._msg = "No project selected"; self._msg_color = (255,150,100)
            return None

        name = self._name_input.strip()
        if not name:
            self._msg = "Please enter a project name"; self._msg_color=(255,150,100); return None

        if key == "new":
            # The name field initially mirrors the selected project for quick
            # saves. Treat that untouched default as a request for a new,
            # unused name instead of prompting to replace the selection.
            if not self._name_edited and self.pm.project_exists(name):
                name = self._next_available_name()
                self._name_input = name
                self._msg = f"Using new project name: {name}"
                self._msg_color = (150, 210, 255)
            if self.pm.project_exists(name):
                self._confirm_action = ("new", name, self._template_key)
                self._msg = "Project exists. Confirm before replacing it."
                self._msg_color = (255, 205, 110)
                return None
            return self._new_now(name, self._template_key)

        if key == "save":
            if self.pm.project_exists(name):
                self._confirm_action = ("save", name, None)
                self._msg = "Project exists. Confirm before replacing it."
                self._msg_color = (255, 205, 110)
                return None
            return self._save_now(name)

        if key == "load":
            if self._selected and self.pm.project_exists(self._selected):
                if self._on_load:
                    self._on_load(self._selected)
                self._msg = f"Loaded: {self._selected}"; self._msg_color=(100,200,255)
                return "loaded"
            self._msg = "No project selected"; self._msg_color=(255,150,100)

        if key == "rename":
            if self._selected and self.pm.project_exists(self._selected):
                if self.pm.rename_project(self._selected, name):
                    self._projects = self.pm.list_projects()
                    self._selected = name
                    self._name_input = name
                    self._name_edited = False
                    self._msg = f"Renamed to: {name}"; self._msg_color=(100,255,100)
                else:
                    self._msg = "Rename failed"; self._msg_color=(255,150,100)

        if key == "delete":
            if self._selected:
                self.pm.delete_project(self._selected)
                self._projects = self.pm.list_projects()
                self._selected = self._projects[0] if self._projects else None
                self._name_input = self._selected or ""
                self._name_edited = False
                self._msg = "Deleted"; self._msg_color=(255,180,100)
                return "deleted"

        return None

    def _next_available_name(self, base="My Project"):
        name = base
        suffix = 2
        while self.pm.project_exists(name):
            name = f"{base} {suffix}"
            suffix += 1
        return name

    def _save_now(self, name):
        if not self._on_save:
            self._msg = "No save handler"; self._msg_color = (255, 150, 100)
            return None
        result = self._on_save(name)
        if result is False:
            self._msg = f"Save failed: {name}"; self._msg_color = (255, 150, 100)
            return None
        self._projects = self.pm.list_projects()
        self._selected = name
        self._name_input = name
        self._name_edited = False
        self._msg = f"Saved: {name}"; self._msg_color = (100, 255, 100)
        return "saved"

    def _new_now(self, name, template_key):
        if not self._on_new:
            self._msg = "No create handler"; self._msg_color = (255, 150, 100)
            return None
        label = next((t["label"] for t in self._templates
                      if t["key"] == template_key), "Blank")
        result = self._on_new(name, template_key)
        if result is False:
            self._msg = f"Create failed: {name}"; self._msg_color = (255, 150, 100)
            return None
        self._projects = self.pm.list_projects()
        self._selected = name
        self._name_input = name
        self._name_edited = False
        self._msg = f"Created '{name}' from {label}"; self._msg_color = (150, 210, 255)
        return "created"
