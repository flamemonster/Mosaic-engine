"""
launcher.py — Standalone game launcher (like the Roblox app / Steam library)

Run this file directly to open a home screen listing every project you've
saved from the Studio (engine.py). Click a project to play it — fullscreen,
no editor UI, exactly like pressing ▶ Play in the Studio.

Controls while playing:
    ESC          — return to the launcher
    (everything else is handled by the game's own scripts/UI)

This file is completely separate from engine.py (the Studio/editor).
You build games in engine.py, then play them here.
"""

import os
import sys
import time
import pygame

from world import World
from renderer import Renderer
from physics import PhysicsEngine
from scripting import ScriptRunner
from tween import TweenManager
from timers import TimerManager
from save_data import SaveData
from project_manager import ProjectManager
from game_config import GAME_WIDTH, GAME_HEIGHT, GAME_RENDER_SCALE
from avatar import load_avatar, render_avatar


# ─── Colors (matches Studio dark theme) ───────────────────────────────────────

BG          = (18, 18, 24)
CARD        = (30, 30, 40)
CARD_HOVER  = (42, 42, 58)
CARD_BORDER = (55, 55, 75)
ACCENT      = (0, 120, 212)
TEXT        = (220, 220, 230)
TEXT_DIM    = (130, 130, 150)
TEXT_WHITE  = (255, 255, 255)
DANGER      = (200, 70, 70)


class GameCard:
    """A clickable card representing one saved project."""

    def __init__(self, name, rect, projects_dir=None):
        self.name = name
        self.rect = pygame.Rect(rect)
        self.hovered = False
        self.projects_dir = projects_dir
        self.meta = self._load_meta()
        self.thumbnail = self._load_thumbnail()

    def _load_thumbnail(self):
        """Load the saved screenshot PNG for this project, if one exists."""
        from project_manager import ProjectManager
        pm = ProjectManager(self.projects_dir)
        surf = pm.load_thumbnail(self.name)
        if surf is not None:
            try:
                surf = surf.convert()
            except Exception:
                pass  # dummy video driver / no display — keep unconverted
        return surf

    def _load_meta(self):
        """Peek at the project file for object count / size, without loading it fully."""
        from project_manager import ProjectManager
        pm = ProjectManager(self.projects_dir)
        path = pm._path(self.name)
        meta = {"objects": 0, "size_kb": 0, "modified": ""}
        try:
            if os.path.exists(path):
                meta["size_kb"] = os.path.getsize(path) // 1024
                mtime = os.path.getmtime(path)
                meta["modified"] = time.strftime("%b %d, %Y", time.localtime(mtime))
                import json
                with open(path) as f:
                    data = json.load(f)
                if isinstance(data, list):
                    meta["objects"] = len(data)
                elif isinstance(data, dict):
                    meta["objects"] = len(data.get("objects", []))
        except Exception:
            pass
        return meta

    def draw(self, surface, font, small_font):
        bg = CARD_HOVER if self.hovered else CARD
        pygame.draw.rect(surface, bg, self.rect, border_radius=10)
        pygame.draw.rect(surface, ACCENT if self.hovered else CARD_BORDER,
                         self.rect, 2, border_radius=10)

        # Thumbnail area — real screenshot if one was saved, else gradient placeholder
        thumb_h = int(self.rect.height * 0.6)
        thumb_r = pygame.Rect(self.rect.x+8, self.rect.y+8, self.rect.width-16, thumb_h)

        if self.thumbnail is not None:
            scaled = pygame.transform.smoothscale(self.thumbnail, (thumb_r.width, thumb_r.height))
            old_clip = surface.get_clip()
            surface.set_clip(thumb_r)
            surface.blit(scaled, thumb_r.topleft)
            surface.set_clip(old_clip)
            pygame.draw.rect(surface, CARD_BORDER, thumb_r, 1, border_radius=6)
        else:
            seed = sum(ord(c) for c in self.name) % 360
            import colorsys
            r,g,b = colorsys.hsv_to_rgb(seed/360, 0.45, 0.35)
            pygame.draw.rect(surface, (int(r*255),int(g*255),int(b*255)), thumb_r, border_radius=6)
            letter = font.render(self.name[0].upper() if self.name else "?", True, (255,255,255,120))
            surface.blit(letter, (thumb_r.centerx-letter.get_width()//2,
                                   thumb_r.centery-letter.get_height()//2))

        # Title
        title_y = thumb_r.bottom + 8
        title = font.render(self.name, True, TEXT_WHITE)
        # Truncate if too long
        max_w = self.rect.width - 16
        if title.get_width() > max_w:
            t = self.name
            while font.size(t+"…")[0] > max_w and len(t) > 1:
                t = t[:-1]
            title = font.render(t+"…", True, TEXT_WHITE)
        surface.blit(title, (self.rect.x+8, title_y))

        # Meta info
        meta_y = title_y + title.get_height() + 4
        meta_str = f"{self.meta['objects']} objects · {self.meta['size_kb']} KB"
        ml = small_font.render(meta_str, True, TEXT_DIM)
        surface.blit(ml, (self.rect.x+8, meta_y))

        if self.meta['modified']:
            dl = small_font.render(self.meta['modified'], True, TEXT_DIM)
            surface.blit(dl, (self.rect.x+8, meta_y + ml.get_height() + 2))

        # Play overlay icon on hover
        if self.hovered:
            cx, cy = thumb_r.center
            pygame.draw.circle(surface, (255,255,255), (cx,cy), 22)
            pygame.draw.circle(surface, ACCENT, (cx,cy), 22, 2)
            pts = [(cx-7,cy-11),(cx-7,cy+11),(cx+11,cy)]
            pygame.draw.polygon(surface, ACCENT, pts)


class Launcher:
    """The home-screen project browser."""

    CARD_W, CARD_H = 200, 190
    GAP = 16

    def __init__(self, screen):
        self.screen = screen
        self.pm = ProjectManager()
        self.font       = pygame.font.SysFont("Segoe UI", 16, bold=True)
        self.small_font = pygame.font.SysFont("Segoe UI", 12)
        self.title_font = pygame.font.SysFont("Segoe UI", 26, bold=True)
        self.cards = []
        self._delete_target = None   # card pending delete confirmation
        self._scroll = 0               # launcher home-screen scroll offset
        from avatar_ui import AvatarEditor
        self.avatar_profile = load_avatar()
        self.avatar_editor = AvatarEditor(self.avatar_profile)
        self.avatar_button = pygame.Rect(0, 28, 150, 38)
        self.avatar_preview = pygame.Rect(0, 16, 180, 70)
        self.refresh()

    def refresh(self):
        sw, sh = self.screen.get_size()
        names = self.pm.list_projects(include_scenes=False)  # hide levels/scenes, only show top-level games
        self.cards = []
        margin = 40
        cols = max(1, (sw - margin*2 + self.GAP) // (self.CARD_W + self.GAP))
        for i, name in enumerate(names):
            col = i % cols
            row = i // cols
            x = margin + col * (self.CARD_W + self.GAP)
            y = 120 + row * (self.CARD_H + self.GAP)
            self.cards.append(GameCard(name, (x, y, self.CARD_W, self.CARD_H),
                                       projects_dir=self.pm.projects_dir))

    def draw(self):
        self.screen.fill(BG)
        sw, sh = self.screen.get_size()

        # Header
        title = self.title_font.render("My Games", True, TEXT_WHITE)
        self.screen.blit(title, (40, 30))
        sub = self.small_font.render(
            f"{len(self.cards)} saved project(s)  ·  click to play  ·  Esc to quit",
            True, TEXT_DIM)
        self.screen.blit(sub, (40, 68))

        # ── Player card: a live preview of the avatar used by games ─────────
        self.avatar_preview.topleft = (sw - 400, 16)
        pygame.draw.rect(self.screen, CARD, self.avatar_preview, border_radius=8)
        pygame.draw.rect(self.screen, CARD_BORDER, self.avatar_preview, 1, border_radius=8)
        preview_rect = pygame.Rect(self.avatar_preview.x + 10,
                                   self.avatar_preview.y + 6, 46, 58)
        render_avatar(self.screen, self.avatar_profile, preview_rect,
                      direction="front")
        name_label = self.font.render(self.avatar_profile.name or "Player",
                                      True, TEXT_WHITE)
        self.screen.blit(name_label, (preview_rect.right + 10,
                                      self.avatar_preview.y + 16))
        hint = self.small_font.render("Your avatar", True, TEXT_DIM)
        self.screen.blit(hint, (preview_rect.right + 10,
                                self.avatar_preview.y + 40))

        self.avatar_button.topleft = (sw - 190, 30)
        pygame.draw.rect(self.screen, (38, 48, 66), self.avatar_button, border_radius=7)
        pygame.draw.rect(self.screen, ACCENT, self.avatar_button, 1, border_radius=7)
        avatar_label = self.small_font.render("Customize Avatar", True, TEXT_WHITE)
        self.screen.blit(avatar_label, (self.avatar_button.centerx - avatar_label.get_width() // 2,
                                        self.avatar_button.centery - avatar_label.get_height() // 2))

        pygame.draw.line(self.screen, CARD_BORDER, (40, 96), (sw-40, 96))

        if not self.cards:
            empty = self.font.render(
                "No saved projects yet — build one in the Studio (engine.py) first!",
                True, TEXT_DIM)
            self.screen.blit(empty, (sw//2 - empty.get_width()//2, sh//2 - 10))
            self.avatar_editor.draw(self.screen)
            return

        # Scrollable project list.
        self._list_rect = pygame.Rect(40, 96, max(0, sw - 80), max(0, sh - 136))
        content_bottom = 120 + len(self.cards) * (self.CARD_H + self.GAP) - self.GAP
        self._max_scroll = max(0, int(content_bottom - self._list_rect.height))
        self._scroll = min(self._scroll, self._max_scroll)
        self.screen.set_clip(self._list_rect)
        for card in self.cards:
            card.rect.y -= self._scroll
            card.draw(self.screen, self.font, self.small_font)
            card.rect.y += self._scroll
        self.screen.set_clip(None)
        # Scrollbar.
        if len(self.cards) * self.CARD_H > self._list_rect.height - 40:
            bar_h = max(16, int((self._list_rect.height - 40) * self.CARD_H /
                                 max(1, len(self.cards) * self.CARD_H)))
            max_s = max(0, len(self.cards) * self.CARD_H - (self._list_rect.height - 40))
            bar_y = self._list_rect.y + 40 + int(self._scroll / max(1, max_s) *
                                                    (self._list_rect.height - 40 - bar_h))
            pygame.draw.rect(self.screen, CARD_BORDER, (self._list_rect.right - 6, bar_y, 4, bar_h), border_radius=2)

        # Delete confirmation overlay
        if self._delete_target:
            self._draw_delete_confirm()

        # Avatar editor is always topmost.
        self.avatar_editor.draw(self.screen)

    def _draw_delete_confirm(self):
        sw, sh = self.screen.get_size()
        ov = pygame.Surface((sw, sh), pygame.SRCALPHA)
        ov.fill((0,0,0,180))
        self.screen.blit(ov, (0,0))

        box = pygame.Rect(sw//2-180, sh//2-70, 360, 140)
        pygame.draw.rect(self.screen, CARD, box, border_radius=8)
        pygame.draw.rect(self.screen, DANGER, box, 2, border_radius=8)

        msg = self.font.render(f"Delete '{self._delete_target}'?", True, TEXT_WHITE)
        self.screen.blit(msg, (box.centerx-msg.get_width()//2, box.y+16))

        warn = self.small_font.render("This cannot be undone.", True, TEXT_DIM)
        self.screen.blit(warn, (box.centerx-warn.get_width()//2, box.y+44))

        yes_r = pygame.Rect(box.x+20, box.bottom-44, 140, 32)
        no_r  = pygame.Rect(box.right-160, box.bottom-44, 140, 32)
        mx,my = pygame.mouse.get_pos()
        pygame.draw.rect(self.screen, (160,40,40) if yes_r.collidepoint(mx,my) else DANGER,
                         yes_r, border_radius=5)
        pygame.draw.rect(self.screen, (60,60,80) if not no_r.collidepoint(mx,my) else (80,80,110),
                         no_r, border_radius=5)
        yl = self.small_font.render("Delete", True, (255,255,255))
        nl = self.small_font.render("Cancel", True, (255,255,255))
        self.screen.blit(yl,(yes_r.centerx-yl.get_width()//2, yes_r.centery-yl.get_height()//2))
        self.screen.blit(nl,(no_r.centerx-nl.get_width()//2, no_r.centery-nl.get_height()//2))
        self._yes_r, self._no_r = yes_r, no_r

    def handle_event(self, event):
        """Returns project name to play, or None."""
        if event.type == pygame.MOUSEWHEEL or (
                event.type == pygame.MOUSEBUTTONDOWN and event.button in (4, 5)):
            # Launcher home-screen scrolling (wheel or scroll buttons).
            if event.type == pygame.MOUSEWHEEL:
                step = -40 if event.y < 0 else 40
            elif event.button == 4:
                step = -40
            else:
                step = 40
            content_bottom = 120 + len(self.cards) * (self.CARD_H + self.GAP) - self.GAP
            max_scroll = max(0, int(content_bottom - self._list_rect.height))
            self._scroll = max(0, min(max_scroll, self._scroll + step))
            return None
        if self.avatar_editor.visible:
            self.avatar_editor.handle_event(event)
            if not self.avatar_editor.visible:
                # Closed (Save or Escape) — pick up the saved look so the
                # home-screen preview always reflects what games will use.
                self.avatar_profile = load_avatar()
            return None
        if self._delete_target:
            if event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
                mx, my = event.pos
                if self._yes_r.collidepoint(mx, my):
                    self.pm.delete_project(self._delete_target)
                    self._delete_target = None
                    self.refresh()
                elif self._no_r.collidepoint(mx, my):
                    self._delete_target = None
            return None

        if event.type == pygame.MOUSEMOTION:
            mx, my = event.pos
            for card in self.cards:
                card.hovered = pygame.Rect(card.rect.x, card.rect.y - self._scroll,
                                          card.rect.width, card.rect.height).collidepoint(mx, my)

        if event.type == pygame.MOUSEBUTTONDOWN:
            mx, my = event.pos
            if event.button == 1:
                if (self.avatar_button.collidepoint(mx, my)
                        or self.avatar_preview.collidepoint(mx, my)):
                    self.avatar_editor.open(profile=self.avatar_profile)
                    return None
                for card in self.cards:
                    if pygame.Rect(card.rect.x, card.rect.y - self._scroll,
                                   card.rect.width, card.rect.height).collidepoint(mx, my):
                        return card.name
            elif event.button == 3:   # right-click → delete
                for card in self.cards:
                    if pygame.Rect(card.rect.x, card.rect.y - self._scroll,
                                   card.rect.width, card.rect.height).collidepoint(mx, my):
                        self._delete_target = card.name
        return None


class Player:
    """
    Runs one game project with no editor chrome — full game viewport,
    scripts/physics/tweens all running, exactly like pressing ▶ Play.
    """

    def __init__(self, screen):
        self.screen   = screen
        self.world    = World()
        self.renderer = Renderer()
        # A standalone game is always "in play", so avatar name tags show.
        self.renderer.show_avatar_names = True
        self.physics  = PhysicsEngine()
        self.scripts  = ScriptRunner(self._log)
        self.tweens   = TweenManager()
        self.timers   = TimerManager()
        self.timers._log = self._log
        self.save_data = SaveData()
        # Input Action Manager — same input_actions.json the Studio edits
        # (F10), so rebindable actions work identically in a standalone
        # build. Loaded once; if the file doesn't exist yet, scripts using
        # input.action(...) just quietly see nothing bound.
        from input_actions import InputActionMap
        self.input_actions = InputActionMap()
        self.input_actions.load()
        self.scripts.input.set_action_map(self.input_actions)
        self.running  = False
        self._world_mouse_down_target = None
        self._project_name = None
        self.quit_to_launcher = False
        self._scene_switch_pending = False

        # Fixed-size game canvas — must match the Studio's canvas exactly
        # (see game_config.py) so positions line up between editing and
        # playing, regardless of this window's actual size.
        self.CANVAS_RECT  = pygame.Rect(0, 0, GAME_WIDTH, GAME_HEIGHT)
        self._render_scale = GAME_RENDER_SCALE
        self.game_surface = pygame.Surface((GAME_WIDTH * self._render_scale,
                                            GAME_HEIGHT * self._render_scale),
                                           flags=pygame.SRCALPHA)
        self._render_canvas_rect = pygame.Rect(0, 0, GAME_WIDTH * self._render_scale,
                                               GAME_HEIGHT * self._render_scale)

    def _log(self, msg, level="info", jump_target=None):
        print(f"[{level}] {msg}")

    def load(self, project_name, pm=None):
        pm = pm or ProjectManager()
        ok = pm.load_project(project_name, self.world)
        if not ok:
            return False
        self._project_name = project_name
        self._start()
        return True

    def _compute_letterbox_rect(self):
        """Return (dest_rect, scale) — where the fixed canvas should be
        drawn within the actual (resizable) window, preserving aspect
        ratio, with letterbox bars filling any leftover space."""
        sw, sh = self.screen.get_size()
        scale = min(sw / GAME_WIDTH, sh / GAME_HEIGHT)
        dw, dh = max(1, int(GAME_WIDTH * scale)), max(1, int(GAME_HEIGHT * scale))
        dx = (sw - dw) // 2
        dy = (sh - dh) // 2
        return pygame.Rect(dx, dy, dw, dh), scale

    def _screen_to_canvas_pos(self, mx, my):
        """Convert a real window mouse position into canvas-space (x, y).
        Returns None if outside the letterboxed canvas area."""
        dest_rect, scale = self._compute_letterbox_rect()
        if not dest_rect.collidepoint(mx, my) or scale <= 0:
            return None
        return (mx - dest_rect.x) / scale, (my - dest_rect.y) / scale

    def _start(self):
        import builtins as _bt
        # The scene owns its gravity: a top-down project saves 0 here, so the
        # player and monsters slide along walls instead of sinking. It has to
        # be applied on every start because the PhysicsEngine keeps its own
        # 800.0 default across a restart.
        self.physics.set_gravity(getattr(self.world, "gravity_x", 0.0),
                                 getattr(self.world, "gravity", 800.0))
        # Pick up any avatar customization saved after this Player was built,
        # and start the session facing the camera.
        from avatar import load_avatar
        self.renderer.avatar_profile = load_avatar()
        self.renderer.reset_avatar_state()
        self.physics.start()
        self.tweens.start()
        self.timers.start()
        from game_state import GameState
        self.game_state = GameState()
        from time_tracker import TimeTracker
        self.time_tracker = TimeTracker()
        from audio import AudioManager
        self.audio_mgr = AudioManager()
        from networking import NetworkManager
        self.network_mgr = NetworkManager(log_fn=self._log)
        self.network_mgr.bind(self.world, self.scripts)
        _bt._engine_physics = self.physics
        _bt._engine_tweens  = self.tweens
        _bt._engine_timers  = self.timers
        _bt._engine_save    = self.save_data
        _bt._engine_game    = self.game_state
        _bt._engine_world   = self.world
        _bt._engine_scripts = self.scripts
        _bt._engine_time    = self.time_tracker
        _bt._engine_audio   = self.audio_mgr
        _bt._engine_network = self.network_mgr
        _bt._engine_restart_request = False
        _bt._engine_quit_request    = False
        _bt._engine_scene_switch_request = None
        self._scene_switch_pending = False
        self.world.input_locked = False

        for obj in self.world.objects:
            try:
                obj.velocity_x = 0.0
                obj.velocity_y = 0.0
            except AttributeError:
                pass

        for obj in self.world.objects:
            for comp in getattr(obj, "components", []):
                if comp.comp_type == "Spawner":
                    comp.reset()
                if comp.comp_type == "Particles":
                    comp.reset()

        self.scripts.start(self.world)

        for obj in self.world.objects:
            for comp in getattr(obj, "components", []):
                if comp.comp_type == "AudioSource" and comp.enabled and comp.play_on_start:
                    comp.play()
                if comp.comp_type == "PhysicsBody" and comp.enabled:
                    obj.physics_enabled = True

        for obj in self.world.ui_objects_only():
            if hasattr(obj, "reset_state"):
                obj.reset_state()

        self.running = True

    def stop(self):
        import builtins as _bt
        self.running = False
        self.physics.stop()
        self.tweens.stop()
        self.timers.stop()
        self.scripts.stop()
        if getattr(self, "audio_mgr", None):
            self.audio_mgr.reset()
        if getattr(self, "network_mgr", None):
            self.network_mgr.reset()
        _bt._engine_physics = None
        _bt._engine_tweens  = None
        _bt._engine_timers  = None
        _bt._engine_save    = None
        _bt._engine_game    = None
        _bt._engine_world   = None
        _bt._engine_scripts = None
        _bt._engine_time    = None
        _bt._engine_audio   = None
        _bt._engine_network = None
        _bt._engine_restart_request = False
        _bt._engine_quit_request    = False

    def update(self, dt):
        if not self.running:
            return
        # Feed the mouse's canvas-space and world-space position to
        # scripts before they run this frame — see engine.py's _update
        # for the same wiring in the Studio.
        mx, my = pygame.mouse.get_pos()
        canvas_pos = self._screen_to_canvas_pos(mx, my)
        world_pos = None
        if canvas_pos is not None:
            world_pos = self.renderer.screen_to_world(canvas_pos[0], canvas_pos[1], self.CANVAS_RECT)
        self.scripts.input.set_mouse_transform(canvas_pos, world_pos)
        if getattr(self, "network_mgr", None):
            self.network_mgr.update(dt)
        scaled_dt = self.time_tracker.tick(dt)
        self.scripts.update(scaled_dt)
        self.tweens.update(scaled_dt)
        self.timers.update(scaled_dt)
        self.physics.update(self.world, scaled_dt, self.scripts)
        self._update_camera(scaled_dt)
        fx = getattr(self.world, "screen_fx", None)
        if fx is not None:
            fx.update(scaled_dt)
        self._check_scene_switch()
        self._check_restart_quit()

    def _check_restart_quit(self):
        import builtins as _bt
        if getattr(_bt, "_engine_quit_request", False):
            _bt._engine_quit_request = False
            self.quit_to_launcher = True
            return
        if getattr(_bt, "_engine_restart_request", False):
            _bt._engine_restart_request = False
            if self._project_name:
                pm = ProjectManager()
                self.stop()
                self.load(self._project_name, pm=pm)

    def _check_scene_switch(self):
        """Mirrors Engine._check_scene_switch — supports world.load_scene(
        name, loading_time) showing a loading screen before switching."""
        import builtins as _bt
        if not getattr(self, "_scene_switch_pending", False):
            name = getattr(_bt, "_engine_scene_switch_request", None)
            if not name:
                return
            _bt._engine_scene_switch_request = None
            delay = getattr(_bt, "_engine_scene_switch_delay", 0.0) or 0.0
            if delay <= 0:
                self._do_switch_scene(name)
                return
            self._scene_switch_pending = True
            self._scene_switch_timer   = 0.0
            self._scene_switch_delay   = delay
            self._scene_switch_target  = name
            return
        self._scene_switch_timer += 1/60
        if self._scene_switch_timer >= self._scene_switch_delay:
            self._scene_switch_pending = False
            self._do_switch_scene(self._scene_switch_target)

    def _draw_loading_overlay(self):
        surf = self.game_surface
        surf.fill(self.world.loading_screen_bg)
        font = pygame.font.SysFont("Segoe UI", 28 * self._render_scale, bold=True)
        label = font.render(self.world.loading_screen_text, True, (255, 255, 255))
        cx, cy = surf.get_width() // 2, surf.get_height() // 2
        surf.blit(label, (cx - label.get_width() // 2, cy - label.get_height() // 2 - 20))
        dur = max(0.01, getattr(self, "_scene_switch_delay", 1.0))
        prog = min(1.0, getattr(self, "_scene_switch_timer", 0.0) / dur)
        bar_w, bar_h = 300 * self._render_scale, 8 * self._render_scale
        bx, by = cx - bar_w // 2, cy + 20
        pygame.draw.rect(surf, (50, 50, 60), (bx, by, bar_w, bar_h), border_radius=4)
        pygame.draw.rect(surf, (0, 150, 255), (bx, by, int(bar_w * prog), bar_h), border_radius=4)

    def _draw_letterbox(self, surf):
        if not self.world.letterbox_enabled:
            return
        h = surf.get_height()
        bar_h = max(1, int(h * self.world.letterbox_ratio))
        pygame.draw.rect(surf, (0, 0, 0), (0, 0, surf.get_width(), bar_h))
        pygame.draw.rect(surf, (0, 0, 0), (0, h - bar_h, surf.get_width(), bar_h))

    def _do_switch_scene(self, name):
        import builtins as _bt
        pm = ProjectManager()
        ok = pm.load_project(name, self.world)
        if not ok:
            self._log(f"Scene '{name}' not found", "error")
            return

        fx = getattr(self.world, "screen_fx", None)
        if fx is not None:
            fx.clear()

        self.physics.set_gravity(getattr(self.world, "gravity_x", 0.0),
                                 getattr(self.world, "gravity", 800.0))
        self.physics.stop();  self.physics.start()
        self.tweens.stop();   self.tweens.start()
        self.timers.stop();   self.timers.start()

        for obj in self.world.objects:
            try:
                obj.velocity_x = 0.0
                obj.velocity_y = 0.0
            except AttributeError:
                pass
        for obj in self.world.objects:
            for comp in getattr(obj, "components", []):
                if comp.comp_type == "Spawner":
                    comp.reset()
                if comp.comp_type == "Particles":
                    comp.reset()

        _bt._engine_world = self.world
        self.scripts.start(self.world)
        for obj in self.world.objects:
            for comp in getattr(obj, "components", []):
                if comp.comp_type == "AudioSource" and comp.enabled and comp.play_on_start:
                    comp.play()
                if comp.comp_type == "PhysicsBody" and comp.enabled:
                    obj.physics_enabled = True
        for obj in self.world.ui_objects_only():
            if hasattr(obj, "reset_state"):
                obj.reset_state()
        self._log(f"Scene switched to '{name}'", "info")

    def _update_camera(self, dt):
        cam = next((o for o in self.world.objects if o.object_type == "Camera"), None)
        if cam is None:
            return
        cam_x, cam_y, zoom = cam.update(dt, self.world, GAME_WIDTH, GAME_HEIGHT)
        self.renderer.cam_x = cam_x
        self.renderer.cam_y = cam_y
        self.renderer.zoom  = max(self.renderer.min_zoom,
                                   min(self.renderer.max_zoom, zoom))
        # Publish the live camera transform onto the world so scripts can use
        # world.world_to_screen()/screen_to_world() with the exact same values
        # the renderer is drawing with this frame.
        self.world._play_cam_x = self.renderer.cam_x
        self.world._play_cam_y = self.renderer.cam_y
        self.world._play_zoom  = self.renderer.zoom

    def handle_event(self, event):
        if event.type == pygame.MOUSEWHEEL:
            self.scripts.input.feed_scroll(event.x, event.y)
            return

        if event.type in (pygame.MOUSEBUTTONDOWN, pygame.MOUSEBUTTONUP, pygame.MOUSEMOTION):
            canvas_pos = self._screen_to_canvas_pos(*event.pos)
            if canvas_pos is None:
                return   # click/motion landed in the letterbox bars
            canvas_event = pygame.event.Event(event.type, pos=canvas_pos,
                                               button=getattr(event, "button", None))
            vp = self.CANVAS_RECT
            ui_by_name = {o.name: o for o in self.world.ui_objects_only()}
            panels = [o for o in self.world.ui_objects_only() if o.object_type == "UIPanel"]
            child_names = set()
            for p in panels:
                child_names.update(p.children)
            for obj in self.world.ui_objects_only():
                if not obj.visible:
                    continue
                if obj.name in child_names:
                    panel = next((p for p in panels if obj.name in p.children), None)
                    if panel and not panel.visible:
                        continue
                    if panel:
                        prect = panel.get_screen_rect(vp)
                        rects = panel.layout_children(
                            [ui_by_name[n] for n in panel.children if n in ui_by_name], prect)
                        obj_rect = rects.get(obj.name, obj.get_screen_rect(vp))
                    else:
                        obj_rect = obj.get_screen_rect(vp)
                else:
                    obj_rect = obj.get_screen_rect(vp)
                obj.handle_play_event(canvas_event, obj_rect, self.scripts)

            if event.type in (pygame.MOUSEBUTTONDOWN, pygame.MOUSEBUTTONUP):
                down = (event.type == pygame.MOUSEBUTTONDOWN)
                self._dispatch_world_click(canvas_pos, event.button, down=down)
                self._dispatch_global_click(canvas_pos, event.button, down=down)

        if event.type == pygame.KEYDOWN:
            focused_input = self._find_focused_ui_input()
            if focused_input is not None:
                focused_input.handle_key_event(event, self.scripts)
            else:
                key_name = pygame.key.name(event.key)
                self.scripts.keydown(key_name)

        elif event.type == pygame.KEYUP:
            key_name = pygame.key.name(event.key)
            self.scripts.keyup(key_name)

    def _find_focused_ui_input(self):
        for obj in self.world.ui_objects_only():
            if obj.object_type == "UIInput" and getattr(obj, "_focused", False):
                return obj
        return None

    def _dispatch_world_click(self, canvas_pos, button, down):
        """Fire on_mouse_down/on_mouse_up/on_click on the topmost world object
        under the cursor, using world-space coordinates."""
        from ui_objects import is_ui_type
        wx, wy = self.renderer.screen_to_world(canvas_pos[0], canvas_pos[1], self.CANVAS_RECT)

        hit = None
        for obj in reversed(self.world.sorted_objects()):
            if not self.world.is_effectively_visible(obj) or obj.object_type == "Camera" or is_ui_type(obj.object_type):
                continue
            if obj.contains_point(wx, wy):
                hit = obj
                break

        if down:
            self._world_mouse_down_target = hit
            if hit is not None:
                self.scripts.call_fn_on_obj(hit, "on_mouse_down", button)
        else:
            if hit is not None:
                self.scripts.call_fn_on_obj(hit, "on_mouse_up", button)
            pressed = getattr(self, "_world_mouse_down_target", None)
            if hit is not None and hit is pressed:
                self.scripts.call_fn_on_obj(hit, "on_click", button)
            self._world_mouse_down_target = None

    def _dispatch_global_click(self, canvas_pos, button, down):
        """Fire on_global_click / on_global_click_up on EVERY running
        script — see engine.py's Engine._dispatch_global_click for the
        full rationale. Mirrored here so a standalone build behaves
        identically to testing inside the Studio."""
        if canvas_pos is None:
            return
        cx, cy = canvas_pos
        if down:
            self.scripts.call_fn("on_global_click", button, cx, cy)
        else:
            self.scripts.call_fn("on_global_click_up", button, cx, cy)

    def draw(self):
        self.screen.fill((10, 10, 14))   # letterbox bar color
        dt = 1/60

        # Render the game at its fixed canvas resolution — identical
        # composition to what the Studio shows, just scaled to fit here.
        self.game_surface.fill((25, 25, 35))
        render_scale = self._render_scale
        render_vp = self._render_canvas_rect
        old_zoom = self.renderer.zoom
        self.renderer.zoom = old_zoom * render_scale
        try:
            import ui_objects as _ui_objects
            _ui_objects.set_ui_render_scale(render_scale)
            self.renderer.draw_objects(self.game_surface, render_vp,
                                       self.world, None, dt=dt)
            self._draw_letterbox(self.game_surface)
            if getattr(self, "_scene_switch_pending", False):
                self._draw_loading_overlay()
            fx = getattr(self.world, "screen_fx", None)
            if fx is not None:
                fx.draw(self.game_surface, render_vp)
        finally:
            self.renderer.zoom = old_zoom
            _ui_objects.set_ui_render_scale(1)

        dest_rect, scale = self._compute_letterbox_rect()
        scaled = pygame.transform.smoothscale(self.game_surface, dest_rect.size)
        self.screen.blit(scaled, dest_rect.topleft)

        # "Esc to exit" hint anchored to the real window corner, always
        # visible regardless of letterbox bars
        sw, sh = self.screen.get_size()
        font = pygame.font.SysFont("Segoe UI", 12)
        hint = font.render("Esc — back to launcher", True, (255,255,255))
        hint_bg = pygame.Surface((hint.get_width()+12, hint.get_height()+6), pygame.SRCALPHA)
        hint_bg.fill((0,0,0,150))
        self.screen.blit(hint_bg, (8, sh-hint.get_height()-14))
        self.screen.blit(hint, (14, sh-hint.get_height()-11))


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if getattr(sys, "frozen", False):
        # PyInstaller onefile extracts the bundled assets/projects folders to
        # sys._MEIPASS. Everything downstream opens relative paths
        # ("assets/...", "projects/...", "input_actions.json"), so point the
        # process working directory at the bundle root before anything loads.
        os.chdir(getattr(sys, "_MEIPASS", os.getcwd()))
    # Standalone export: `launcher.py --play <project>` runs that project
    # directly, skipping the launcher screen. A frozen PyInstaller build
    # with exactly one bundled project also autoplays it (see export.py).
    play_project = None
    if "--play" in argv:
        i = argv.index("--play")
        if i + 1 < len(argv):
            play_project = argv[i + 1]
        elif "-h" not in argv and "--help" not in argv:
            print("Usage: launcher.py [--play <project>]")
            return
    if play_project is None and getattr(sys, "frozen", False):
        # PyInstaller can't pass runtime args into a frozen app, so the
        # exporter embeds the project name in an autoplay.txt marker inside
        # the bundle. Read it after chdir'ing to sys._MEIPASS (above), then
        # fall back to auto-picking if the bundle holds exactly one project.
        try:
            with open(os.path.join(os.getcwd(), "autoplay.txt"), "r",
                      encoding="utf-8") as f:
                play_project = f.read().strip() or None
        except Exception:
            play_project = None
    if play_project is None and getattr(sys, "frozen", False):
        # A frozen export bundles exactly one saved project; autoplay it so
        # the exe behaves like a finished game, not a launcher shell.
        try:
            from project_manager import ProjectManager
            candidates = [p for p in ProjectManager().list_projects()
                          if not p.startswith("_")]
            if len(candidates) == 1:
                play_project = candidates[0]
        except Exception:
            pass

    pygame.init()
    try:
        pygame.joystick.init()
    except Exception:
        pass
    pygame.display.set_caption("Game Launcher")
    screen = pygame.display.set_mode((1100, 720), pygame.RESIZABLE)
    clock = pygame.time.Clock()

    launcher = Launcher(screen)
    player   = None          # active Player instance, or None when on launcher screen
    _player_failed = False   # guards against retrying a broken autoplay every frame

    def start_player(chosen):
        nonlocal player, _player_failed
        p = Player(screen)
        if p.load(chosen, pm=launcher.pm):
            player = p
        else:
            print(f"Failed to load project: {chosen}")
            _player_failed = True

    running = True
    while running:
        dt = clock.tick(60) / 1000.0

        for event in pygame.event.get():
            if event.type == pygame.QUIT:
                running = False

            elif event.type == pygame.VIDEORESIZE:
                screen = pygame.display.set_mode((event.w, event.h), pygame.RESIZABLE)
                if player:
                    player.screen = screen
                launcher.screen = screen
                launcher.refresh()

            elif event.type == pygame.KEYDOWN:
                if event.key == pygame.K_ESCAPE:
                    if player:
                        if play_project:
                            # Standalone build — no launcher to return to.
                            running = False
                        else:
                            player.stop()
                            player = None
                            launcher.refresh()
                    elif play_project is None and launcher.avatar_editor.visible:
                        launcher.handle_event(event)
                    elif play_project is None:
                        running = False
                elif not player and play_project is None and launcher.avatar_editor.visible:
                    launcher.handle_event(event)
                elif player:
                    player.handle_event(event)

            else:
                if player:
                    player.handle_event(event)
                elif play_project is None:
                    chosen = launcher.handle_event(event)
                    if chosen:
                        start_player(chosen)

        if play_project is not None and player is None:
            if _player_failed:
                running = False      # can't autoplay a broken project
            else:
                start_player(play_project)

        if player:
            player.update(dt)
            if player.quit_to_launcher:
                # In a standalone export there's no launcher screen to go
                # back to — quitting the game quits the whole program.
                running = (play_project is None)
                if play_project is None:
                    player.stop()
                    player = None
                    launcher.refresh()
            else:
                player.draw()
        elif play_project is None:
            launcher.draw()

        pygame.display.flip()

    pygame.quit()
    sys.exit()


if __name__ == "__main__":
    main()
