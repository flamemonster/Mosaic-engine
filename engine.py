"""
engine.py — Main loop and layout for the 2D Game Engine
Entry point: run with `python engine.py`

Layout:
  ┌─────────────────────────────────────────────┐
  │              TOOLBAR (top)                  │
  ├───────────────────────────┬─────────────────┤
  │                           │   EXPLORER      │
  │       VIEWPORT             │   (right top)   │
  │       (center)            ├─────────────────┤
  │                           │   PROPERTIES    │
  │                           │   (right bot)   │
  ├───────────────────────────┴─────────────────┤
  │              CONSOLE (bottom)               │
  └─────────────────────────────────────────────┘
"""

import pygame
import sys
import os
import threading

# ── Import engine modules ─────────────────────────────────────────────────────
from world import World
from renderer import Renderer
from physics import PhysicsEngine
from ui import Toolbar, ExplorerPanel, PropertiesPanel, AIPanel, ConsolePanel, ContextMenu
from project_manager import ProjectManager, ProjectManagerPanel
from ui import ScriptEditorPanel, AnimationEditorPanel
from asset_browser_ui import AssetLibraryPanel
from rig_ui import RigEditorPanel
from tilemap_editor import TilemapEditorPanel
from prefab_manager import PrefabManager
from prefab_ui import PrefabBrowserPanel
from input_actions import InputActionMap
from input_actions_ui import InputActionsPanel
from ui import draw_error_banner, draw_watch_panel, draw_debug_overlay
from ui import PANEL_DARK as UI_PANEL_DARK
from ui import ACCENT_DARK as UI_ACCENT_DARK
from ui import PANEL, BORDER, TEXT, TEXT_DIM, BTN, BTN_HOVER, ACCENT
from scripting import ScriptRunner
from game_config import GAME_WIDTH, GAME_HEIGHT, GAME_RENDER_SCALE
from networking import NetworkManager
from build_starter import build_world as build_starter_world
from build_starter import render_thumbnail as render_starter_thumbnail
from build_platformer import build_world as build_platformer_world
from build_platformer import render_thumbnail as render_platformer_thumbnail
from build_rpg import build_world as build_rpg_world
from build_rpg import render_thumbnail as render_rpg_thumbnail

# ── Constants ─────────────────────────────────────────────────────────────────
WINDOW_W      = 1280
WINDOW_H      = 800
TARGET_FPS    = 60
TOOLBAR_H     = 98
CONSOLE_H     = 150
RIGHT_W       = 260
DOCK_TAB_H    = 26   # right-dock tab bar (Properties | AI) strip height
TITLE         = "2D Game Engine — Pygame Studio"

BG_COLOR      = (30, 30, 30)
BORDER_COLOR  = (60, 60, 60)

# ── New-project templates offered by the Project Manager ──────────────────────
# Each dict: key (matched on panel selection), label, desc, accent color for its
# card, build() → fresh World, optional thumb(world, png_path) → card image.
NEW_PROJECT_TEMPLATES = [
    {"key": "blank", "label": "Blank",
     "desc": "A clean canvas with just a camera.",
     "color": (52, 56, 96), "build": lambda: World()},
    {"key": "coin_dash", "label": "Coin Dash",
     "desc": "Small complete arena game: run/jump, coins, patrol enemy.",
     "color": (96, 78, 30), "build": build_starter_world,
     "thumb": render_starter_thumbnail},
    {"key": "platformer", "label": "Skyfall Platformer",
     "desc": "Scrolling platformer demo with enemies & goal.",
     "color": (36, 86, 52), "build": build_platformer_world,
     "thumb": render_platformer_thumbnail},
    {"key": "emberfall", "label": "Emberfall (RPG)",
     "desc": "Top-down action RPG: village, fields, woods, 3-phase boss.",
     "color": (96, 44, 30), "build": build_rpg_world,
     "thumb": render_rpg_thumbnail},
]


COLLAPSED_STRIP = 26   # thin strip a panel shrinks to when tucked away

# ── Resizable panels ──────────────────────────────────────────────────────────
# The user drags the splitters between panels (see Engine.splitter_rects) to
# set their sizes; these are the floors that keep a panel from being dragged
# shut or squashed into an unusable sliver. The viewport gets its own floor so
# you can never shrink the right column so far that there's nowhere left to
# edit the game.
MIN_PANEL_H    = 90    # explorer / properties row height
MIN_CONSOLE_H  = 90
MIN_RIGHT_W    = 180   # explorer / properties column width
MIN_VIEWPORT_W = 240   # keeps the game canvas editable
MIN_BODY_H     = 200   # toolbar + console must not squeeze out the body
SPLITTER_GRAB  = 5     # invisible grab strip half-thickness (10px total)

# Cursor shown while hovering each splitter. Explicit rather than built from
# a format string — the names are not derivable from the splitter names.
SPLITTER_CURSORS = {
    "right":   pygame.SYSTEM_CURSOR_SIZEWE,   # vertical divider
    "exp":     pygame.SYSTEM_CURSOR_SIZENS,   # horizontal divider
    "console": pygame.SYSTEM_CURSOR_SIZENS,
}


def _clamp(value, lo, hi):
    """Clamp `value` into [lo, hi]. If the window is too small for the range
    to exist, lo wins — a panel is never handed a negative size."""
    if hi < lo:
        return lo
    return max(lo, min(value, hi))


def compute_rects(w, h, collapsed=None, sizes=None):
    """Return a dict of named pygame.Rect for each panel.
    `collapsed` is an optional {"explorer": bool, "properties": bool,
    "console": bool} — a collapsed panel shrinks to a thin header strip,
    freeing that space for the viewport (or for its sibling panel).
    `sizes` is an optional {"right_w": int, "console_h": int, "exp_h": int|None}
    of user-dragged splitter sizes. exp_h=None means "split the body evenly".
    Every requested size is clamped against the MIN_* floors above, so dragging
    a splitter can never collapse a panel or invert the layout."""
    collapsed  = collapsed or {}
    sizes      = sizes or {}
    exp_c      = collapsed.get("explorer", False)
    prop_c     = collapsed.get("properties", False)
    con_c      = collapsed.get("console", False)

    toolbar   = pygame.Rect(0, 0, w, TOOLBAR_H)

    if con_c:
        console_h = COLLAPSED_STRIP
    else:
        max_con = max(MIN_CONSOLE_H, h - TOOLBAR_H - MIN_BODY_H)
        console_h = _clamp(sizes.get("console_h", CONSOLE_H),
                           MIN_CONSOLE_H, max_con)
    body_h    = max(0, h - TOOLBAR_H - console_h)

    # The explorer/properties column only shrinks in WIDTH (giving real
    # space back to the viewport) once BOTH panels in it are tucked away —
    # otherwise it stays full width and the collapsed one just becomes a
    # thin strip within that column, handing its height to the other panel.
    if exp_c and prop_c:
        right_w = COLLAPSED_STRIP
    else:
        max_right = max(MIN_RIGHT_W, w - MIN_VIEWPORT_W)
        right_w = _clamp(sizes.get("right_w", RIGHT_W), MIN_RIGHT_W, max_right)
    vp_w      = w - right_w

    viewport  = pygame.Rect(0, TOOLBAR_H, vp_w, body_h)

    if exp_c and prop_c:
        exp_h  = body_h // 2
        prop_h = body_h - exp_h
    elif exp_c:
        exp_h  = COLLAPSED_STRIP
        prop_h = body_h - exp_h
    elif prop_c:
        prop_h = COLLAPSED_STRIP
        exp_h  = body_h - prop_h
    else:
        # Both panels are open, so the user's dragged split applies. The
        # floors are relaxed proportionally in a very short window, where
        # two full-size panels genuinely don't fit.
        floor   = min(MIN_PANEL_H, body_h // 2)
        lo, hi  = floor, max(floor, body_h - floor)
        exp_h   = _clamp(sizes.get("exp_h", None) if sizes.get("exp_h") is not None
                         else body_h // 2, lo, hi)
        prop_h  = max(0, body_h - exp_h)

    explorer   = pygame.Rect(vp_w, TOOLBAR_H, right_w, exp_h)
    properties = pygame.Rect(vp_w, TOOLBAR_H + exp_h, right_w, prop_h)
    console    = pygame.Rect(0, TOOLBAR_H + body_h, w, console_h)
    return dict(toolbar=toolbar, viewport=viewport,
                explorer=explorer, properties=properties, console=console)


class Engine:
    """Central engine: manages the main loop, event routing, and mode switching."""

    # Autosave: seconds between auto-saves and how many rotating .bak files
    # each project keeps (see ProjectManager.autosave). Edit-mode only.
    AUTOSAVE_INTERVAL = 180.0
    AUTOSAVE_BACKUPS  = 5

    def __init__(self):
        pygame.init()
        pygame.display.set_caption(TITLE)
        self.screen = pygame.display.set_mode((WINDOW_W, WINDOW_H), pygame.RESIZABLE)
        self.clock  = pygame.time.Clock()

        # Fixed-size game canvas — see game_config.py for why this exists.
        # ALL world/UI/camera math happens against this rect, never against
        # the actual (panel-constrained, resizable) viewport directly.
        self.CANVAS_RECT  = pygame.Rect(0, 0, GAME_WIDTH, GAME_HEIGHT)
        self._render_scale = GAME_RENDER_SCALE
        self.game_surface = pygame.Surface((GAME_WIDTH * self._render_scale,
                                            GAME_HEIGHT * self._render_scale),
                                           flags=pygame.SRCALPHA)
        self._render_canvas_rect = pygame.Rect(0, 0, GAME_WIDTH * self._render_scale,
                                               GAME_HEIGHT * self._render_scale)

        # Initialize OS clipboard access (needed for Ctrl+C/V in the script
        # editor to actually reach the real Windows/Mac/Linux clipboard,
        # not just an internal copy buffer). Requires a display to already
        # exist, so it must come after set_mode(). Some systems/headless
        # environments don't support this — fail quietly if so.
        try:
            pygame.scrap.init()
        except Exception:
            pass

        # Gamepad/controller support (input.gamepad_button/axis in scripts) —
        # fails quietly on headless environments with no controller hardware.
        try:
            pygame.joystick.init()
        except Exception:
            pass

        # Panels
        self.panel_sizes = {"right_w": RIGHT_W, "console_h": CONSOLE_H,
                            "exp_h": None}
        self._drag_splitter = None
        self._hover_splitter = None
        self._cursor_mode    = None
        self.rects = compute_rects(WINDOW_W, WINDOW_H, sizes=self.panel_sizes)
        self.toolbar    = Toolbar(self.rects["toolbar"])
        self.explorer   = ExplorerPanel(self.rects["explorer"])
        self.properties = PropertiesPanel(self.rects["properties"])
        self.ai_panel   = AIPanel(self.rects["properties"])
        self.console    = ConsolePanel(self.rects["console"])
        self.ctx_menu   = ContextMenu()

        # Right-dock tab bar: which of Properties / AI owns the bottom-right
        # panel. The Engine draws the tab strip and routes the active panel.
        self.right_tab = "properties"
        self._dock_tab_rect  = pygame.Rect(0, 0, 0, 0)
        self._dock_toggle_r  = pygame.Rect(0, 0, 0, 0)
        self._dock_tabs_r    = {"properties": pygame.Rect(0, 0, 0, 0),
                                "ai": pygame.Rect(0, 0, 0, 0)}
        self.ai_panel.on_insert = self._ai_insert_code
        self.ai_panel.on_actions = self._ai_apply_actions
        self.properties.embedded = True

        # Core subsystems
        self.world    = World()
        self.renderer = Renderer()
        from avatar_ui import AvatarEditor
        self.avatar_editor = AvatarEditor(self.renderer.avatar_profile)
        from avatar_animation_ui import AvatarAnimationEditor
        self.avatar_animation_editor = AvatarAnimationEditor()
        self.physics  = PhysicsEngine()
        self.scripts  = ScriptRunner(self._script_log)
        from tween import TweenManager
        self.tweens   = TweenManager()
        from timers import TimerManager
        self.timers   = TimerManager()
        self.timers._log = self._script_log
        from save_data import SaveData
        self.save_data = SaveData()

        # Script editor overlay
        self.script_editor = ScriptEditorPanel()
        # Project manager
        self._pm       = ProjectManager()
        self._pm_panel = ProjectManagerPanel(self._pm)
        # Which named project (if any) Ctrl+S quick-saves to. None means
        # nothing's been saved/loaded as a named project yet this session
        # — Ctrl+S will prompt for a name once, then remember it. This is
        # also the gate for _auto_save_on_play(): auto-save only kicks in
        # once a project has been named, so pressing Play on a brand-new,
        # never-saved scene doesn't pop a "Save As" dialog and interrupt
        # a quick "just let me test this" playtest.
        self._current_project = None
        # Asset browser and animation editor overlays
        self.asset_browser  = AssetLibraryPanel()
        self.anim_editor    = AnimationEditorPanel()
        # Rig Editor — non-modal bottom dock, replaces the Console's slot
        # while open (see F7 handler and _draw()/handle_events())
        self.rig_editor     = RigEditorPanel()
        self.rig_editor._log = self.console.log
        # Tilemap Painter — full-screen modal, opened with F8 on a
        # selected Tilemap (see _handle_keydown / _handle_events below)
        self.tilemap_editor = TilemapEditorPanel()
        # Prefab system — PrefabManager is the backend (save/instantiate/
        # update/unlink), PrefabBrowserPanel is a non-modal floating dock
        # (toggle with F9) you drag prefab cards out of onto the viewport.
        self.prefabs         = PrefabManager()
        self.prefab_browser  = PrefabBrowserPanel()
        self._dragging_prefab = None   # prefab name currently being dragged, or None

        # Input Action Manager — named, rebindable actions (input.action(...)
        # in scripts) instead of raw keys. Loaded once at startup (persists
        # to input_actions.json) and shared with the script runtime immediately
        # so actions work from the very first Play press. Edited via F10.
        self.input_actions       = InputActionMap()
        self.input_actions.load()
        self.input_actions_panel = InputActionsPanel()
        self.scripts.input.set_action_map(self.input_actions)

        # Tracks whether OS-level key-repeat is currently switched on (see
        # _sync_key_repeat) so holding Backspace/Delete/any key down in a
        # text field acts continuously instead of needing repeated presses.
        self._key_repeat_on = False

        # Runtime watch panel (F6) — live view of `game`/`save` state during Play
        self.show_watch_panel = False
        # Debug/profiler overlay (F11) — performance + world stats panel
        self.show_debug_overlay = False
        # In-editor particle preview (reset every Stop so it never leaks
        # stale refs across scenes). Holds (obj, particles_comp) while
        # active, else None.
        self._particle_preview = None
        # Rolling per-frame timings for the profiler overlay. Kept capped
        # at ui._COUNT_MAX entries; see run()'s measurement around _update/_draw.
        self._perf = {"update_ms": [], "draw_ms": []}
        # Hit-testable rect for the error banner's close button, set each
        # frame it's drawn (see _draw / _sync_key_repeat's sibling checks)
        self._error_banner_rect = None

        # Editor state
        self.current_tool     = "Select"   # Select | Move | Rotate | Resize
        self.is_playing       = False
        self._scene_switch_pending = False   # see _check_scene_switch()
        self._play_snapshot   = None       # world state before play
        self._dragging        = False
        self._drag_offset     = (0, 0)
        self._ui_drag         = False
        self._resizing        = False
        self._resize_corner   = None
        self._rotating        = False
        self._panning         = False
        self._pan_last        = (0, 0)
        self._clipboard       = None   # copy/paste
        self._gesture_undo_snap = None  # world snapshot captured when a drag/resize/rotate gesture starts

        # Resize handle hit radius (screen pixels)
        self._handle_r = 8

        # Seed the world with a default ground
        self._add_default_scene()

        # Finalise layout now that every panel exists (sets the right-dock
        # tab-bar geometry and the content rects beneath it).
        self._recompute_layout()

    def _add_default_scene(self):
        """Seed the editor with a Blank scene.

        Deliberately empty: a fresh session opens on the default template
        rather than one of the demos, so the first thing you see is an empty
        canvas you build on, not someone else's finished game. The demos are
        one click away in the New Project template list if you want one.
        """
        blank = next(t for t in NEW_PROJECT_TEMPLATES if t["key"] == "blank")
        self.world = blank["build"]()
        self.world.deselect()
        self.console.log("Engine ready. Welcome to Pygame Studio!", "info")
        self.console.log("Blank scene loaded — press Play, or pick a template "
                         "from New Project (Coin Dash, Skyfall Platformer, "
                         "Emberfall).", "info")
        self.console.log("Tip: Right-click in the viewport for a context menu.", "info")
        self.console.log("Tip: Select an object and click the 'Script' button (row 3) to add a script.", "info")
        self.console.log("Tip: Select a Sprite and click 'Anim' to open the Animation Editor.", "info")
        self.console.log("Tip: Select a Tilemap and click 'Paint' to open the Tilemap Painter.", "info")
        self.console.log("Tip: Right-click a world object → 'Save as Prefab', then click 'Prefabs' to browse.", "info")
        self.console.log("Tip: Click 'Input' to define rebindable Input Actions (input.action(\"jump\") in scripts).", "info")
        self.console.log("Tip: Click 'Projects' to save a named project or open the Project Manager.", "info")
        self.console.log("Tip: Every keyboard shortcut now has a matching button in the toolbar's third row.", "info")

    def _script_log(self, msg, level="info", jump_target=None):
        """Callback for scripts to log to the console. jump_target, if
        given, is (obj_name, component_name_or_None, line_no) — clicking
        this message in the Console opens the Script Editor at that
        exact line (see ConsolePanel and _handle_console_jump below)."""
        self.console.log(msg, level, jump_target=jump_target)

    # ─── Main Loop ────────────────────────────────────────────────────────────

    def run(self):
        from time import perf_counter
        while True:
            dt = self.clock.tick(TARGET_FPS) / 1000.0

            self._handle_events()
            self._sync_key_repeat()

            # Profile the two big per-frame jobs so the F11 overlay can show
            # update-vs-draw breakdowns. Rings stay capped (ui._COUNT_MAX).
            t0 = perf_counter()
            self._update(dt)
            self._perf["update_ms"].append(perf_counter() - t0)
            self._autosave_check(dt)
            t0 = perf_counter()
            self._draw()
            self._perf["draw_ms"].append(perf_counter() - t0)

            for bucket in self._perf.values():
                if len(bucket) > 60:
                    del bucket[:len(bucket) - 60]

    # ─── Events ───────────────────────────────────────────────────────────────

    def _handle_events(self):
        # Keep the floating Prefab Browser anchored to the viewport corner
        # regardless of window resizes/panel collapses (cheap, so just do
        # it every frame before processing events).
        self.prefab_browser.position(self.rects["viewport"])

        for event in pygame.event.get():
            if self.avatar_animation_editor.visible and event.type != pygame.QUIT:
                self.avatar_animation_editor.handle_event(event)
                continue
            if self.avatar_editor.visible and event.type != pygame.QUIT:
                self.avatar_editor.handle_event(event)
                self.renderer.avatar_profile = self.avatar_editor.profile
                continue
            if event.type == pygame.QUIT:
                pygame.quit()
                sys.exit()

            if event.type == pygame.VIDEORESIZE:
                self._on_resize(event.w, event.h)

            # Feed scroll wheel to scripts during Play (e.g. camera zoom).
            # Editor panels below still handle wheel scrolling for their own
            # UI (button 4/5) independently of this — this is only what
            # scripts see via input.scroll_y / input.scroll_x.
            if event.type == pygame.MOUSEWHEEL and self.is_playing:
                self.scripts.input.feed_scroll(event.x, event.y)

            # Project manager modal
            if self._pm_panel.visible:
                result = self._pm_panel.handle_event(event)
                if result == "loaded":
                    self.console.log("Project loaded!", "info")
                elif result == "saved":
                    self.console.log(f"Project saved!", "info")
                elif result == "close":
                    pass
                continue

            # Prefab Browser — non-modal floating panel (F9). Handle its
            # own clicks first, and swallow any mouse event whose
            # position falls inside its bounds so it doesn't also
            # trigger viewport object selection underneath it.
            if self.prefab_browser.visible:
                result = self.prefab_browser.handle_event(event, self.prefabs)
                self._handle_prefab_browser_result(result)
                if event.type == pygame.KEYDOWN and self.prefab_browser.is_text_editing():
                    continue
                if event.type in (pygame.MOUSEBUTTONDOWN, pygame.MOUSEBUTTONUP, pygame.MOUSEMOTION):
                    if self.prefab_browser.rect.collidepoint(getattr(event, "pos", (-1, -1))):
                        continue

            # Complete a prefab drag-drop: any left mouse-up while a
            # prefab is armed for dragging either places a new instance
            # (if released over the viewport canvas) or just cancels.
            if self._dragging_prefab and event.type == pygame.MOUSEBUTTONUP and event.button == 1:
                name = self._dragging_prefab
                self._dragging_prefab = None
                canvas_pos = self._screen_to_canvas_pos(*event.pos)
                if canvas_pos is not None:
                    vp = self.CANVAS_RECT
                    wx, wy = self.renderer.screen_to_world(canvas_pos[0], canvas_pos[1], vp)
                    self.world._push_undo()
                    obj = self.prefabs.instantiate(name, self.world, wx, wy)
                    if obj:
                        self.console.log(f"Placed prefab instance: {obj.name}", "info")
                continue

            # Asset Library modal — handled before the Script Editor so it can
            # be opened on top of it (F4 / the editor's 📦 Assets button) and
            # still receive input while the editor stays open underneath.
            if self.asset_browser.visible:
                result = self.asset_browser.handle_event(event)
                if result == "close":
                    self.asset_browser.close()
                elif isinstance(result, tuple) and result and result[0] == "imported":
                    self.console.log(f"📁 Imported {result[1]} file(s) from folder", "info")
                continue

            # Script editor is a modal overlay — handle it first
            if self.script_editor.visible:
                # F4 opens the Asset Library over the editor (same as the
                # editor's own 📦 Assets button) so a saved snippet can be
                # inserted without closing the script first.
                if event.type == pygame.KEYDOWN and event.key == pygame.K_F4:
                    self._open_asset_browser_for_selection(tab="Scripts")
                    continue
                # Don't swallow clicks that land on the right-dock tabs or
                # the AI panel when it's open on top of the viewport but the
                # mouse is over the dock (the editor covers the canvas only).
                # The editor's rect is the modal; clicks on dock UI should go
                # to the dock instead so you can switch tabs or use Insert.
                if event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
                    pos = event.pos
                    se_rect = self.script_editor._get_rect(
                        self.screen.get_width(),
                        self.screen.get_height()) if hasattr(self.script_editor, "_get_rect") else None
                    # If click is over the dock area (right side) and outside
                    # the script editor's modal rect, try dock first.
                    dock_right = self.rects["properties"].right if "properties" in self.rects else self.screen.get_width()
                    over_dock = pos[0] >= self.rects["properties"].left if "properties" in self.rects else False
                    over_tabs = any(r.collidepoint(pos) for r in self._dock_tabs_r.values()) if hasattr(self, "_dock_tabs_r") else False
                    over_ai = self.ai_panel.rect.collidepoint(pos) if hasattr(self.ai_panel, "rect") else False
                    over_props = self.properties.rect.collidepoint(pos) if hasattr(self.properties, "rect") and self.right_tab == "properties" else False
                    # Let dock consume if click is on tabs or on the active panel
                    # that sits in the dock (and not inside the editor modal)
                    if se_rect is None or not se_rect.collidepoint(pos):
                        if over_tabs or over_ai or over_props:
                            # route to dock: tabs first
                            handled = False
                            if over_tabs:
                                # tab click handling
                                for name, r in self._dock_tabs_r.items():
                                    if r.collidepoint(pos):
                                        self._blur_properties_inputs()
                                        self.right_tab = name
                                        if name == "ai":
                                            self.ai_panel.focused = True
                                        else:
                                            self.ai_panel.focused = False
                                        self._recompute_layout()
                                        handled = True
                                        break
                            if not handled and over_ai and self.right_tab == "ai":
                                self.ai_panel.handle_event(event, world=self.world, console=self.console, selected=self.world.selected)
                                handled = True
                            if not handled and over_props and self.right_tab == "properties" and not self.properties.collapsed:
                                self.properties.handle_event(event, self.world.selected)
                                handled = True
                            if handled:
                                continue
                result = self.script_editor.handle_event(event)
                if result == "save":
                    obj = self.script_editor.obj
                    self.console.log(f"Script saved for {obj.name}", "info")
                    self.script_editor.close()
                elif result == "close":
                    self.script_editor.close()
                elif result == "save_to_library":
                    obj = self.script_editor.obj
                    comp = getattr(self.script_editor, "_comp", None)
                    base = f"{obj.name}_{comp.name}" if comp else obj.name
                    name = base
                    n = 1
                    while self.asset_browser.scripts.exists(name):
                        n += 1
                        name = f"{base}_{n}"
                    self.asset_browser.scripts.save_script(name, self.script_editor.get_script_text())
                    self.console.log(f"Saved script to library: {name}  (Asset Library → Scripts)", "info")
                elif result == "open_assets":
                    self._open_asset_browser_for_selection(tab="Scripts")
                continue  # eat all events while editor is open

            # Animation editor modal
            if self.anim_editor.visible:
                result = self.anim_editor.handle_event(event)
                if result == "close":
                    self.anim_editor.close()
                elif result == "clip_added":
                    spr = self.anim_editor.sprite
                    clips = list(spr.animator.clips.keys()) if spr else []
                    self.console.log(f"Animation clip added to {spr.name}: {clips}", "info")
                elif result == "clip_removed":
                    self.console.log("Clip removed", "info")
                continue

            # Tilemap Painter modal
            if self.tilemap_editor.visible:
                result = self.tilemap_editor.handle_event(event)
                if result == "close":
                    self.console.log("Tilemap Painter closed", "info")
                continue

            # Input Actions editor modal
            if self.input_actions_panel.visible:
                result = self.input_actions_panel.handle_event(event)
                if result == "close":
                    self.console.log("Input Actions editor closed (saved)", "info")
                continue

            # ── Resizable panels ────────────────────────────────────────────
            # Placed after every modal so an open editor always keeps the
            # mouse, but before the error banner and the panel handlers so
            # that grabbing a splitter never also selects an object or
            # dismisses the banner.
            if event.type == pygame.MOUSEMOTION:
                if self._drag_splitter:
                    self._apply_splitter_drag(self._drag_splitter, event.pos)
                    continue
                self._update_splitter_hover(event.pos)
            elif event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
                grabbed = self.splitter_at(event.pos)
                if grabbed:
                    self._drag_splitter = grabbed
                    self._apply_splitter_drag(grabbed, event.pos)
                    # Pin the resize cursor for the whole drag, so it doesn't
                    # flicker back to an arrow if the pointer leaves the strip.
                    self._update_splitter_hover(event.pos)
                    continue
            elif event.type == pygame.MOUSEBUTTONUP and event.button == 1:
                if self._drag_splitter:
                    self._apply_splitter_drag(self._drag_splitter, event.pos)
                    self._drag_splitter = None
                    # Re-evaluate now the drag is over: the pointer is no
                    # longer pinning the strip to the cursor.
                    self._update_splitter_hover(event.pos)
                    continue

            # Error banner dismiss click (drawn over the viewport — see _draw)
            if event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
                if self._error_banner_rect and self._error_banner_rect.collidepoint(event.pos):
                    self.console.dismiss_error_banner()
                    continue

            # Context menu first (eats clicks)
            ctx_action = self.ctx_menu.handle_event(event)
            if ctx_action:
                self._handle_context_action(ctx_action, None)
                continue

            # Panel collapse/expand toggles — tuck a panel away to give the
            # viewport more room, works regardless of Play mode
            if event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
                if self.explorer._toggle_rect().collidepoint(event.pos):
                    self.explorer.collapsed = not self.explorer.collapsed
                    self._recompute_layout()
                    continue
                if self._dock_toggle_r.collidepoint(event.pos):
                    self.properties.collapsed = not self.properties.collapsed
                    self._recompute_layout()
                    continue
                # Right-dock tab bar: switch between Properties and AI. Any
                # click on the strip is consumed so it never also falls
                # through to the panel/viewport beneath.
                if self._dock_tab_rect.collidepoint(event.pos):
                    for name in ("properties", "ai"):
                        if self._dock_tabs_r[name].collidepoint(event.pos):
                            if self.right_tab != name:
                                self.right_tab = name
                                if name == "ai":
                                    self.ai_panel.focused = True
                                else:
                                    self.ai_panel.focused = False
                                    self._blur_properties_inputs()
                            break
                    continue
                if self.console._toggle_rect().collidepoint(event.pos):
                    self.console.collapsed = not self.console.collapsed
                    self._recompute_layout()
                    continue

            # Toolbar
            action = self.toolbar.handle_event(event)
            if action:
                self._handle_toolbar(action)
                continue

            # Explorer panel
            clicked_obj = self.explorer.handle_event(event, self.world)
            if isinstance(clicked_obj, tuple) and clicked_obj[0] == "rename_consumed":
                continue
            if isinstance(clicked_obj, tuple) and clicked_obj[0] == "open_world_script":
                ws = clicked_obj[1]
                self.script_editor.open(
                    ws, on_save_callback=lambda o: self.console.log(
                        f"World script saved: {o.name}", "info"))
                continue
            if isinstance(clicked_obj, tuple) and clicked_obj[0] == "open_behavior":
                behavior = clicked_obj[1]
                self.script_editor.open(
                    behavior, on_save_callback=lambda o: self.console.log(
                        f"Behavior saved: {o.name}", "info"))
                continue
            if isinstance(clicked_obj, tuple) and clicked_obj[0] == "open_script":
                self.script_editor.open(
                    clicked_obj[1], on_save_callback=self._script_log_save)
                continue
            if clicked_obj is not None:
                self.world.select(clicked_obj)
                continue

            # Properties panel doubles as the Runtime Inspector during Play.
            # In particular, its Script buttons must stay reachable so a
            # source edit can be picked up by ScriptRunner hot reload.
            # Only active while the Properties tab owns the right dock.
            if self.right_tab == "properties" and not self.properties.collapsed \
                    and self.world.selected is not None:
                sel_comp = self.world._selected_comp
                if sel_comp is not None:
                    result = self.properties.handle_component_event(event, self.world.selected, sel_comp, world=self.world)
                    if result == "open_script":
                        self.script_editor.open_component(
                            self.world.selected, sel_comp,
                            on_save_callback=lambda o,c: self.console.log(
                                f"Script saved for {o.name}/{c.name}", "info"))
                    elif result == "open_rig_editor":
                        if self.world.selected and self.world.selected.object_type == "Group":
                            self.rig_editor.open(self.world.selected, self.world)
                    elif result == "toggle_particle_preview":
                        self._toggle_particle_preview(
                            self.world.selected, sel_comp, world=self.world)
                else:
                    result = self.properties.handle_event(event, self.world.selected, world=self.world)
                    if result == "open_script":
                        if self.world.selected:
                            self.script_editor.open(self.world.selected,
                                                     on_save_callback=self._script_log_save)
                    elif result == "save_runtime_changes":
                        if self.is_playing:
                            self._save_runtime_changes()
                    elif result == "update_prefab":
                        sel = self.world.selected
                        prefab_name = getattr(sel, "prefab_name", None)
                        if sel and prefab_name:
                            n = self.prefabs.update_instances(prefab_name, self.world)
                            self.console.log(f"Updated {n} instance(s) of prefab '{prefab_name}'", "info")
                    elif result == "unlink_prefab":
                        sel = self.world.selected
                        prefab_name = getattr(sel, "prefab_name", None)
                        if sel and prefab_name:
                            self.prefabs.unlink(self.world, sel)
                            self.properties._rebuild_fields(sel)
                            self.console.log(f"Unlinked from prefab '{prefab_name}'", "info")
                    elif result and isinstance(result, tuple):
                        prop, val = result
                        self.console.log(f"Set {self.world.selected.name}.{prop} = {val}", "info")
                        self._bulk_apply_prop(prop, val)
                        # Editing a prefab instance's property records it as
                        # a per-instance override so "Update All Instances"
                        # doesn't clobber this deliberate customization.
                        # (UI objects — UILabel, UIButton, etc. — are a
                        # separate class hierarchy with no prefab_name at
                        # all, so this must use getattr, never sel.prefab_name
                        # directly, or selecting a UI object crashes here.)
                        sel = self.world.selected
                        if sel and getattr(sel, "prefab_name", None):
                            sel.prefab_overrides[prop] = getattr(sel, prop, val)

            # AI Assistant (right-dock 'AI' tab) — mouse/wheel input only.
            # Keystrokes are routed exactly once in the KEYDOWN branch below
            # (routing them here too would double them into the text box).
            if self.right_tab == "ai" and not self.properties.collapsed \
                    and event.type in (pygame.MOUSEBUTTONDOWN, pygame.MOUSEWHEEL):
                self.ai_panel.handle_event(event, world=self.world,
                                           console=self.console,
                                           selected=self.world.selected)

            # Console panel
            if self.rig_editor.visible:
                self.rig_editor.handle_event(event, self.world)
            else:
                jump_target = self.console.handle_event(event)
                if jump_target:
                    self._handle_console_jump(jump_target)

            # Viewport mouse interaction
            if event.type == pygame.MOUSEBUTTONDOWN:
                canvas_pos = self._screen_to_canvas_pos(*event.pos)
                if self.is_playing and canvas_pos is not None:
                    canvas_event = pygame.event.Event(event.type, pos=canvas_pos,
                                                       button=event.button)
                    self._route_ui_play_event(canvas_event)
                    self._dispatch_world_click(canvas_pos, event.button, down=True)
                    self._dispatch_global_click(canvas_pos, event.button, down=True)
                if canvas_pos is not None:
                    self._on_vp_mousedown(event)

            elif event.type == pygame.MOUSEBUTTONUP:
                canvas_pos = self._screen_to_canvas_pos(*event.pos)
                if self.is_playing and canvas_pos is not None:
                    canvas_event = pygame.event.Event(event.type, pos=canvas_pos,
                                                       button=event.button)
                    self._route_ui_play_event(canvas_event)
                    self._dispatch_world_click(canvas_pos, event.button, down=False)
                    self._dispatch_global_click(canvas_pos, event.button, down=False)
                self._on_mouseup(event)

            elif event.type == pygame.MOUSEMOTION:
                canvas_pos = self._screen_to_canvas_pos(*event.pos)
                if self.is_playing and canvas_pos is not None:
                    canvas_event = pygame.event.Event(event.type, pos=canvas_pos)
                    self._route_ui_play_event(canvas_event)
                self._on_mousemotion(event)

            # Keyboard shortcuts
            elif event.type == pygame.KEYDOWN:
                # The AI panel's input box owns keystrokes while it's focused.
                if self.right_tab == "ai" and self.ai_panel.focused \
                        and not self.properties.collapsed:
                    self.ai_panel.handle_event(event, world=self.world,
                                               console=self.console,
                                               selected=self.world.selected)
                    continue
                # Forward key events to scripts in play mode — unless a
                # UIInput field currently has keyboard focus, in which
                # case the keystroke edits that field instead (so typing
                # your name doesn't also move the player left/right).
                if self.is_playing:
                    focused_input = self._find_focused_ui_input()
                    if focused_input is not None:
                        focused_input.handle_key_event(event, self.scripts)
                    else:
                        key_name = pygame.key.name(event.key)
                        self.scripts.keydown(key_name)
                self._handle_keydown(event)

            elif event.type == pygame.KEYUP:
                if self.is_playing:
                    key_name = pygame.key.name(event.key)
                    self.scripts.keyup(key_name)

    def _find_focused_ui_input(self):
        """Return the UIInput object currently holding keyboard focus, or
        None. UIObject.handle_play_event only ever receives mouse events
        (see _route_ui_play_event), so keyboard routing to a focused text
        field happens here instead."""
        for obj in self.world.ui_objects_only():
            if obj.object_type == "UIInput" and getattr(obj, "_focused", False):
                return obj
        return None

    def _recompute_layout(self):
        """Recompute all panel rects from the current window size, the
        current collapse state of the explorer/properties/console panels,
        AND the user's dragged splitter sizes. Cheap — safe to call any time
        a panel is toggled, a splitter is dragged, or the window resizes."""
        w, h = self.screen.get_width(), self.screen.get_height()
        collapsed = {
            "explorer":   self.explorer.collapsed,
            "properties": self.properties.collapsed,
            "console":    self.console.collapsed,
        }
        self.rects = compute_rects(w, h, collapsed, self.panel_sizes)
        self.toolbar.rect    = self.rects["toolbar"]
        self.explorer.rect   = self.rects["explorer"]

        # Right-dock tab bar (Properties | AI) owns the top DOCK_TAB_H of the
        # bottom-right panel; both tabbed panels share the strip beneath it.
        dock    = self.rects["properties"]
        self._dock_tab_rect   = pygame.Rect(dock.x, dock.y, dock.width, DOCK_TAB_H)
        content = pygame.Rect(dock.x, dock.y + DOCK_TAB_H, dock.width,
                              max(0, dock.height - DOCK_TAB_H))
        self._dock_toggle_r   = pygame.Rect(dock.right - 20, dock.y + 4, 16, 18)
        tab_w = max(0, (dock.width - 22) // 2)
        self._dock_tabs_r["properties"] = pygame.Rect(dock.x, dock.y, tab_w, DOCK_TAB_H)
        self._dock_tabs_r["ai"] = pygame.Rect(dock.x + tab_w, dock.y,
                                              dock.width - tab_w - 22, DOCK_TAB_H)
        self.properties.rect  = content
        self.ai_panel.rect    = content
        self.console.rect     = self.rects["console"]

    def _draw_dock_tabs(self):
        """Draw the [Properties | AI] tab bar at the top of the bottom-right
        dock, plus the collapse toggle that tucks the whole dock away."""
        dock = self.rects["properties"]
        pygame.draw.rect(self.screen, PANEL, self._dock_tab_rect)
        pygame.draw.line(self.screen, ACCENT, (dock.x, dock.y),
                         (dock.right, dock.y), 2)
        font = pygame.font.SysFont("Segoe UI", 12)
        mx, my = pygame.mouse.get_pos()
        for name, label in (("properties", "Properties"), ("ai", "AI")):
            tab = self._dock_tabs_r[name]
            active = self.right_tab == name
            if active:
                pygame.draw.rect(self.screen, UI_PANEL_DARK, tab)
                pygame.draw.line(self.screen, ACCENT,
                                 (tab.x, tab.y + 1), (tab.right, tab.y + 1), 2)
            else:
                pygame.draw.rect(self.screen, BTN_HOVER if tab.collidepoint(mx, my) else BTN,
                                 tab)
            lbl = font.render(label, True, TEXT if active else TEXT_DIM)
            surface = self.screen
            surface.blit(lbl, (tab.centerx - lbl.get_width() // 2,
                               tab.centery - lbl.get_height() // 2))
        # Border between tab bar and the panel strip below it
        pygame.draw.line(self.screen, BORDER,
                         (dock.x, self._dock_tab_rect.bottom),
                         (dock.right, self._dock_tab_rect.bottom))
        # Collapse toggle
        tr = self._dock_toggle_r
        hover = tr.collidepoint(mx, my)
        pygame.draw.rect(self.screen, BTN_HOVER if hover else BTN, tr, border_radius=3)
        arrow = "▸" if self.properties.collapsed else "▾"
        ar = font.render(arrow, True, TEXT)
        self.screen.blit(ar, (tr.centerx - ar.get_width() // 2,
                              tr.centery - ar.get_height() // 2))

    def reset_panel_layout(self):
        """Forget the dragged splitter sizes and fall back to the defaults
        (F12). Useful when a panel has been dragged somewhere awkward."""
        self.panel_sizes = {"right_w": RIGHT_W, "console_h": CONSOLE_H,
                            "exp_h": None}
        self._drag_splitter = None
        self._recompute_layout()
        self.console.log("Panel layout reset to defaults", "info")

    # ─── Resizable panels ─────────────────────────────────────────────────────
    # Three draggable splitters sit between adjacent panels: "right" (the
    # viewport / explorer column), "exp" (explorer / properties), and
    # "console" (the body / console). A splitter whose neighbouring panel is
    # collapsed is simply not offered — there's no room to drag into.

    def splitter_rects(self):
        """Return {name: pygame.Rect} of the invisible grab strips between
        panels. Each strip is SPLITTER_GRAB thick on either side of the
        boundary so it's easy to hit without stealing clicks from the panels
        themselves."""
        r      = self.rects
        vp     = r["viewport"]
        exp    = r["explorer"]
        prop   = r["properties"]
        con    = r["console"]
        out    = {}

        if not (self.explorer.collapsed and self.properties.collapsed):
            out["right"] = pygame.Rect(vp.right - SPLITTER_GRAB, vp.y,
                                       SPLITTER_GRAB * 2, vp.height)
        if not self.explorer.collapsed and not self.properties.collapsed:
            out["exp"] = pygame.Rect(exp.x, exp.bottom - SPLITTER_GRAB,
                                     exp.width, SPLITTER_GRAB * 2)
        if not self.console.collapsed:
            out["console"] = pygame.Rect(con.x, con.y - SPLITTER_GRAB,
                                         con.width, SPLITTER_GRAB * 2)
        return out

    def splitter_at(self, pos):
        """Name of the splitter grab strip under `pos`, or None."""
        for name, rect in self.splitter_rects().items():
            if rect.collidepoint(pos):
                return name
        return None

    def _apply_splitter_drag(self, name, pos):
        """Set the panel size for `name` from a pointer position. The exact
        size is clamped inside compute_rects, so writing the raw value here
        is safe and keeps the splitter glued to the cursor."""
        if name == "right":
            # The right column's width IS the cursor's distance from the
            # window's right edge.
            self.panel_sizes["right_w"] = self.screen.get_width() - pos[0]
        elif name == "console":
            # The console's height IS the cursor's distance from the
            # window's bottom edge.
            self.panel_sizes["console_h"] = self.screen.get_height() - pos[1]
        elif name == "exp":
            # The explorer/properties split is absolute, so measure the
            # explorer height from the top of the body.
            self.panel_sizes["exp_h"] = pos[1] - self.rects["explorer"].y
        self._recompute_layout()

    def _update_splitter_hover(self, pos):
        """Track which splitter is under the cursor and reflect it in the
        mouse cursor, so it's discoverable that the gaps are draggable."""
        if self._drag_splitter:
            self._hover_splitter = self._drag_splitter
        else:
            self._hover_splitter = self.splitter_at(pos)

        name = self._hover_splitter
        if name not in SPLITTER_CURSORS:
            self._set_mouse_cursor(None)
        else:
            self._set_mouse_cursor(SPLITTER_CURSORS[name])

    def _set_mouse_cursor(self, cursor):
        """Set the mouse cursor, skipping the call when it's already correct.
        `cursor` is a pygame.SYSTEM_CURSOR_* constant, or None to go back to
        the normal arrow.

        Never pass None straight to set_cursor() — it reads a lone positional
        argument as a cursor *specification* and raises TypeError. Cursor
        feedback is cosmetic, so failures (headless, exotic backend) are
        swallowed rather than allowed to take down the editor."""
        if cursor == self._cursor_mode:
            return
        self._cursor_mode = cursor
        try:
            pygame.mouse.set_cursor(
                pygame.SYSTEM_CURSOR_ARROW if cursor is None else cursor)
        except Exception:
            pass

    def _draw_splitters(self):
        """Draw the grab strips: a hairline plus a small grip, brightened
        while hovered or dragged so they read as draggable."""
        for name, rect in self.splitter_rects().items():
            hot = name in (self._hover_splitter, self._drag_splitter)
            if name == "right":
                x = rect.centerx
                pygame.draw.line(self.screen, (255, 255, 255) if hot else BORDER_COLOR,
                                 (x, rect.y), (x, rect.bottom))
                cx, cy = x, rect.centery
            else:
                y = rect.centery
                pygame.draw.line(self.screen, (255, 255, 255) if hot else BORDER_COLOR,
                                 (rect.x, y), (rect.right, y))
                cx, cy = rect.centerx, y
            # Three grip dots, perpendicular to the divider's axis.
            for i in (-1, 0, 1):
                if name == "right":
                    pygame.draw.circle(self.screen, (190, 190, 190) if hot else (120, 120, 120),
                                       (cx, cy + i * 4), 1)
                else:
                    pygame.draw.circle(self.screen, (190, 190, 190) if hot else (120, 120, 120),
                                       (cx + i * 4, cy), 1)

    def _on_resize(self, w, h):
        self.screen = pygame.display.set_mode((w, h), pygame.RESIZABLE)
        self._recompute_layout()
        # Rebuild toolbar buttons so they scale to the new width
        try:
            self.toolbar.set_rect(self.rects["toolbar"])
        except Exception:
            self.toolbar._built  = False  # force button rebuild

    # ─── Fixed-canvas letterbox helpers ─────────────────────────────────────────
    # The game is always rendered at GAME_WIDTH x GAME_HEIGHT internally, then
    # scaled to fit whatever space the viewport panel actually has right now,
    # preserving aspect ratio (with letterbox bars if the panel's aspect ratio
    # doesn't match). This is why an object placed at canvas (100, 50) shows up
    # in the exact same relative spot whether you're editing here or playing
    # the exported project in the Launcher — see game_config.py for the why.

    def _compute_letterbox_rect(self):
        """Return (dest_rect, scale) — where the GAME_WIDTH x GAME_HEIGHT
        canvas should be drawn within the actual viewport panel, and by how
        much it's being scaled to fit."""
        vp = self.rects["viewport"]
        scale = min(vp.width / GAME_WIDTH, vp.height / GAME_HEIGHT)
        dw, dh = max(1, int(GAME_WIDTH * scale)), max(1, int(GAME_HEIGHT * scale))
        dx = vp.x + (vp.width  - dw) // 2
        dy = vp.y + (vp.height - dh) // 2
        return pygame.Rect(dx, dy, dw, dh), scale

    def _screen_to_canvas_pos(self, mx, my):
        """Convert a real screen mouse position into canvas-space (x, y).
        Returns None if the position is outside the letterboxed canvas
        area (i.e. in the black bars, or over a panel)."""
        dest_rect, scale = self._compute_letterbox_rect()
        if not dest_rect.collidepoint(mx, my) or scale <= 0:
            return None
        cx = (mx - dest_rect.x) / scale
        cy = (my - dest_rect.y) / scale
        return cx, cy

    def _route_ui_play_event(self, canvas_event):
        """Dispatch a (canvas-space) mouse event to every visible UI object,
        resolving panel-child layout rects against the fixed canvas."""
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
                    # Parent panel is hidden — its children shouldn't be
                    # clickable either, even if the child's OWN visible
                    # flag is still True (which it usually is, since
                    # hiding a panel is normally done by toggling the
                    # panel itself, not every child individually).
                    continue
                if panel:
                    prect = panel.get_screen_rect(self.CANVAS_RECT)
                    child_rects = panel.layout_children(
                        [ui_by_name[n] for n in panel.children if n in ui_by_name], prect)
                    obj_rect = child_rects.get(obj.name, obj.get_screen_rect(self.CANVAS_RECT))
                else:
                    obj_rect = obj.get_screen_rect(self.CANVAS_RECT)
            else:
                obj_rect = obj.get_screen_rect(self.CANVAS_RECT)
            result = obj.handle_play_event(canvas_event, obj_rect, self.scripts)
            if result:
                break

    def _on_vp_mousedown(self, event):
        canvas_pos = self._screen_to_canvas_pos(*event.pos)
        if canvas_pos is None:
            return   # click landed in the letterbox bars / outside the canvas
        mx, my = canvas_pos
        vp = self.CANVAS_RECT
        real_mx, real_my = event.pos   # raw screen coords, for context menu only

        if event.button == 3:
            from ui_objects import is_ui_type
            sel = self.world.selected
            has_world_sel = sel is not None and not is_ui_type(sel.object_type)
            self.ctx_menu.show(real_mx, real_my, self.world.selected is not None, has_world_sel); return
        if event.button == 2:
            self._panning = True; self._pan_last = event.pos; return
        if event.button == 4:
            self.renderer.zoom_at(mx, my, vp, 1.1); return
        if event.button == 5:
            self.renderer.zoom_at(mx, my, vp, 0.9); return

        if event.button == 1:
            wx, wy = self.renderer.screen_to_world(mx, my, vp)

            # UI objects (screen space) take priority
            ui_hit = self._hit_ui_object(mx, my, vp)
            if ui_hit:
                self.world.select(ui_hit)
                self.world._selected_comp = None
                if self.current_tool in ("Select", "Move"):
                    self._dragging    = True
                    self._ui_drag     = True
                    self._gesture_undo_snap = self.world.begin_undo_gesture()
                    self._drag_offset = (mx - ui_hit.x - vp.x,
                                         my - ui_hit.y - vp.y)
                elif self.current_tool == "Resize":
                    corner = self._hit_resize_handle_ui(mx, my, vp, ui_hit)
                    if corner:
                        self._resizing      = True
                        self._resize_corner = corner
                        self._ui_drag       = True
                        self._gesture_undo_snap = self.world.begin_undo_gesture()
                return

            # World objects
            if self.current_tool in ("Select", "Resize") and self.world.selected:
                from ui_objects import is_ui_type
                if not is_ui_type(self.world.selected.object_type):
                    corner = self._hit_resize_handle(mx, my, vp)
                    if corner:
                        self._resizing      = True
                        self._resize_corner = corner
                        self._ui_drag       = False
                        self._gesture_undo_snap = self.world.begin_undo_gesture()
                        if self.rig_editor.visible:
                            self.rig_editor.notify_manual_pose_edit()
                        return

            obj = self.world.select_at(wx, wy)
            if obj:
                self.world._selected_comp = None
                if self.current_tool in ("Select", "Move"):
                    self._dragging    = True
                    self._ui_drag     = False
                    self._gesture_undo_snap = self.world.begin_undo_gesture()
                    self._drag_offset = (wx - obj.x, wy - obj.y)
                    if self.rig_editor.visible:
                        self.rig_editor.notify_manual_pose_edit()
                elif self.current_tool == "Rotate":
                    self._rotating = True
                    self._gesture_undo_snap = self.world.begin_undo_gesture()
                    if self.rig_editor.visible:
                        self.rig_editor.notify_manual_pose_edit()
            else:
                self.world.deselect()

    def _hit_ui_object(self, mx, my, vp):
        """Return topmost visible UI object at screen pos, or None."""
        from ui_objects import is_ui_type
        ui_objs = [o for o in reversed(self.world.objects)
                   if is_ui_type(o.object_type) and o.visible]
        panels = [o for o in ui_objs if o.object_type == "UIPanel"]
        child_names = set()
        for p in panels:
            child_names.update(p.children)
        ui_by_name = {o.name: o for o in ui_objs}
        for obj in ui_objs:
            if obj.name in child_names:
                panel = next((p for p in panels if obj.name in p.children), None)
                if panel:
                    prect = panel.get_screen_rect(vp)
                    crects = panel.layout_children(
                        [ui_by_name[n] for n in panel.children if n in ui_by_name], prect)
                    r = crects.get(obj.name)
                    if r and r.collidepoint(mx, my):
                        return obj
            else:
                r = obj.get_screen_rect(vp)
                if r.collidepoint(mx, my):
                    return obj
        return None

    def _hit_resize_handle_ui(self, mx, my, vp, obj):
        """Resize handles for UI objects (screen space)."""
        r = obj.get_screen_rect(vp)
        corners = {"tl":(r.left,r.top),"tr":(r.right,r.top),
                   "bl":(r.left,r.bottom),"br":(r.right,r.bottom)}
        for name,(cx,cy) in corners.items():
            if abs(mx-cx)<=self._handle_r and abs(my-cy)<=self._handle_r:
                return name
        return None

    def _hit_resize_handle(self, sx, sy, vp):
        """Return corner name if mouse is near a resize handle, else None."""
        obj = self.world.selected
        if not obj:
            return None
        x1, y1 = self.renderer.world_to_screen(obj.x, obj.y, vp)
        x2, y2 = self.renderer.world_to_screen(obj.x + obj.width, obj.y + obj.height, vp)
        corners = {
            "tl": (x1, y1), "tr": (x2, y1),
            "bl": (x1, y2), "br": (x2, y2),
        }
        r = self._handle_r
        for name, (cx, cy) in corners.items():
            if abs(sx - cx) <= r and abs(sy - cy) <= r:
                return name
        return None

    def _on_mouseup(self, event):
        if event.button == 1:
            if self._dragging or self._resizing or self._rotating:
                self.world.end_undo_gesture(self._gesture_undo_snap)
            self._gesture_undo_snap = None
            self._dragging      = False
            self._resizing      = False
            self._resize_corner = None
            self._rotating      = False
            self._ui_drag       = False
        if event.button == 2:
            self._panning = False

    def _on_mousemotion(self, event):
        vp = self.CANVAS_RECT
        dest_rect, scale = self._compute_letterbox_rect()
        canvas_pos = self._screen_to_canvas_pos(*event.pos)

        # Scale screen-pixel mouse delta into canvas-pixel delta so panning
        # speed feels consistent regardless of how much the canvas is
        # currently being scaled to fit the viewport panel.
        dx = event.rel[0] / scale if scale else 0
        dy = event.rel[1] / scale if scale else 0

        if self._panning:
            self.renderer.pan(dx, dy); return

        if canvas_pos is None:
            # Mouse has moved outside the letterboxed canvas (into the bars)
            # — still let drags/resizes continue using the last valid pos
            # would be ideal, but clamping to canvas edges is simpler and
            # good enough: just skip this frame's position update.
            if pygame.mouse.get_pressed()[2] and not self.ctx_menu.visible:
                self.renderer.pan(dx, dy)
            return

        mx, my = canvas_pos

        if self._dragging and self.world.selected:
            obj = self.world.selected
            if self._ui_drag:
                new_x = float(mx - self._drag_offset[0] - vp.x)
                new_y = float(my - self._drag_offset[1] - vp.y)
                if self.world.snap_to_grid:
                    gs = self.world.grid_size
                    new_x = round(new_x/gs)*gs
                    new_y = round(new_y/gs)*gs
                obj.x = new_x; obj.y = new_y
            else:
                wx, wy = self.renderer.screen_to_world(mx, my, vp)
                self.world.move_selected(wx-self._drag_offset[0],
                                         wy-self._drag_offset[1])

        elif self._resizing and self.world.selected:
            obj = self.world.selected
            c   = self._resize_corner
            if self._ui_drag:
                r = obj.get_screen_rect(vp)
                if c == "tl":
                    dw=r.x-mx; dh=r.y-my
                    obj.x-=dw; obj.y-=dh
                    obj.width=max(8,obj.width+dw); obj.height=max(8,obj.height+dh)
                elif c == "tr":
                    obj.width=max(8,mx-r.x)
                    dh=r.y-my; obj.y-=dh; obj.height=max(8,obj.height+dh)
                elif c == "bl":
                    dw=r.x-mx; obj.x-=dw
                    obj.width=max(8,obj.width+dw); obj.height=max(8,my-r.y)
                elif c == "br":
                    obj.width=max(8,mx-r.x); obj.height=max(8,my-r.y)
            else:
                wx, wy = self.renderer.screen_to_world(mx, my, vp)
                if c=="tl":
                    dw=obj.x-wx; dh=obj.y-wy; obj.x=wx; obj.y=wy
                    obj.width=max(8,obj.width+dw); obj.height=max(8,obj.height+dh)
                elif c=="tr":
                    obj.width=max(8,wx-obj.x)
                    dh=obj.y-wy; obj.y=wy; obj.height=max(8,obj.height+dh)
                elif c=="bl":
                    dw=obj.x-wx; obj.x=wx; obj.width=max(8,obj.width+dw)
                    obj.height=max(8,wy-obj.y)
                elif c=="br":
                    obj.width=max(8,wx-obj.x); obj.height=max(8,wy-obj.y)

        elif self._rotating and self.world.selected:
            obj = self.world.selected
            wx, wy = self.renderer.screen_to_world(mx, my, vp)
            cx = obj.x + obj.width / 2
            cy = obj.y + obj.height / 2
            import math
            angle = math.degrees(math.atan2(wy - cy, wx - cx))
            mods = pygame.key.get_mods()
            if mods & pygame.KMOD_SHIFT:
                angle = round(angle / 15) * 15   # hold Shift to snap to 15° steps
            obj.rotation = angle

        if pygame.mouse.get_pressed()[2] and not self.ctx_menu.visible:
            self.renderer.pan(dx, dy)

    def _handle_keydown(self, event):
        mods = pygame.key.get_mods()
        ctrl = mods & pygame.KMOD_CTRL

        # F1 — global AI Assistant (docked panel). Handled before the focus
        # guard so it always works, even while a text field has focus.
        if event.key == pygame.K_F1:
            self._open_ai_tab()
            return

        # If any properties input field is focused, don't fire engine shortcuts.
        # The field's own handle_event already consumed the keystroke above.
        if self._any_input_focused():
            return

        if ctrl and event.key == pygame.K_z:
            if self.world.undo():
                self.console.log("Undo", "info")
        elif ctrl and event.key == pygame.K_y:
            if self.world.redo():
                self.console.log("Redo", "info")
        elif ctrl and event.key == pygame.K_c:
            # Copy selected object
            if self.world.selected:
                self._clipboard = self.world.selected
                self.console.log(f"Copied: {self.world.selected.name}", "info")
        elif ctrl and event.key == pygame.K_v:
            # Paste clipboard object
            if self._clipboard is not None:
                self.world._push_undo()
                new_obj = self._clipboard.copy()
                new_obj.x += 20
                new_obj.y += 20
                # Give it a unique name
                base = new_obj.name.replace("_copy", "")
                existing = {o.name for o in self.world.objects}
                candidate = base + "_copy"
                n = 2
                while candidate in existing:
                    candidate = f"{base}_copy{n}"
                    n += 1
                new_obj.name = candidate
                self.world.objects.append(new_obj)
                self.world.select(new_obj)
                self.console.log(f"Pasted: {new_obj.name}", "info")
        elif ctrl and event.key == pygame.K_d:
            obj = self.world.duplicate_selected()
            if obj:
                self.console.log(f"Duplicated → {obj.name}", "info")
        elif ctrl and event.key == pygame.K_e:
            self._export_exe()
        elif ctrl and event.key == pygame.K_g:
            mods = pygame.key.get_mods()
            if mods & pygame.KMOD_SHIFT:
                # Ungroup the selected Group
                if self.world.selected and self.world.selected.object_type == "Group":
                    members = self.world.ungroup(self.world.selected)
                    self.console.log(f"Ungrouped ({len(members)} objects)", "info")
                else:
                    self.console.log("Select a Group to ungroup", "warn")
            else:
                # Group everything multi-selected in the Explorer (Ctrl+Click
                # to add objects to the selection first), or just the single
                # selected object if nothing's multi-selected
                targets = list(self.explorer.multi_selected)
                if not targets and self.world.selected:
                    targets = [self.world.selected]
                g = self.world.group_objects(targets)
                if g:
                    self.explorer.multi_selected = set()
                    self.console.log(f"Grouped → {g.name} ({len(g.children)} objects)", "info")
                else:
                    self.console.log("Select objects to group (Ctrl+Click to multi-select)", "warn")
        elif ctrl and event.key == pygame.K_s:
            mods = pygame.key.get_mods()
            if mods & pygame.KMOD_SHIFT:
                # Capture the viewport NOW, before the modal panel covers it
                pending_thumb = self._capture_viewport_surface()
                self._pm_panel.open(
                    on_save=lambda name: self._save_as(name, pending_thumb),
                    on_load=lambda name: self._load_named(name),
                    on_new=self._create_new_project,
                    templates=NEW_PROJECT_TEMPLATES,
                )
            else:
                self._save_world()
        elif ctrl and event.key == pygame.K_o:
            mods = pygame.key.get_mods()
            if mods & pygame.KMOD_SHIFT:
                pending_thumb = self._capture_viewport_surface()
                self._pm_panel.open(
                    on_save=lambda name: self._save_as(name, pending_thumb),
                    on_load=lambda name: self._load_named(name),
                    on_new=self._create_new_project,
                    templates=NEW_PROJECT_TEMPLATES,
                )
            else:
                self._load_world()
        elif event.key == pygame.K_DELETE or event.key == pygame.K_BACKSPACE:
            if self.world.selected:
                name = self.world.selected.name
                self.world.delete_selected()
                self.console.log(f"Deleted: {name}", "warn")
        elif event.key == pygame.K_F5:
            self._toggle_play()
        elif event.key == pygame.K_F2:
            # Script editing is available in both edit and play modes;
            # ScriptRunner installs a successful save on the next frame.
            sel_comp = self.world._selected_comp
            if sel_comp is not None and self.world.selected:
                self.script_editor.open_component(
                    self.world.selected, sel_comp,
                    on_save_callback=lambda o,c: self.console.log(
                        f"Script saved for {o.name}/{c.name}", "info"))
            elif self.world.selected:
                self.script_editor.open(self.world.selected,
                                         on_save_callback=self._script_log_save)
        elif event.key == pygame.K_F3:
            if self.world.selected and not self.is_playing:
                if self.world.selected.object_type == "Sprite":
                    self.anim_editor.open(self.world.selected,
                                          on_save=lambda s: self.console.log(f"Anim saved: {s.name}", "info"))
                else:
                    self.console.log("Select a Sprite to edit animations (F3)", "warn")
        elif event.key == pygame.K_F4:
            if not self.is_playing:
                self._open_asset_browser_for_selection()
        elif event.key == pygame.K_F6:
            self.show_watch_panel = not self.show_watch_panel
            self.console.log(f"Watch panel: {'on' if self.show_watch_panel else 'off'}", "info")
        elif event.key == pygame.K_F7:
            if not self.is_playing:
                sel = self.world.selected
                if sel and sel.object_type == "Group":
                    self.rig_editor.open(sel, self.world)
                    self.console.log(f"Rig Editor open for {sel.name}", "info")
                else:
                    self.console.log("Select a Group to edit its rig (F7) — "
                                     "group objects first with Ctrl+G", "warn")
        elif event.key == pygame.K_F8:
            if not self.is_playing:
                sel = self.world.selected
                if sel and sel.object_type == "Tilemap":
                    self.tilemap_editor.open(
                        sel, on_save=lambda t: self.console.log(f"Tilemap edited: {t.name}", "info"))
                    self.console.log(f"Tilemap Painter open for {sel.name}", "info")
                else:
                    self.console.log("Select a Tilemap to paint (F8) — "
                                     "add one from the toolbar's Tiles button", "warn")
        elif event.key == pygame.K_F9:
            self.prefab_browser.visible = not self.prefab_browser.visible
            self.console.log(f"Prefab Browser: {'on' if self.prefab_browser.visible else 'off'}", "info")
        elif event.key == pygame.K_F10:
            if not self.is_playing:
                self.input_actions_panel.open(
                    self.input_actions,
                    on_change=lambda m: self.console.log("Input actions saved.", "info"))
                self.console.log("Input Actions editor open", "info")
        elif event.key == pygame.K_F11:
            self.show_debug_overlay = not self.show_debug_overlay
            self.console.log(f"Debug overlay: {'on' if self.show_debug_overlay else 'off'}  (F11)", "info")
        elif event.key == pygame.K_F12:
            self.reset_panel_layout()
        elif event.key == pygame.K_g:
            self.world.snap_to_grid = not self.world.snap_to_grid
            self.console.log(f"Snap to grid: {self.world.snap_to_grid}", "info")
        elif event.key == pygame.K_ESCAPE:
            self.ctx_menu.hide()
            self.world.deselect()

    # Properties that make sense to apply identically across a whole
    # multi-selection. Deliberately excludes "name" (must stay unique),
    # and x/y/width/height (inherently per-object — overwriting every
    # selected object to the same position/size would be destructive,
    # not useful; moving a multi-selection together is a viewport-drag
    # concern, not a Properties-panel one).
    BULK_SAFE_PROPS = {
        "color", "rotation", "z_index", "visible",
        "locked", "physics_enabled", "collidable", "shape",
    }

    def _bulk_apply_prop(self, prop, val):
        """After editing `prop` on the primary selected object, mirror
        that same change onto the rest of an active multi-selection (see
        ExplorerPanel.multi_selected) for properties where that makes
        sense. No-op when only one object is selected."""
        if prop not in self.BULK_SAFE_PROPS:
            return
        targets = self.explorer.multi_selected
        if len(targets) <= 1:
            return
        applied = 0
        for other in targets:
            if other is self.world.selected:
                continue
            if not hasattr(other, prop):
                continue
            self.properties._apply_prop(other, prop, val, world=self.world)
            applied += 1
        if applied:
            self.console.log(f"Applied {prop} to {applied} more selected object(s)", "info")

    def _any_input_focused(self):
        """Return True if any input field anywhere has focus, or any modal
        that owns the keyboard outright (script editor, animation editor,
        project manager) is open."""
        if self.script_editor.visible:
            return True
        if self.anim_editor.visible:
            return True
        if self._pm_panel.visible:
            return True
        if self.avatar_editor.visible:
            return True
        if self.avatar_animation_editor.visible:
            return True
        for field in self.properties.fields.values():
            if field.focused:
                return True
        for field in getattr(self.properties, "_comp_fields", {}).values():
            if hasattr(field, "focused") and field.focused:
                return True
        for field in getattr(self.properties, "_prop_fields", {}).values():
            if hasattr(field, "focused") and field.focused:
                return True
        if self.right_tab == "ai" and self.ai_panel.focused \
                and not self.properties.collapsed:
            return True
        if self.rig_editor.is_text_editing():
            return True
        if self.tilemap_editor.is_text_editing():
            return True
        if self.prefab_browser.is_text_editing():
            return True
        if self.input_actions_panel.is_text_editing():
            return True
        if self.asset_browser.is_text_editing():
            return True
        return False

    def _blur_properties_inputs(self):
        """Drop focus from every Properties-panel text field (explorer and
        component views), so _any_input_focused() doesn't keep withholding
        shortcuts after the user moves to another dock tab."""
        groups = (self.properties.fields.values(),
                  getattr(self.properties, "_comp_fields", {}).values(),
                  getattr(self.properties, "_prop_fields", {}).values())
        for fields in groups:
            for field in fields:
                if hasattr(field, "focused"):
                    field.focused = False

    def _ai_insert_code(self, code, mode="replace", target=""):
        """Insert code returned by the AI panel into a script — always
        explicit (the AI panel's Replace/Add buttons), never automatic.

        ``mode`` is "replace" (overwrite the whole target script) or "add"
        (append the code to its end). The target is resolved in order: a script
        the answer names with a ``TARGET:`` line, else the Script Editor that
        is already open, else the currently selected object's script. A named
        target is written directly and does NOT force the Script Editor open —
        the user never has to open the script first."""
        if not code or not code.strip():
            return

        verb = "Appended to" if mode == "add" else "Replaced"

        # 1. A script named by the AI answer (e.g. "TARGET: Player/Script").
        if target:
            resolved = self._resolve_ai_target(target)
            if resolved is not None:
                self._write_ai_script(code, mode, *resolved, label=f"'{target}'")
                self.console.log(f"{verb} '{target}' from AI", "info")
                return

        # 2. The script already open in the Script Editor.
        if self.script_editor.visible:
            self._apply_ai_code(code, mode)
            self.console.log(f"{verb} {self._editor_target_label()} from AI", "info")
            return

        # 3. The selected object's own script.
        sel = self.world.selected
        if sel is not None:
            self._write_ai_script(code, mode, sel, None, None)
            self.console.log(f"{verb} '{sel.name}' from AI", "info")
            return

        self.console.log(
            "Open a script (F2 / double-click in Explorer) or select an object to insert AI code",
            "warn")

    def _ai_apply_actions(self, actions):
        """Apply the AI answer's scene actions (create / set / add_script) to
        the live world — explicit (the Apply button), never automatic. Each
        action's outcome is logged to the console so a failed object reference
        is always visible."""
        actions = actions or []
        if not actions:
            return
        try:
            import ai_actions
        except Exception as e:
            self.console.log(f"[AI] could not load action runner: {e}", "error")
            return
        results = ai_actions.apply_actions(
            self.world, actions,
            log=lambda msg, level: self.console.log(msg, level))
        ok = sum(1 for ok_flag, _ in results if ok_flag)
        self.console.log(
            f"[AI] applied {ok}/{len(results)} scene action(s)",
            ("info" if ok else "warn") if ok < len(results) else "info")

    def _apply_ai_code(self, code, mode):
        """Write AI code into the open Script Editor buffer and apply it to
        the underlying script so it takes effect immediately."""
        if mode == "add":
            self.script_editor.append_code(code)
        else:
            self.script_editor.replace_script(code)
        self.script_editor._apply()

    def _write_ai_script(self, code, mode, obj, comp, ws, label=None):
        """Route AI code to a specific script (obj main / obj component / world
        script) and apply it. If the Script Editor already shows that exact
        script, edit its buffer in place so the user sees the change; otherwise
        write silently without popping the editor open."""
        ed = self.script_editor
        target_obj = ws if ws is not None else obj
        if ed.visible and getattr(ed, "obj", None) is target_obj \
                and getattr(ed, "_comp", None) is comp:
            self._apply_ai_code(code, mode)
            return
        if obj is not None:
            self.world.select(obj)
        if ws is not None:
            ed.open(ws, on_save_callback=lambda o: self.console.log(
                f"World script saved: {o.name}", "info"))
        elif comp is not None:
            ed.open_component(obj, comp, on_save_callback=lambda o, c: self.console.log(
                f"Script saved for {o.name}/{c.name}", "info"))
        else:
            ed.open(obj, on_save_callback=self._script_log_save)
        ed.visible = False        # don't force the editor open just to insert
        self._apply_ai_code(code, mode)

    def _editor_target_label(self):
        """'Name/Component' (or just 'Name') for what the Script Editor edits."""
        ed = self.script_editor
        name = getattr(getattr(ed, "obj", None), "name", None) or "script"
        comp = getattr(ed, "_comp", None)
        return f"{name}/{comp.name}" if comp is not None else name

    def _resolve_ai_target(self, target):
        """Resolve a ``TARGET:`` answer line to ``(obj, comp, ws)`` without
        opening anything. Accepts ``ObjectName/ScriptName``, ``ObjectName``
        (main script or world script), or ``__world__/WorldScriptName``.
        Returns None when nothing matches."""
        target = (target or "").strip()
        if not target:
            return None

        if "/" in target:
            obj_name, comp_name = (p.strip() for p in target.split("/", 1))
            if obj_name == "__world__":
                ws = next((w for w in self.world.world_scripts if w.name == comp_name), None)
                return (None, None, ws) if ws is not None else None
            obj = next((o for o in self.world.objects if o.name == obj_name), None)
            if obj is None or not hasattr(obj, "components"):
                return None
            comp = obj.components.get(comp_name)
            return (obj, comp, None) if comp is not None else None

        ws = next((w for w in self.world.world_scripts if w.name == target), None)
        if ws is not None:
            return (None, None, ws)
        obj = next((o for o in self.world.objects if o.name == target), None)
        return (obj, None, None) if obj is not None else None

    def _open_ai_tab(self):
        """Open the AI Assistant docked panel (toolbar AI button / F1).
        Un-collapses the right dock if it's tucked away and switches focus
        to the AI tab so typing goes straight into the question box."""
        if self.properties.collapsed:
            self.properties.collapsed = False
            self._recompute_layout()
        self.right_tab = "ai"
        self.ai_panel.focused = True
        self._blur_properties_inputs()
        self.console.log(
            "AI Assistant — ask about the engine, your scene, or console errors",
            "info")

    def _sync_key_repeat(self):
        """Turn OS-level key-repeat on while any text field (or a modal
        that's really just a text editor, like the script/animation
        editors or the project-name box) has focus, so holding Backspace,
        Delete, an arrow key, or any character key keeps acting instead of
        requiring repeated presses. Turned back off the rest of the time
        so it doesn't make ordinary engine shortcuts (undo, delete
        selected, nudge, ...) auto-repeat just from being held down."""
        active = self._any_input_focused()
        if active and not self._key_repeat_on:
            pygame.key.set_repeat(400, 30)   # 400ms initial delay, 30ms/repeat
            self._key_repeat_on = True
        elif not active and self._key_repeat_on:
            pygame.key.set_repeat()          # back to single-fire only
            self._key_repeat_on = False

    def _open_asset_browser_for_selection(self, tab=None):
        """Open the Asset Library targeting whatever makes sense for the
        current selection: a Sprite's image (and animation clips), a
        UIImage's image, a UIButton/UIPanel's custom background texture
        (bg_image_path), a font_name field on any UI object with one,
        and an AudioSource component's audio file if the selection has
        one. Any tab without a valid target for the current selection
        still works for browsing/importing/favoriting — it just can't
        assign anything until something appropriate is selected.

        ``tab`` optionally jumps straight to a tab (the Script Editor opens
        the library on "Scripts" when its 📦 Assets button / F4 is used)."""
        sel = self.world.selected
        targets = {}
        if sel is not None:
            from ui_objects import is_ui_type
            if sel.object_type == "Sprite":
                targets["image"] = (sel, "image_path")
                targets["sprite"] = sel
            elif sel.object_type == "UIImage":
                targets["image"] = (sel, "image_path")
            elif sel.object_type in ("UIButton", "UIPanel"):
                targets["image"] = (sel, "bg_image_path")
            if is_ui_type(getattr(sel, "object_type", "")) and hasattr(sel, "font_name"):
                targets["font"] = (sel, "font_name")
            if hasattr(sel, "components") and hasattr(sel.components, "get_by_type"):
                audio_comp = sel.components.get_by_type("AudioSource")
                if audio_comp:
                    targets["audio"] = (audio_comp, "audio_path")

        def _on_assign(obj, attr, value):
            self.console.log(f"Assigned {attr} = {value}  →  {getattr(obj, 'name', obj)}", "info")

        def _on_place_prefab(name):
            vp = self.CANVAS_RECT
            cx, cy = self.renderer.screen_to_world(vp.centerx, vp.centery, vp)
            self.world._push_undo()
            obj = self.prefabs.instantiate(name, self.world, cx, cy)
            if obj:
                self.console.log(f"Placed prefab instance: {obj.name}", "info")

        def _on_insert_script(text):
            text = (text or "").replace("\r\n", "\n").replace("\r", "\n").rstrip("\n")
            if not text:
                return
            if self.script_editor.visible:
                self.script_editor._insert_text(text)
                self.console.log(
                    f"Inserted snippet into {self._editor_target_label()} — "
                    f"click Apply (Ctrl+S) to save.", "info")
                return
            # No editor open: insert into the selected object's script
            # instead of refusing. The editor opens on that object with the
            # snippet in place, so the user never has to open the script by
            # hand before using the library.
            sel = self.world.selected
            if sel is None:
                self.console.log(
                    "Select an object first (or open a script in the Script "
                    "Editor), then click Insert.", "warn")
                return
            comp = self.world._selected_comp
            comps = getattr(sel, "components", None)
            if comp is not None and (comps is None or comp not in comps):
                comp = None        # stale selection from another object
            self._open_editor_with_snippet(sel, comp, text)
            self.asset_browser.close()
            self.console.log(
                f"Inserted snippet into {self._editor_target_label()} — "
                f"click Apply (Ctrl+S) to save.", "info")

        self.asset_browser.open(
            targets=targets, world=self.world, prefab_manager=self.prefabs,
            on_assign=_on_assign, on_place_prefab=_on_place_prefab,
            on_insert_script=_on_insert_script, tab=tab)

    def _open_editor_with_snippet(self, obj, comp, text):
        """Open the Script Editor on `obj` (or `comp`) with `text` inserted.

        When the target has no saved code yet, the snippet replaces the
        starter template so the editor doesn't mix template code with the
        snippet; otherwise it is appended below the existing code."""
        ed = self.script_editor
        if comp is not None:
            existing = getattr(comp, "script", "")
            ed.open_component(obj, comp, on_save_callback=lambda o, c: self.console.log(
                f"Script saved for {o.name}/{c.name}", "info"))
        else:
            existing = getattr(obj, "script", "")
            ed.open(obj, on_save_callback=self._script_log_save)
        if not (existing or "").strip():
            ed.replace_script(text)
        else:
            ed.append_code(text)

    def _handle_toolbar(self, action):
        if action in ("Select", "Move", "Rotate", "Resize"):
            self.current_tool = action
            self.toolbar.current_tool = action
            self.console.log(f"Tool: {action}", "info")
        elif action == "Add Part":
            vp = self.CANVAS_RECT
            cx, cy = self.renderer.screen_to_world(vp.centerx, vp.centery, vp)
            obj = self.world.add_part(cx - 50, cy - 25)
            self.console.log(f"Added: {obj.name}", "info")
        elif action == "Add Sprite":
            vp = self.CANVAS_RECT
            cx, cy = self.renderer.screen_to_world(vp.centerx, vp.centery, vp)
            obj = self.world.add_sprite(cx - 32, cy - 32)
            self.console.log(f"Added: {obj.name}", "info")
        elif action == "Delete":
            if self.world.selected:
                name = self.world.selected.name
                self.world.delete_selected()
                self.console.log(f"Deleted: {name}", "warn")
        elif action == "Dup":
            obj = self.world.duplicate_selected()
            if obj:
                self.console.log(f"Duplicated → {obj.name}", "info")
        elif action == "Add UIBtn":
            sel = self.world.selected
            panel_name = sel.name if sel and sel.object_type == "UIPanel" else None
            obj = self.world.add_ui_button(20, 20, parent_panel=panel_name)
            self.console.log(f"Added UI Button: {obj.name}" + (f" → {panel_name}" if panel_name else ""), "info")
        elif action == "Add UILbl":
            sel = self.world.selected
            panel_name = sel.name if sel and sel.object_type == "UIPanel" else None
            obj = self.world.add_ui_label(20, 60, parent_panel=panel_name)
            self.console.log(f"Added UI Label: {obj.name}" + (f" → {panel_name}" if panel_name else ""), "info")
        elif action == "Add UIBar":
            sel = self.world.selected
            panel_name = sel.name if sel and sel.object_type == "UIPanel" else None
            obj = self.world.add_ui_bar(20, 100, parent_panel=panel_name)
            self.console.log(f"Added UI Bar: {obj.name}" + (f" → {panel_name}" if panel_name else ""), "info")
        elif action == "Add UIImg":
            sel = self.world.selected
            panel_name = sel.name if sel and sel.object_type == "UIPanel" else None
            obj = self.world.add_ui_image(20, 20, parent_panel=panel_name)
            self.console.log(f"Added UI Image: {obj.name}", "info")
        elif action == "Add UISld":
            sel = self.world.selected
            panel_name = sel.name if sel and sel.object_type == "UIPanel" else None
            obj = self.world.add_ui_slider(20, 20, parent_panel=panel_name)
            self.console.log(f"Added UI Slider: {obj.name}", "info")
        elif action == "Add UIInp":
            sel = self.world.selected
            panel_name = sel.name if sel and sel.object_type == "UIPanel" else None
            obj = self.world.add_ui_input(20, 20, parent_panel=panel_name)
            self.console.log(f"Added UI Input: {obj.name}", "info")
        elif action == "Add UICheck":
            sel = self.world.selected
            panel_name = sel.name if sel and sel.object_type == "UIPanel" else None
            obj = self.world.add_ui_checkbox(20, 20, parent_panel=panel_name)
            self.console.log(f"Added UI Checkbox: {obj.name}", "info")
        elif action == "Add UIDrop":
            sel = self.world.selected
            panel_name = sel.name if sel and sel.object_type == "UIPanel" else None
            obj = self.world.add_ui_dropdown(20, 20, parent_panel=panel_name)
            self.console.log(f"Added UI Dropdown: {obj.name}", "info")
        elif action == "Add UIPanel":
            obj = self.world.add_ui_panel(20, 20)
            obj.title = obj.name
            self.console.log(f"Added UI Panel: {obj.name}", "info")
        elif action == "Add Tile":
            vp = self.CANVAS_RECT
            cx, cy = self.renderer.screen_to_world(vp.centerx, vp.centery, vp)
            obj = self.world.add_tilemap(cx - 320, cy - 240)
            self.console.log(f"Added: {obj.name}  (edit tile_data via script: "
                             f"self.set_tile(col,row,id))", "info")
        elif action == "Snap":
            self.world.snap_to_grid = not self.world.snap_to_grid
            self.console.log(f"Snap to grid: {self.world.snap_to_grid}", "info")
        elif action == "Assets":
            self._open_asset_browser_for_selection()
        elif action == "Anim":
            sel = self.world.selected
            if sel and sel.object_type == "Sprite":
                self.anim_editor.open(sel,
                                       on_save=lambda s: self.console.log(f"Anim saved: {s.name}", "info"))
            else:
                self.console.log("Select a Sprite first to edit animations", "warn")
        elif action == "Save":
            self._save_world()
        elif action == "Load":
            self._load_world()
        elif action == "Avatar":
            self.avatar_editor.open(profile=self.renderer.avatar_profile,
                                    world=self.world,
                                    on_save=self._auto_save_on_play)
        elif action == "Avatar Anim":
            self.avatar_animation_editor.open(self.world, self.renderer.avatar_profile)
        elif action == "Play":
            self._start_play()
        elif action == "Stop":
            self._stop_play()
        # ── Row 3 — actions that used to be keyboard-only shortcuts ────────────
        elif action == "Undo":
            if self.world.undo():
                self.console.log("Undo", "info")
        elif action == "Redo":
            if self.world.redo():
                self.console.log("Redo", "info")
        elif action == "Copy":
            if self.world.selected:
                self._clipboard = self.world.selected
                self.console.log(f"Copied: {self.world.selected.name}", "info")
        elif action == "Paste":
            if self._clipboard is not None:
                self.world._push_undo()
                new_obj = self._clipboard.copy()
                new_obj.x += 20
                new_obj.y += 20
                base = new_obj.name.replace("_copy", "")
                existing = {o.name for o in self.world.objects}
                candidate = base + "_copy"
                n = 2
                while candidate in existing:
                    candidate = f"{base}_copy{n}"
                    n += 1
                new_obj.name = candidate
                self.world.objects.append(new_obj)
                self.world.select(new_obj)
                self.console.log(f"Pasted: {new_obj.name}", "info")
            else:
                self.console.log("Nothing copied yet", "warn")
        elif action == "Deselect":
            self.ctx_menu.hide()
            self.world.deselect()
        elif action == "Group":
            targets = list(self.explorer.multi_selected)
            if not targets and self.world.selected:
                targets = [self.world.selected]
            g = self.world.group_objects(targets)
            if g:
                self.explorer.multi_selected = set()
                self.console.log(f"Grouped → {g.name} ({len(g.children)} objects)", "info")
            else:
                self.console.log("Select objects to group (Ctrl+Click to multi-select)", "warn")
        elif action == "Ungroup":
            if self.world.selected and self.world.selected.object_type == "Group":
                members = self.world.ungroup(self.world.selected)
                self.console.log(f"Ungrouped ({len(members)} objects)", "info")
            else:
                self.console.log("Select a Group to ungroup", "warn")
        elif action == "Script":
            sel_comp = self.world._selected_comp
            if sel_comp is not None and self.world.selected:
                self.script_editor.open_component(
                    self.world.selected, sel_comp,
                    on_save_callback=lambda o, c: self.console.log(
                        f"Script saved for {o.name}/{c.name}", "info"))
            elif self.world.selected:
                self.script_editor.open(self.world.selected,
                                         on_save_callback=self._script_log_save)
            else:
                self.console.log("Select an object first to edit its script", "warn")
        elif action == "Rig":
            if not self.is_playing:
                sel = self.world.selected
                if sel and sel.object_type == "Group":
                    self.rig_editor.open(sel, self.world)
                    self.console.log(f"Rig Editor open for {sel.name}", "info")
                else:
                    self.console.log("Select a Group to edit its rig — "
                                     "group objects first with the Group button", "warn")
        elif action == "TilePaint":
            if not self.is_playing:
                sel = self.world.selected
                if sel and sel.object_type == "Tilemap":
                    self.tilemap_editor.open(
                        sel, on_save=lambda t: self.console.log(f"Tilemap edited: {t.name}", "info"))
                    self.console.log(f"Tilemap Painter open for {sel.name}", "info")
                else:
                    self.console.log("Select a Tilemap to paint — "
                                     "add one from the toolbar's Tiles button", "warn")
        elif action == "Prefabs":
            self.prefab_browser.visible = not self.prefab_browser.visible
            self.console.log(f"Prefab Browser: {'on' if self.prefab_browser.visible else 'off'}", "info")
        elif action == "InputActions":
            if not self.is_playing:
                self.input_actions_panel.open(
                    self.input_actions,
                    on_change=lambda m: self.console.log("Input actions saved.", "info"))
                self.console.log("Input Actions editor open", "info")
        elif action == "Watch":
            self.show_watch_panel = not self.show_watch_panel
            self.console.log(f"Watch panel: {'on' if self.show_watch_panel else 'off'}", "info")
        elif action == "AI":
            self._open_ai_tab()
        elif action == "Projects":
            pending_thumb = self._capture_viewport_surface()
            self._pm_panel.open(
                on_save=lambda name: self._save_as(name, pending_thumb),
                on_load=lambda name: self._load_named(name),
                on_new=self._create_new_project,
                templates=NEW_PROJECT_TEMPLATES,
            )
        elif action == "Export":
            self._export_exe()

    def _export_exe(self):
        """One-click standalone .exe build for the open project (toolbar
        Export / Ctrl+E). Runs PyInstaller in the background and streams its
        output to the Output console; on success reveals the build folder."""
        name = self._current_project
        if not name:
            self.console.log("Save the project first (Ctrl+S), then click Export.", "warn")
            return
        if self.is_playing:
            self._stop_play()
        self._save_world()
        self.console.log(f"📦 Exporting '{name}' as a standalone game…", "info")
        threading.Thread(target=self._export_worker, args=(name,), daemon=True).start()

    def _export_worker(self, name):
        from export import ExportError, export_project, reveal
        try:
            exe = export_project(name, log=lambda line: self.console.log(line))
        except ExportError as e:
            self.console.log(f"❌ Export failed: {e}", "error")
            return
        except Exception as e:  # defensive — the worker must never die silently
            self.console.log(f"❌ Export failed: {e}", "error")
            return
        self.console.log(f"✅ Done! Exported to {exe}", "info")
        try:
            reveal(exe)
        except Exception:
            pass

    def _toggle_particle_preview(self, obj, comp, world=None):
        """Toggle live particle emission on the selected Particles component
        while in edit mode, so effects can be tuned without pressing Play."""
        if not obj or not comp or comp.comp_type != "Particles":
            return
        if self.is_playing:
            self.console.log("Stop Play before previewing particles.", "warn")
            return
        world = world or self.world
        if self._particle_preview == (obj, comp):
            self._particle_preview = None
            self._clear_all_particles(world)
            self.console.log("Particle preview stopped.", "info")
            return
        self._particle_preview = (obj, comp)
        self._clear_all_particles(world)
        comp.clear()
        comp.play()
        self.console.log(f"▶ Previewing particles on '{obj.name}/{comp.name}'.", "info")

    def _clear_all_particles(self, world=None):
        for o in (world or self.world).objects:
            for c in getattr(o, "components", []):
                if c.comp_type == "Particles":
                    c.clear()

    def _update_particle_preview(self, dt):
        """Edit-mode step: only the previewed emitter advances, all other
        particle components stay empty so the viewport isolates the effect."""
        if not self._particle_preview or self.is_playing:
            return
        pobj, pcomp = self._particle_preview
        for o in self.world.objects:
            for c in getattr(o, "components", []):
                if c.comp_type == "Particles" and c is not pcomp:
                    c.clear()
        try:
            pcomp.update(dt, pobj, self.world)
        except Exception as e:
            self.console.log(f"Particle preview error: {e}", "error")
            self._particle_preview = None

    def _handle_context_action(self, action, pos):
        vp = self.CANVAS_RECT
        canvas_pos = self._screen_to_canvas_pos(*pygame.mouse.get_pos())
        if canvas_pos is None:
            canvas_pos = (vp.centerx, vp.centery)
        mx, my = canvas_pos
        wx, wy = self.renderer.screen_to_world(mx, my, vp)
        if action == "Add Part":
            obj = self.world.add_part(wx - 50, wy - 25)
            self.console.log(f"Added: {obj.name}", "info")
        elif action == "Add Sprite":
            obj = self.world.add_sprite(wx - 32, wy - 32)
            self.console.log(f"Added: {obj.name}", "info")
        elif action == "Copy":
            if self.world.selected:
                self._clipboard = self.world.selected
                self.console.log(f"Copied: {self.world.selected.name}", "info")
        elif action == "Paste":
            if self._clipboard is not None:
                self.world._push_undo()
                new_obj = self._clipboard.copy()
                # Paste at right-click world position
                new_obj.x = wx
                new_obj.y = wy
                base = new_obj.name.replace("_copy", "")
                existing = {o.name for o in self.world.objects}
                candidate = base + "_copy"
                n = 2
                while candidate in existing:
                    candidate = f"{base}_copy{n}"
                    n += 1
                new_obj.name = candidate
                self.world.objects.append(new_obj)
                self.world.select(new_obj)
                self.console.log(f"Pasted: {new_obj.name}", "info")
        elif action == "Duplicate":
            obj = self.world.duplicate_selected()
            if obj:
                self.console.log(f"Duplicated → {obj.name}", "info")
        elif action == "Delete":
            if self.world.selected:
                name = self.world.selected.name
                self.world.delete_selected()
                self.console.log(f"Deleted: {name}", "warn")
        elif action == "Add Health Bar":
            sel = self.world.selected
            if sel:
                bar = self.world.add_health_bar_for(sel)
                if bar:
                    self.console.log(f"Added: {bar.name}  (attached above {sel.name})", "info")
        elif action == "Add Dialogue Box":
            sel = self.world.selected
            if sel:
                panel = self.world.add_dialogue_box_for(sel)
                if panel:
                    self.console.log(
                        f"Added: {panel.name}  (attached above {sel.name}, hidden by "
                        f"default — toggle {panel.name}.visible from a script to show it)",
                        "info")
        elif action == "Save as Prefab":
            self._save_selected_as_prefab()

    # ─── Play Mode ────────────────────────────────────────────────────────────

    def _auto_save_on_play(self):
        """Quietly save the current named project right before Play
        starts, so pressing Play always leaves your latest edits safely
        on disk too — same target Ctrl+S/the Save button already uses.

        Deliberately a no-op if nothing's been saved as a named project
        yet this session (self._current_project is None): popping a
        "Save As" dialog here would interrupt the "just let me test
        this" flow Play is supposed to be. Auto-save only switches on
        AFTER the very first manual save (Ctrl+S, Save button, Save As,
        or loading an existing project) — from that point on, every
        subsequent Play press keeps that named project current on disk
        automatically, with no further action needed."""
        if not self._current_project:
            return
        ok = self._pm.save_project(self._current_project, self.world, overwrite=True)
        if ok:
            self.console.log(f"💾 Auto-saved: {self._current_project}", "info")
        else:
            self.console.log("⚠ Auto-save failed", "warn")

    def _start_play(self):
        if self.is_playing:
            return
        # If script editor is open, apply it before snapshotting so the
        # script is included in the snapshot and won't be lost on restore.
        if self.script_editor.visible:
            self.script_editor._apply()
            self.script_editor.close()
        if self.rig_editor.visible:
            self.rig_editor.close()
        self._auto_save_on_play()
        self._play_snapshot = self.world.create_play_snapshot()
        self._particle_preview = None   # editor preview never survives into Play
        # Name tags are part of the in-game avatar look; reset pose state so
        # every Play session starts facing the camera.
        self.renderer.show_avatar_names = True
        self.renderer.reset_avatar_state()
        self.is_playing = True
        self.toolbar.is_playing = True
        # The scene owns its gravity (top-down projects save 0); the physics
        # engine keeps its own 800.0 default, so hand it over on every start.
        self.physics.set_gravity(getattr(self.world, "gravity_x", 0.0),
                                 getattr(self.world, "gravity", 800.0))
        self.physics.start()
        self.tweens.start()
        self.timers.start()
        from game_state import GameState
        self.game_state = GameState()   # fresh shared state every Play press
        from time_tracker import TimeTracker
        self.time_tracker = TimeTracker()
        from audio import AudioManager
        self.audio_mgr = AudioManager()
        self.network_mgr = NetworkManager(log_fn=self._script_log)
        self.network_mgr.bind(self.world, self.scripts)
        # Register physics engine and world in builtins so scripts can reach them
        import builtins as _bt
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
        _bt._engine_scene_data = None
        _bt._engine_scene_switch_data = None
        self._scene_switch_pending = False
        self.world.input_locked = False
        # Reset velocities — UI objects have read-only velocity stubs so we skip them
        for obj in self.world.objects:
            try:
                obj.velocity_x = 0.0
                obj.velocity_y = 0.0
            except AttributeError:
                pass
        # Reset spawner components
        for obj in self.world.objects:
            for comp in getattr(obj, "components", []):
                if comp.comp_type == "Spawner":
                    comp.reset()
                if comp.comp_type == "Particles":
                    comp.reset()

        # Start scripts
        self.scripts.start(self.world)
        self.world.scripts = self.scripts   # visible runtime status before Play
        # Apply component start effects
        for obj in self.world.objects:
            for comp in getattr(obj, "components", []):
                if comp.comp_type == "AudioSource" and comp.enabled and comp.play_on_start:
                    comp.play()
                if comp.comp_type == "PhysicsBody" and comp.enabled:
                    obj.physics_enabled = True   # auto-enable physics
        # Reset all UI button states
        for obj in self.world.ui_objects_only():
            if hasattr(obj, 'reset_state'):
                obj.reset_state()
        self.console.log("▶ Game started", "info")

    def _stop_play(self):
        if not self.is_playing:
            return
        self.is_playing = False
        self.toolbar.is_playing = False
        self.renderer.show_avatar_names = False
        self.renderer.reset_avatar_state()
        self.physics.stop()
        self.tweens.stop()
        self.timers.stop()
        self.scripts.stop()
        self.world.scripts = None
        if hasattr(self, "audio_mgr") and self.audio_mgr:
            self.audio_mgr.reset()
        if hasattr(self, "network_mgr") and self.network_mgr:
            self.network_mgr.reset()
        import builtins as _bt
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
        # Reset any pending/lingering scene handoff state on Stop
        _bt._engine_scene_switch_request = None
        _bt._engine_scene_data = None
        _bt._engine_scene_switch_data = None
        # Cancel any in-editor particle preview and clear leftover particles
        # so nothing frozen-on-screen leaks from a stopped Play session.
        self._particle_preview = None
        for obj in self.world.objects:
            for comp in getattr(obj, "components", []):
                if comp.comp_type == "Particles":
                    comp.reset()
        # Reset all UI button states
        for obj in self.world.ui_objects_only():
            if hasattr(obj, 'reset_state'):
                obj.reset_state()
        if self._play_snapshot:
            self.world.restore_play_snapshot(self._play_snapshot)
            self._play_snapshot = None
        # Reset renderer to a neutral view (camera object position pre-play)
        cam = next((o for o in self.world.objects if o.object_type == "Camera"), None)
        if cam:
            self.renderer.cam_x = cam.x
            self.renderer.cam_y = cam.y
            self.renderer.zoom  = cam.zoom
        self.console.log("⏹ Game stopped — world reset", "info")

    def _save_runtime_changes(self):
        """Make the current Play-mode state the state restored on Stop.

        The pre-save editor world becomes one undo entry, keeping a live
        tuning pass deliberate and reversible instead of a hidden side
        effect of running the game.
        """
        if not self.is_playing or not self._play_snapshot:
            return
        self.world._undo_stack.append(self._play_snapshot)
        if len(self.world._undo_stack) > self.world._max_history:
            self.world._undo_stack.pop(0)
        self.world._redo_stack.clear()
        self._play_snapshot = self.world.create_play_snapshot()
        self.console.log("Saved live runtime changes — Undo restores the pre-play scene", "info")

    def _toggle_play(self):
        if self.is_playing:
            self._stop_play()
        else:
            self._start_play()

    # ─── Save / Load ──────────────────────────────────────────────────────────

    def _save_as(self, name, thumb=None):
        """Save the current world as a named project and remember it as
        the active project, so the next quick-save (Ctrl+S) goes straight
        to it instead of prompting again."""
        if thumb is not None:
            self._capture_thumbnail(name, thumb)
        ok = self._pm.save_project(name, self.world, overwrite=True)
        if ok:
            self._current_project = name
            self.console.log(f"Saved project: {name}", "info")
        else:
            self.console.log(f"❌ Failed to save project: {name}", "error")
        return ok

    def _create_new_project(self, name, template_key):
        """Create a fresh project from a template builder (Blank / Coin Dash /
        Skyfall Platformer) and save it under NAME, so Play works immediately
        and the next Ctrl+S targets it. Stops Play first if it's running."""
        entry = next((t for t in NEW_PROJECT_TEMPLATES if t["key"] == template_key),
                     NEW_PROJECT_TEMPLATES[0])
        if self.is_playing:
            self._stop_play()
        self.world = entry["build"]()
        self._current_project = name
        ok = self._pm.save_project(name, self.world, overwrite=True)
        if ok:
            thumb_fn = entry.get("thumb")
            if thumb_fn:
                try:
                    thumb_fn(self.world, self._pm.thumbnail_path(name))
                except Exception as e:
                    self.console.log(f"Thumbnail for '{name}' failed: {e}", "warn")
            self.console.log(f"Created project: {name}  [{entry['label']}]", "info")
        else:
            self.console.log(f"❌ Failed to create project: {name}", "error")
        return ok

    def _load_named(self, name):
        """Load a named project and remember it as the active project."""
        ok = self._pm.load_project(name, self.world)
        if ok:
            self._current_project = name
            self.console.log(f"Loaded project: {name}", "info")
        else:
            self.console.log(f"❌ Failed to load project: {name}", "error")
        return ok

    def _save_world(self):
        """Quick-save (Ctrl+S / the Save button). Saves straight to the
        current named project if one's open. If nothing's been saved as a
        named project yet this session, prompts for a name ONCE (like
        "Save As") — every save before this fix went to the same single
        world.json, so there was no way to keep more than one project."""
        if self._current_project:
            ok = self._pm.save_project(self._current_project, self.world, overwrite=True)
            if ok:
                self.console.log(f"💾 Saved: {self._current_project}", "info")
            else:
                self.console.log("❌ Save failed", "error")
        else:
            pending_thumb = self._capture_viewport_surface()
            self._pm_panel.open(
                on_save=lambda name: self._save_as(name, pending_thumb),
                on_load=lambda name: self._load_named(name),
            )

    def _load_world(self):
        if os.path.exists("world.json"):
            if self.world.load("world.json"):
                self.console.log("📂 World loaded from world.json", "info")
            else:
                self.console.log("❌ Load failed — invalid file", "error")
        else:
            self.console.log("❌ world.json not found", "error")

    # ─── Update ───────────────────────────────────────────────────────────────

    def _autosave_check(self, dt):
        """Periodically save the open project (edit mode only) with a
        rotating backup kept on disk, so hours of work can't be lost to a
        crash or an accidental bad edit. See ProjectManager.autosave."""
        if self.is_playing or not self._current_project:
            self._last_autosave = pygame.time.get_ticks()
            return
        last = getattr(self, "_last_autosave", None)
        if last is None:
            self._last_autosave = pygame.time.get_ticks()
            return
        if (pygame.time.get_ticks() - last) / 1000.0 < Engine.AUTOSAVE_INTERVAL:
            return
        self._last_autosave = pygame.time.get_ticks()
        if self._pm.autosave(self._current_project, self.world, Engine.AUTOSAVE_BACKUPS):
            self.console.log(f"💾 Autosaved: {self._current_project}", "info")
        else:
            self.console.log("⚠️  Autosave failed", "warn")

    def _dispatch_world_click(self, canvas_pos, button, down):
        """Fire on_mouse_down/on_mouse_up/on_click on the topmost world object
        (not a UI element) under the cursor, using world-space coordinates so
        it works correctly regardless of camera pan/zoom."""
        if canvas_pos is None:
            return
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
        script, regardless of whether the click landed on a UI element,
        a world object, or empty space. Unlike on_click/on_mouse_down/
        on_mouse_up (all object-specific — only the object actually
        under the cursor gets them), this always fires, on every script
        — the way to do "click anywhere" behavior: dismissing a menu,
        closing a dropdown when you click outside it, a "tap anywhere to
        start" title screen, etc. x/y are in canvas-space, the same
        coordinate system as self.x/self.y and UI element positions
        (matches input.mouse_x/mouse_y, not input.mouse_world_x/y)."""
        if canvas_pos is None:
            return
        cx, cy = canvas_pos
        if down:
            self.scripts.call_fn("on_global_click", button, cx, cy)
        else:
            self.scripts.call_fn("on_global_click_up", button, cx, cy)

    def _update(self, dt):
        self._dt = dt
        # Apply any finished AI answer even if the user switched tabs while
        # the request was in flight (the worker thread just stashes a result).
        self.ai_panel.poll()
        # Cascade parent/child transform inheritance every frame — during
        # Play this also happens inside physics.update(), but editor-mode
        # dragging/rotating/resizing a parent needs it here too so children
        # visibly follow in real time even when nothing is playing.
        if not self.is_playing:
            self.world.sync_all_hierarchies()
            self._update_particle_preview(dt)
        if self.rig_editor.visible:
            self.rig_editor.update(dt, self.world)
        self.avatar_animation_editor.update(dt)
        if self.is_playing:
            # Feed the mouse's canvas-space and world-space position to
            # scripts (input.mouse_x/y, input.mouse_world_x/y) before
            # they run this frame — computed the same way viewport click
            # dispatch already is, via the letterbox + camera transform.
            mx, my = pygame.mouse.get_pos()
            canvas_pos = self._screen_to_canvas_pos(mx, my)
            world_pos = None
            if canvas_pos is not None:
                world_pos = self.renderer.screen_to_world(canvas_pos[0], canvas_pos[1], self.CANVAS_RECT)
            self.scripts.input.set_mouse_transform(canvas_pos, world_pos)
            # Networking runs on real time, not time.scale — pausing/
            # slow-mo-ing gameplay shouldn't also stall the connection.
            if hasattr(self, "network_mgr") and self.network_mgr:
                self.network_mgr.update(dt)
            # time.scale (default 1.0) lets scripts pause (0) or slow-mo
            # (0.5) the whole game — every subsystem uses the SAME scaled
            # dt so physics/tweens/timers stay in sync with on_update(dt).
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
        """Handle world.restart() / world.quit() calls from scripts."""
        import builtins as _bt
        if getattr(_bt, "_engine_quit_request", False):
            _bt._engine_quit_request = False
            self._stop_play()
            return
        if getattr(_bt, "_engine_restart_request", False):
            _bt._engine_restart_request = False
            if self._current_project:
                # Reloads the named project fresh and restarts everything —
                # same machinery world.load_scene() uses.
                self._switch_scene(self._current_project)
                return
            # No named project — restore the pre-play snapshot and restart
            # everything fresh, same net effect as Stop then Play again.
            if self._play_snapshot:
                self.world.restore_play_snapshot(self._play_snapshot)
                self.physics.set_gravity(getattr(self.world, "gravity_x", 0.0),
                                         getattr(self.world, "gravity", 800.0))
                self.physics.stop();  self.physics.start()
            self.tweens.stop();   self.tweens.start()
            self.timers.stop();   self.timers.start()
            self.time_tracker.reset()
            from game_state import GameState
            self.game_state = GameState()
            _bt._engine_game  = self.game_state
            _bt._engine_world = self.world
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
            self.world.scripts = self.scripts
            for obj in self.world.objects:
                for comp in getattr(obj, "components", []):
                    if comp.comp_type == "AudioSource" and comp.enabled and comp.play_on_start:
                        comp.play()
                    if comp.comp_type == "PhysicsBody" and comp.enabled:
                        obj.physics_enabled = True
            for obj in self.world.ui_objects_only():
                if hasattr(obj, "reset_state"):
                    obj.reset_state()
            self._play_snapshot = self.world.create_play_snapshot()
            self.console.log("↺ Scene restarted", "info")

    def _check_scene_switch(self):
        """Handle world.load_scene(name, loading_time). With no delay the
        switch happens immediately (unchanged behavior); with a delay,
        counts down while _draw() shows a loading overlay, THEN switches."""
        import builtins as _bt
        if not getattr(self, "_scene_switch_pending", False):
            name = getattr(_bt, "_engine_scene_switch_request", None)
            if not name:
                return
            _bt._engine_scene_switch_request = None
            delay = getattr(_bt, "_engine_scene_switch_delay", 0.0) or 0.0
            if delay <= 0:
                self._switch_scene(name)
                return
            self._scene_switch_pending = True
            self._scene_switch_timer   = 0.0
            self._scene_switch_delay   = delay
            self._scene_switch_target  = name
            return
        # Counting down through the loading screen
        self._scene_switch_timer += getattr(self, "_dt", 0.016)
        if self._scene_switch_timer >= self._scene_switch_delay:
            self._scene_switch_pending = False
            self._switch_scene(self._scene_switch_target)

    def _draw_loading_overlay(self):
        """Full-canvas loading screen, drawn while _scene_switch_pending
        is True (see _check_scene_switch). Customize via world.loading_text
        / world.loading_bg from a script before calling load_scene()."""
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
        """Cinematic black bars top/bottom — toggled by world.letterbox_enabled."""
        if not self.world.letterbox_enabled:
            return
        h = surf.get_height()
        bar_h = max(1, int(h * self.world.letterbox_ratio))
        pygame.draw.rect(surf, (0, 0, 0), (0, 0, surf.get_width(), bar_h))
        pygame.draw.rect(surf, (0, 0, 0), (0, h - bar_h, surf.get_width(), bar_h))

    def _switch_scene(self, project_name):
        """Load a different project into the current world and restart
        physics/scripts/timers/tweens for it, without leaving Play mode.
        Triggered by a script calling world.load_scene(name)."""
        ok = self._pm.load_project(project_name, self.world)
        if not ok:
            self.console.log(f"❌ Scene '{project_name}' not found", "error")
            return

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

        import builtins as _bt
        _bt._engine_world = self.world
        # Hand the freshest scene off to its scripts: anything queued by the
        # previous scene's world.load_scene(name, data=...) is now the new
        # scene's world.scene_data (available immediately in on_start()).
        _bt._engine_scene_data = getattr(_bt, "_engine_scene_switch_data", None)
        _bt._engine_scene_switch_data = None

        self.scripts.start(self.world)
        self.world.scripts = self.scripts
        for obj in self.world.objects:
            for comp in getattr(obj, "components", []):
                if comp.comp_type == "AudioSource" and comp.enabled and comp.play_on_start:
                    comp.play()
                if comp.comp_type == "PhysicsBody" and comp.enabled:
                    obj.physics_enabled = True
        for obj in self.world.ui_objects_only():
            if hasattr(obj, "reset_state"):
                obj.reset_state()

        # Scene switches shouldn't be undoable back into the previous scene,
        # and the old play snapshot no longer matches this world.
        self._play_snapshot = self.world.create_play_snapshot()
        self.console.log(f"▶ Scene switched to '{project_name}'", "info")

    def _update_camera(self, dt):
        """Find the active Camera object and sync the renderer to it.
        Uses the FIXED canvas size, not the panel-constrained viewport,
        so camera deadzone/follow behavior is identical in the Studio
        and in the Launcher regardless of window size."""
        cam = next((o for o in self.world.objects if o.object_type == "Camera"), None)
        if cam is None:
            return
        cam_x, cam_y, zoom = cam.update(dt, self.world, GAME_WIDTH, GAME_HEIGHT)
        self.renderer.cam_x = cam_x
        self.renderer.cam_y = cam_y
        self.renderer.zoom  = max(self.renderer.min_zoom,
                                   min(self.renderer.max_zoom, zoom))
        self.world._play_cam_x = self.renderer.cam_x
        self.world._play_cam_y = self.renderer.cam_y
        self.world._play_zoom  = self.renderer.zoom

    def _capture_viewport_surface(self):
        """Grab the current game canvas (NOT the screen) and scale it to
        thumbnail size. Capturing from self.game_surface directly — rather
        than screenshotting the panel-constrained, letterboxed area of the
        actual window — gives a full-fidelity thumbnail with no scaling
        artifacts, and one that exactly matches what the Launcher will
        show. Call this BEFORE opening any modal overlay (like the Project
        Manager), since the modal is drawn on self.screen, not the canvas,
        so this is actually now immune to that old bug by construction —
        but doing it early is still good practice."""
        try:
            return pygame.transform.smoothscale(self.game_surface.copy(), (320, 200))
        except Exception as e:
            self.console.log(f"Thumbnail capture failed: {e}", "warn")
            return None

    def _capture_thumbnail(self, name, surface=None):
        """Save a thumbnail for the named project. If a pre-captured surface
        is passed in (taken before a modal opened), use that — otherwise
        grab a fresh one right now."""
        thumb = surface if surface is not None else self._capture_viewport_surface()
        if thumb is None:
            return
        self._pm.save_thumbnail(name, thumb)

    def _script_log_save(self, obj):
        self.console.log(f"Script applied to {obj.name}", "info")

    def _handle_console_jump(self, jump_target):
        """Clicking a jumpable error/warning in the Console opens the
        Script Editor for the object (or component, or World Script) it
        came from, with the cursor placed right on the failing line."""
        obj_name, comp_name, line_no = jump_target
        if line_no is None:
            return
        if self.is_playing:
            self.console.log("Stop Play before jumping to a script error.", "warn")
            return

        if obj_name == "__world__":
            ws = next((w for w in self.world.world_scripts if w.name == comp_name), None)
            if ws is None:
                self.console.log(f"World Script '{comp_name}' no longer exists.", "warn")
                return
            self.script_editor.open(ws, on_save_callback=lambda o: self.console.log(
                f"World script saved: {o.name}", "info"))
            self.script_editor.goto_line(line_no)
            return

        if obj_name == "__behavior__":
            behavior = next((item for item in self.world.behaviors
                             if item.name == comp_name), None)
            if behavior is None:
                self.console.log(f"Behavior '{comp_name}' no longer exists.", "warn")
                return
            self.script_editor.open(behavior, on_save_callback=lambda o: self.console.log(
                f"Behavior saved: {o.name}", "info"))
            self.script_editor.goto_line(line_no)
            return

        obj = next((o for o in self.world.objects if o.name == obj_name), None)
        if obj is None:
            self.console.log(f"'{obj_name}' no longer exists in this scene.", "warn")
            return

        if comp_name:
            comp = obj.components.get(comp_name) if hasattr(obj, "components") else None
            if comp is None:
                self.console.log(f"Component '{comp_name}' on {obj_name} no longer exists.", "warn")
                return
            if comp.comp_type == "Behavior":
                behavior = next((item for item in self.world.behaviors
                                 if item.name == comp.behavior_name), None)
                if behavior is None:
                    self.console.log(f"Behavior '{comp.behavior_name}' no longer exists.", "warn")
                    return
                self.script_editor.open(behavior, on_save_callback=lambda o: self.console.log(
                    f"Behavior saved: {o.name}", "info"))
            else:
                self.script_editor.open_component(
                    obj, comp, on_save_callback=lambda o, c: self.console.log(
                        f"Script saved for {o.name}/{c.name}", "info"))
        else:
            self.script_editor.open(obj, on_save_callback=self._script_log_save)
        self.world.select(obj)
        self.script_editor.goto_line(line_no)

    # ─── Prefabs ──────────────────────────────────────────────────────────────

    def _handle_prefab_browser_result(self, result):
        """Process whatever PrefabBrowserPanel.handle_event() returned."""
        if result is None or result == "close":
            return
        if isinstance(result, tuple):
            action, name = result
            if action == "start_drag":
                self._dragging_prefab = name
            elif action == "place":
                vp = self.CANVAS_RECT
                cx, cy = self.renderer.screen_to_world(vp.centerx, vp.centery, vp)
                self.world._push_undo()
                obj = self.prefabs.instantiate(name, self.world, cx, cy)
                if obj:
                    self.console.log(f"Placed prefab instance: {obj.name}", "info")
            elif action == "update":
                n = self.prefabs.update_instances(name, self.world)
                self.console.log(f"Updated {n} instance(s) of prefab '{name}'", "info")
            elif action == "delete":
                self.prefabs.delete_prefab(name)
                self.console.log(f"Deleted prefab: {name}  (placed instances are unaffected)", "warn")

    def _save_selected_as_prefab(self):
        """Save the current selection (context-menu 'Save as Prefab').
        The source object itself becomes an instance of the new prefab,
        same as Unity's "make prefab from scene object" behavior."""
        sel = self.world.selected
        if not sel:
            return
        base = sel.name
        name = base
        n = 1
        while self.prefabs.exists(name):
            n += 1
            name = f"{base}_{n}"
        self.prefabs.save_prefab(name, self.world, sel)
        sel.prefab_name = name
        sel.prefab_overrides = {}
        sel.prefab_member_key = None
        member_map = {}
        by_name = {o.name: o for o in self.world.objects}
        for cname in getattr(sel, "children", []) or []:
            child = by_name.get(cname)
            if child is not None:
                child.prefab_name = name
                child.prefab_member_key = cname
                child.prefab_overrides = {}
                member_map[cname] = cname
        sel.prefab_member_map = member_map
        self.properties._rebuild_fields(sel)
        self.prefab_browser.visible = True
        self.console.log(f"Saved prefab: {name}  (drag it from the Prefab Browser — F9)", "info")

    # ─── Draw ─────────────────────────────────────────────────────────────────

    def _draw(self):
        self.screen.fill(BG_COLOR)
        vp   = self.rects["viewport"]
        fps  = self.clock.get_fps()
        dt   = getattr(self, "_dt", 0.016)

        # ── Render the game at its FIXED canvas resolution ────────────────────
        # This is the same surface/size the Launcher renders to, so anything
        # placed here lines up exactly when played outside the Studio.
        self.game_surface.fill(BG_COLOR)
        # Draw at 2x pixel density while retaining the original logical canvas
        # coordinates. Temporarily scale camera zoom and the viewport rect;
        # restore zoom immediately so editor navigation/input remain unchanged.
        render_scale = self._render_scale
        render_vp = self._render_canvas_rect
        old_zoom = self.renderer.zoom
        self.renderer.zoom = old_zoom * render_scale
        try:
            import ui_objects as _ui_objects
            _ui_objects.set_ui_render_scale(render_scale)
            self.renderer.draw_grid(self.game_surface, render_vp, self.world.grid_size)
            self.renderer.draw_objects(self.game_surface, render_vp, self.world,
                                       self.world.selected if not self.is_playing else None,
                                       dt=dt,
                                       selected_comp=(self.world._selected_comp
                                                      if not self.is_playing else None),
                                       editor_mode=not self.is_playing)
            if self.is_playing:
                self.renderer.draw_play_overlay(self.game_surface, render_vp)
            self._draw_letterbox(self.game_surface)
            if self._scene_switch_pending:
                self._draw_loading_overlay()
            if self.is_playing:
                fx = getattr(self.world, "screen_fx", None)
                if fx is not None:
                    fx.draw(self.game_surface, render_vp)
        finally:
            self.renderer.zoom = old_zoom
            _ui_objects.set_ui_render_scale(1)

        # ── Downsample the high-density canvas to the viewport ────────────────
        dest_rect, scale = self._compute_letterbox_rect()
        pygame.draw.rect(self.screen, UI_PANEL_DARK, vp)   # letterbox bar color
        scaled = pygame.transform.smoothscale(self.game_surface, dest_rect.size)
        self.screen.blit(scaled, dest_rect.topleft)

        # Outline the actual game canvas edge distinctly from the panel area,
        # so it's clear what players will actually see vs. unused editor space
        pygame.draw.rect(self.screen, UI_ACCENT_DARK, dest_rect, 1)
        pygame.draw.rect(self.screen, BORDER_COLOR, vp, 1)

        # ── Runtime watch panel (F6) — live game/save state during Play ───────
        if self.is_playing and self.show_watch_panel:
            draw_watch_panel(self.screen, vp, self.game_state, self.save_data)

        # ── Debug / profiler overlay (F11) — perf + world stats ─────────────────
        if self.show_debug_overlay:
            draw_debug_overlay(self.screen, vp, self)

        # ── Error banner — dismissible strip for the latest script/engine
        # error, drawn on top of the viewport so a crash is never missed
        # even if the Output console isn't visible/scrolled to it ──────────
        banner = self.console.current_error_banner()
        if banner:
            text, count = banner
            self._error_banner_rect = draw_error_banner(self.screen, vp, text, count)
        else:
            self._error_banner_rect = None

        # ── Right panels ──────────────────────────────────────────────────────
        self.explorer.draw(self.screen, self.world)
        self._draw_dock_tabs()
        # When the dock is tucked away only its tab/toggle strip remains —
        # skip the (now zero-height) panel body underneath.
        if not self.properties.collapsed:
            sel_comp = self.world._selected_comp
            if self.right_tab == "ai":
                self.ai_panel.draw(self.screen, world=self.world,
                                   console=self.console,
                                   selected=self.world.selected)
            else:
                self.properties.particle_preview_active = self._particle_preview is not None
                if sel_comp is not None and self.world.selected:
                    self.properties.draw_component(
                        self.screen, self.world.selected, sel_comp,
                        world=self.world, is_playing=self.is_playing)
                else:
                    self.properties.draw(self.screen, self.world.selected,
                                         is_playing=self.is_playing, world=self.world)

        # ── Toolbar ───────────────────────────────────────────────────────────
        self.toolbar.draw(self.screen, fps, self.world.snap_to_grid)

        # ── Console ───────────────────────────────────────────────────────────
        if self.rig_editor.visible:
            self.rig_editor.draw(self.screen, self.rects["console"])
        else:
            self.console.draw(self.screen)

        # ── Splitters — drawn over the panels, under the floating overlays ──
        self._draw_splitters()

        # ── Prefab Browser — floating non-modal dock over the viewport ─────────
        self.prefab_browser.draw(self.screen, self.prefabs)

        # ── Drag ghost while dragging a prefab card onto the viewport ──────────
        if self._dragging_prefab:
            mx, my = pygame.mouse.get_pos()
            font = pygame.font.SysFont("Segoe UI", 12)
            label = font.render(f"🧩 {self._dragging_prefab}", True, (230, 220, 255))
            pad = 6
            bg_rect = pygame.Rect(mx + 12, my + 12, label.get_width() + pad * 2, label.get_height() + pad * 2)
            bg = pygame.Surface(bg_rect.size, pygame.SRCALPHA)
            bg.fill((60, 40, 90, 220))
            self.screen.blit(bg, bg_rect.topleft)
            pygame.draw.rect(self.screen, (170, 130, 255), bg_rect, 1, border_radius=4)
            self.screen.blit(label, (bg_rect.x + pad, bg_rect.y + pad))

        # ── Context menu (drawn last — on top) ────────────────────────────────
        self.ctx_menu.draw(self.screen)

        # ── Script editor overlay (topmost) ───────────────────────────────────
        self.script_editor.draw(self.screen)
        self.asset_browser.draw(self.screen)
        self.anim_editor.draw(self.screen)
        self.tilemap_editor.draw(self.screen)
        self.input_actions_panel.draw(self.screen)
        self._pm_panel.draw(self.screen)
        self.avatar_editor.draw(self.screen)
        self.avatar_animation_editor.draw(self.screen)

        pygame.display.flip()


# ─── Entry Point ──────────────────────────────────────────────────────────────

if __name__ == "__main__":
    engine = Engine()
    engine.run()
