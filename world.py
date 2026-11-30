"""
world.py — Object management and scene graph
Handles adding, removing, selecting, and serializing objects.
"""

import json
import copy
import math
from typing import Any, ClassVar, Dict, List, Optional, Tuple

from objects import Part, Sprite, Camera, GameObject, object_from_dict
from vector import json_safe_default

# Scene gravity when a project doesn't say otherwise. Kept in sync with
# physics.GRAVITY; imported lazily-ish (by value) so world.py stays free of a
# physics import at module load.
DEFAULT_GRAVITY = 800.0


class WorldScript:
    """
    A script that isn't attached to any object — for global game logic
    and variables (a game manager, wave/level state, score tracking,
    anything that doesn't belong to one specific Part/Sprite/UI object).

    Lives in World.world_scripts, managed from the "World Scripts"
    section at the top of the Explorer panel. Runs its own on_start /
    on_update / on_keydown / on_key_up, same as an object's script, and
    can declare its own prop()-style variables (stored on World.props,
    shown in the World Scripts panel).
    """
    _id_counter: ClassVar[int] = 0

    def __init__(self, name: str = "WorldScript", script: str = "") -> None:
        WorldScript._id_counter += 1
        self.id: int = WorldScript._id_counter
        self.name: str = name
        self.script: str = script
        self.enabled: bool = True
        # Cosmetic — lets ui._make_template() pick a World-appropriate
        # template when this is opened in the Script Editor.
        self.object_type: str = "World"

    def to_dict(self) -> dict:
        return {"name": self.name, "script": self.script, "enabled": self.enabled}

    @classmethod
    def from_dict(cls, d: dict) -> "WorldScript":
        w = cls(name=d.get("name", "WorldScript"), script=d.get("script", ""))
        w.enabled = d.get("enabled", True)
        if "id" in d:
            w.id = d["id"]
        return w

    def copy(self) -> "WorldScript":
        import copy as _copy
        return _copy.deepcopy(self)


class BehaviorAsset(WorldScript):
    """Reusable script asset stored in the project and attached by name."""

    def __init__(self, name: str = "Behavior", script: str = "") -> None:
        super().__init__(name=name, script=script)
        self.object_type = "Behavior"

    @classmethod
    def from_dict(cls, d: dict) -> "BehaviorAsset":
        behavior = cls(name=d.get("name", "Behavior"), script=d.get("script", ""))
        behavior.enabled = d.get("enabled", True)
        if "id" in d:
            behavior.id = d["id"]
        return behavior


class World:
    """Manages the entire scene: all objects, selection state, undo/redo history."""
    
    def __init__(self) -> None:
        self.objects: List[Any] = []   # flat list of all GameObjects + UI objects
        self.selected: Optional["GameObject"] = None   # currently selected object
        self._selected_comp: Any = None   # currently selected component (or None)
        # Per-scene gravity, in px/s^2. Mirrors PhysicsEngine.gravity, which is
        # the value the physics loop actually integrates, and is what scripts
        # read and write through world.gravity. It lives here as well so the
        # setting is part of the scene: it gets saved with the project and is
        # applied to the physics engine when Play starts. A top-down scene sets
        # 0; a platformer leaves it at the 800.0 default.
        self.gravity: float = DEFAULT_GRAVITY
        # Horizontal gravity is additive; keeping `gravity` as the vertical
        # component preserves every existing project and script.
        self.gravity_x: float = 0.0
        # Recognized Player objects use the local user's persistent avatar.
        # None = automatic (an avatar is used whenever a player object exists,
        # i.e. the creator named/tagged one); True/False are explicit per-project
        # overrides saved with the project.
        self.use_player_avatar: Optional[bool] = None
        # Avatar rig clips are project data. They use a virtual rig, so a
        # creator can animate the character before placing a Player object.
        self.avatar_animations: List[dict] = []
        # Project translations: language code -> key -> translated string.
        self.language: str = "en"
        self.translations: Dict[str, Dict[str, str]] = {}
        # Runtime-only override for cutscenes and scripted avatar actions.
        # Empty name means the renderer chooses Idle/Walk automatically.
        self.avatar_animation_override: str = ""
        self.avatar_animation_loop: Optional[bool] = None
        self.avatar_animation_play_id: int = 0
        self._dialogue_choice_panel_name: Optional[str] = None
        self._dialogue_choice_values: Dict[str, str] = {}
        # ScriptRunner active during Play (engine sets this on start/stop)
        # — lets the Explorer/properties surface live script status.
        self.scripts: Any = None
        self._undo_stack: List[str] = []   # list of world snapshots for undo
        self._redo_stack: List[str] = []
        self._max_history: int = 50

        # World Scripts — scripts not attached to any object (see
        # WorldScript above), plus the prop()-declared variables they
        # use ("world variables" — same {value,type,label,default} shape
        # as GameObject.props, just scoped to the whole world instead).
        self.world_scripts: List[WorldScript] = []    # list of WorldScript
        self.behaviors: List[BehaviorAsset] = []      # reusable script assets
        self.props: Dict[str, Any] = {}

        # Snap-to-grid settings
        self.snap_to_grid: bool = False
        self.grid_size: int = 20

        # Loading screens — shown during a world.load_scene(name, loading_time)
        # transition. See engine.py's _check_scene_switch()/_draw_loading_overlay().
        self.loading_screen_text: str = "Loading..."
        self.loading_screen_bg: Tuple[int, int, int] = (12, 12, 18)

        # Cutscenes — two small, general-purpose primitives scripts build
        # cutscenes out of (see the Scripting Guide for the full pattern):
        #   input_locked     — a convention flag; YOUR player-control
        #                       script should check `if not world.input_locked:`
        #                       before handling movement, so a cutscene can
        #                       cleanly take control away and hand it back.
        #   letterbox_enabled — black cinematic bars top/bottom of the canvas.
        self.input_locked: bool = False
        self.letterbox_enabled: bool = False
        self.letterbox_ratio: float = 0.12   # fraction of canvas height per bar

        # Add default camera
        cam = Camera(name="Camera", x=0, y=0)
        self.objects.append(cam)

    def add_translation(self, language: str, key: str, text: str) -> None:
        """Add or replace one project translation."""
        language = str(language).strip().lower()
        if not language or not key:
            return
        self.translations.setdefault(language, {})[str(key)] = str(text)

    def translate(self, key: str, default=None, **values) -> str:
        """Return a translated string, falling back to default or the key."""
        text = self.translations.get(self.language, {}).get(str(key))
        if text is None:
            text = self.translations.get("en", {}).get(str(key))
        if text is None:
            text = str(key) if default is None else str(default)
        try:
            return text.format(**values) if values else text
        except (KeyError, ValueError):
            return text

    def set_language(self, language: str) -> bool:
        """Switch language and refresh UI labels/buttons bound to translation keys."""
        language = str(language).strip().lower()
        if not language:
            return False
        self.language = language
        for obj in self.objects:
            key = getattr(obj, "text_key", "")
            if key:
                obj.text = self.translate(key, getattr(obj, "default_text", obj.text))
        return True

    def localize_ui(self, object_name: str, key: str, default=None) -> bool:
        """Bind a text UI object to a translation key."""
        obj = next((o for o in self.objects if o.name == object_name), None)
        if obj is None or not hasattr(obj, "text"):
            return False
        obj.text_key = str(key)
        obj.default_text = str(obj.text if default is None else default)
        obj.text = self.translate(obj.text_key, obj.default_text)
        return True

    # ─── Selection ────────────────────────────────────────────────────────────

    def select(self, obj: Any) -> None:
        self.selected = obj

    def deselect(self) -> None:
        self.selected = None
        self._selected_comp = None

    def play_avatar_animation(self, name: str, loop: Optional[bool] = None) -> bool:
        """Play one of this project's avatar clips, optionally as a loop."""
        name = str(name)
        if not any(str(clip.get("name", "")) == name
                   for clip in self.avatar_animations):
            raise ValueError(f"No player avatar animation named {name!r}")
        self.avatar_animation_override = name
        self.avatar_animation_loop = None if loop is None else bool(loop)
        self.avatar_animation_play_id += 1
        return True

    def stop_avatar_animation(self) -> None:
        """Return the player avatar to automatic Idle/Walk animation."""
        self.avatar_animation_override = ""
        self.avatar_animation_loop = None
        self.avatar_animation_play_id += 1

    def select_at(self, wx: float, wy: float) -> Optional["GameObject"]:
        """Select topmost object at world position (wx, wy). Returns object or None."""
        # iterate in reverse z_index order (highest on top)
        candidates = [o for o in self.objects if self.is_effectively_visible(o) and not o.locked]
        candidates.sort(key=lambda o: o.z_index, reverse=True)
        for obj in candidates:
            if obj.contains_point(wx, wy):
                self.select(obj)
                return obj
        self.deselect()
        return None

    # ─── Add / Remove ─────────────────────────────────────────────────────────

    def add_object(self, obj: Any) -> Any:
        """Add an object to the world and push undo snapshot."""
        self._push_undo()
        self.objects.append(obj)
        self.select(obj)
        return obj

    def add_part(self, x: float = 200, y: float = 200) -> "GameObject":
        count = sum(1 for o in self.objects if o.object_type == "Part")
        p = Part(name=f"Part{count + 1}", x=x, y=y)
        return self.add_object(p)

    def add_sprite(self, x: float = 200, y: float = 200) -> "GameObject":
        count = sum(1 for o in self.objects if o.object_type == "Sprite")
        s = Sprite(name=f"Sprite{count + 1}", x=x, y=y)
        return self.add_object(s)

    # ── World Scripts (not attached to any object) ───────────────────────────

    def add_world_script(self, name: Optional[str] = None) -> WorldScript:
        """Create a new World Script and add it to the list. Returns it."""
        self._push_undo()
        n = len(self.world_scripts) + 1
        ws = WorldScript(name=name or f"WorldScript{n}")
        self.world_scripts.append(ws)
        return ws

    def remove_world_script(self, ws: WorldScript) -> None:
        if ws in self.world_scripts:
            self._push_undo()
            self.world_scripts.remove(ws)

    def rename_world_script(self, ws: WorldScript, name: str) -> bool:
        name = str(name).strip()
        if ws not in self.world_scripts or not name:
            return False
        if any(item is not ws and item.name == name for item in self.world_scripts):
            return False
        if ws.name != name:
            self._push_undo()
            ws.name = name
        return True

    def add_behavior(self, name: Optional[str] = None) -> BehaviorAsset:
        """Create an empty reusable Behavior asset in this project."""
        self._push_undo()
        n = len(self.behaviors) + 1
        behavior = BehaviorAsset(name=name or f"Behavior{n}")
        self.behaviors.append(behavior)
        return behavior

    def remove_behavior(self, behavior: BehaviorAsset) -> None:
        if behavior in self.behaviors:
            self._push_undo()
            self.behaviors.remove(behavior)

    def rename_behavior(self, behavior: BehaviorAsset, name: str) -> bool:
        name = str(name).strip()
        if behavior not in self.behaviors or not name:
            return False
        if any(item is not behavior and item.name == name for item in self.behaviors):
            return False
        old_name = behavior.name
        if old_name != name:
            self._push_undo()
            behavior.name = name
            for obj in self.objects:
                for component in getattr(obj, "components", []):
                    if (getattr(component, "comp_type", None) == "Behavior"
                            and component.behavior_name == old_name):
                        component.behavior_name = name
        return True

    def add_tilemap(self, x: float = 0, y: float = 0, columns: int = 20,
                    rows: int = 15, tile_size: int = 32) -> "GameObject":
        from objects import Tilemap
        count = sum(1 for o in self.objects if o.object_type == "Tilemap")
        t = Tilemap(name=f"Tilemap{count + 1}", x=x, y=y,
                    columns=columns, rows=rows, tile_size=tile_size)
        return self.add_object(t)

    # ── UI Objects ────────────────────────────────────────────────────────────

    def add_ui_button(self, x=20, y=20, parent_panel=None):
        from ui_objects import UIButton
        count = sum(1 for o in self.objects if o.object_type == "UIButton")
        b = UIButton(name=f"Button{count+1}", x=x, y=y)
        if parent_panel:
            b.parent_panel = parent_panel
        obj = self.add_object(b)
        if parent_panel:
            panel = next((o for o in self.objects if o.name == parent_panel and o.object_type == "UIPanel"), None)
            if panel:
                panel.add_child(obj.name)
        return obj

    def add_ui_label(self, x=20, y=20, parent_panel=None):
        from ui_objects import UILabel
        count = sum(1 for o in self.objects if o.object_type == "UILabel")
        lb = UILabel(name=f"Label{count+1}", x=x, y=y)
        lb.text = f"Label{count+1}"
        if parent_panel:
            lb.parent_panel = parent_panel
        obj = self.add_object(lb)
        if parent_panel:
            panel = next((o for o in self.objects if o.name == parent_panel and o.object_type == "UIPanel"), None)
            if panel:
                panel.add_child(obj.name)
        return obj

    def add_ui_bar(self, x=20, y=20, parent_panel=None):
        from ui_objects import UIBar
        count = sum(1 for o in self.objects if o.object_type == "UIBar")
        b = UIBar(name=f"Bar{count+1}", x=x, y=y)
        if parent_panel:
            b.parent_panel = parent_panel
        obj = self.add_object(b)
        if parent_panel:
            panel = next((o for o in self.objects if o.name == parent_panel and o.object_type == "UIPanel"), None)
            if panel:
                panel.add_child(obj.name)
        return obj

    def add_ui_panel(self, x=20, y=20):
        from ui_objects import UIPanel
        count = sum(1 for o in self.objects if o.object_type == "UIPanel")
        p = UIPanel(name=f"Panel{count+1}", x=x, y=y)
        return self.add_object(p)

    def add_ui_image(self, x=20, y=20, parent_panel=None):
        from ui_objects import UIImage
        count = sum(1 for o in self.objects if o.object_type == "UIImage")
        img = UIImage(name=f"Image{count+1}", x=x, y=y)
        if parent_panel:
            img.parent_panel = parent_panel
        obj = self.add_object(img)
        if parent_panel:
            panel = next((o for o in self.objects if o.name == parent_panel and o.object_type == "UIPanel"), None)
            if panel:
                panel.add_child(obj.name)
        return obj

    def add_ui_slider(self, x=20, y=20, parent_panel=None):
        from ui_objects import UISlider
        count = sum(1 for o in self.objects if o.object_type == "UISlider")
        s = UISlider(name=f"Slider{count+1}", x=x, y=y)
        if parent_panel:
            s.parent_panel = parent_panel
        obj = self.add_object(s)
        if parent_panel:
            panel = next((o for o in self.objects if o.name == parent_panel and o.object_type == "UIPanel"), None)
            if panel:
                panel.add_child(obj.name)
        return obj

    def add_ui_input(self, x=20, y=20, parent_panel=None):
        from ui_objects import UIInput
        count = sum(1 for o in self.objects if o.object_type == "UIInput")
        inp = UIInput(name=f"Input{count+1}", x=x, y=y)
        if parent_panel:
            inp.parent_panel = parent_panel
        obj = self.add_object(inp)
        if parent_panel:
            panel = next((o for o in self.objects if o.name == parent_panel and o.object_type == "UIPanel"), None)
            if panel:
                panel.add_child(obj.name)
        return obj

    def add_ui_checkbox(self, x=20, y=20, parent_panel=None):
        from ui_objects import UICheckbox
        count = sum(1 for o in self.objects if o.object_type == "UICheckbox")
        obj = UICheckbox(name=f"Checkbox{count+1}", x=x, y=y)
        if parent_panel:
            obj.parent_panel = parent_panel
        self.add_object(obj)
        if parent_panel:
            panel = next((o for o in self.objects if o.name == parent_panel and o.object_type == "UIPanel"), None)
            if panel: panel.add_child(obj.name)
        return obj

    def add_ui_dropdown(self, x=20, y=20, parent_panel=None):
        from ui_objects import UIDropdown
        count = sum(1 for o in self.objects if o.object_type == "UIDropdown")
        obj = UIDropdown(name=f"Dropdown{count+1}", x=x, y=y)
        if parent_panel:
            obj.parent_panel = parent_panel
        self.add_object(obj)
        if parent_panel:
            panel = next((o for o in self.objects if o.name == parent_panel and o.object_type == "UIPanel"), None)
            if panel: panel.add_child(obj.name)
        return obj

    # ── Attaching UI to world objects (health bars, name tags, dialogue) ────

    def attach_ui(self, ui_name: str, target_name: str, anchor: str = "above",
                  offset_x: float = 0.0, offset_y: float = -8.0) -> bool:
        """Attach an existing UI object to a world object by name so it
        tracks that object's screen position every frame — the mechanism
        behind health bars over enemies, name tags, dialogue boxes over
        NPCs. anchor: "above"|"center"|"below" the target's bounding box.
        Returns True on success."""
        ui_obj = next((o for o in self.objects if o.name == ui_name), None)
        target = next((o for o in self.objects if o.name == target_name), None)
        if ui_obj is None or target is None:
            return False
        ui_obj.follow_target   = target_name
        ui_obj.follow_anchor   = anchor
        ui_obj.follow_offset_x = offset_x
        ui_obj.follow_offset_y = offset_y
        return True

    def add_health_bar_for(self, target: Any, width: float = 60, height: float = 8,
                           offset_y: float = -10) -> Optional[Any]:
        """Quick-create a UIBar already attached above `target` (a
        GameObject or its name) — the common "enemy health bar" pattern.
        Returns the new UIBar, or None if the target wasn't found."""
        from ui_objects import UIBar
        if isinstance(target, str):
            target = next((o for o in self.objects if o.name == target), None)
        if target is None:
            return None
        bar = UIBar(name=self._unique_name(f"{target.name}_HealthBar"),
                    x=0, y=0, width=width, height=height)
        bar.value = 100
        bar.max_value = 100
        bar.color = (80, 200, 80)
        bar.follow_target   = target.name
        bar.follow_anchor   = "above"
        bar.follow_offset_x = 0.0
        bar.follow_offset_y = offset_y
        return self.add_object(bar)

    def add_dialogue_box_for(self, target: Any, width: float = 220, height: float = 90,
                             offset_y: float = -14, text: str = "...") -> Optional[Any]:
        """Quick-create a UIPanel + UILabel already attached above
        `target` — the common "NPC dialogue box" pattern. Starts hidden
        (visible=False) so a script can toggle panel.visible on
        interaction; its visibility is intentionally NOT tied to the
        target's (hide_when_target_hidden=False) so a script stays in
        control of when it shows. Returns the new UIPanel, or None."""
        from ui_objects import UIPanel, UILabel
        if isinstance(target, str):
            target = next((o for o in self.objects if o.name == target), None)
        if target is None:
            return None

        self._push_undo()

        panel = UIPanel(name=self._unique_name(f"{target.name}_DialogueBox"),
                        x=0, y=0, width=width, height=height)
        panel.bg_color     = (20, 20, 30)
        panel.border_color = (120, 120, 160)
        panel.border_radius = 8
        panel.draggable = False
        panel.visible = False
        panel.follow_target   = target.name
        panel.follow_anchor   = "above"
        panel.follow_offset_x = 0.0
        panel.follow_offset_y = offset_y
        panel.hide_when_target_hidden = False
        self.objects.append(panel)

        label = UILabel(name=self._unique_name(f"{target.name}_DialogueText"),
                        x=10, y=10, width=width - 20, height=height - 20)
        label.text = text
        label.wrap = True
        label.parent_panel = panel.name
        panel.add_child(label.name)
        self.objects.append(label)

        self.select(panel)
        return panel

    def show_dialogue_choices(self, prompt: str, choices: list,
                              x: float = 120, y: float = 320,
                              width: float = 780):
        """Show a dialogue panel whose buttons report their choice IDs.

        A choice can be a label string or an ``(id, label)`` pair. The
        script receives ``on_dialogue_choice(button_name)`` and can resolve
        the selected ID with ``get_dialogue_choice(button_name)``.
        """
        from ui_objects import UIPanel, UILabel, UIButton

        parsed = []
        for choice in choices or []:
            if isinstance(choice, (tuple, list)) and len(choice) >= 2:
                choice_id, label = choice[0], choice[1]
            else:
                choice_id = label = choice
            parsed.append((str(choice_id), str(label)))
        if not parsed or len(parsed) > 4:
            raise ValueError("dialogue choices need between 1 and 4 options")

        self._remove_dialogue_choice_ui()
        self._push_undo()
        panel = UIPanel(name=self._unique_name("Dialogue Choices"),
                        x=x, y=y, width=width,
                        height=112 + 42 * len(parsed))
        panel.title = "Choose a response"
        panel.bg_color = (17, 23, 34)
        panel.border_color = (215, 174, 100)
        panel.border_width = 2
        panel.border_radius = 8
        panel.draggable = False
        panel.visible = True
        self.objects.append(panel)

        prompt_label = UILabel(name=self._unique_name("Dialogue Prompt"),
                               x=12, y=7, width=width - 24, height=42)
        prompt_label.text = str(prompt)
        prompt_label.text_color = (244, 238, 222)
        prompt_label.font_size = 16
        prompt_label.wrap = True
        prompt_label.parent_panel = panel.name
        panel.add_child(prompt_label.name)
        self.objects.append(prompt_label)

        values = {}
        for index, (choice_id, label) in enumerate(parsed):
            button = UIButton(name=self._unique_name("Dialogue Choice"),
                              x=12, y=53 + index * 42,
                              width=width - 24, height=36)
            button.text = label
            button.color = (55, 76, 102)
            button.hover_color = (76, 108, 145)
            button.press_color = (39, 59, 82)
            button.border_color = (115, 148, 183)
            button.on_click_fn = "on_dialogue_choice"
            button.parent_panel = panel.name
            panel.add_child(button.name)
            self.objects.append(button)
            values[button.name] = choice_id

        self._dialogue_choice_panel_name = panel.name
        self._dialogue_choice_values = values
        return panel

    def _remove_dialogue_choice_ui(self):
        name = self._dialogue_choice_panel_name
        if not name:
            return
        panel = next((o for o in self.objects if o.name == name), None)
        remove = set(panel.children if panel else []) | {name}
        self.objects[:] = [o for o in self.objects if o.name not in remove]
        self._dialogue_choice_panel_name = None
        self._dialogue_choice_values = {}

    def get_dialogue_choice(self, button_name):
        """Resolve a clicked button name to the choice ID supplied by a script."""
        return self._dialogue_choice_values.get(str(button_name))

    def hide_dialogue_choices(self):
        """Hide the current dialogue choice panel."""
        panel = next((o for o in self.objects
                      if o.name == self._dialogue_choice_panel_name), None)
        if panel is not None:
            panel.visible = False

    def attach_to_panel(self, child_obj: Any, panel_name: str) -> None:
        """Attach an existing UI object to a panel as a child."""
        panel = next((o for o in self.objects if o.name == panel_name and o.object_type == "UIPanel"), None)
        if panel and child_obj:
            child_obj.parent_panel = panel_name
            panel.add_child(child_obj.name)

    def detach_from_panel(self, child_obj: Any) -> None:
        """Remove a UI object from its parent panel."""
        if not child_obj.parent_panel:
            return
        panel = next((o for o in self.objects if o.name == child_obj.parent_panel), None)
        if panel:
            panel.remove_child(child_obj.name)
        child_obj.parent_panel = ""

    # ── Reorder / Z-index ─────────────────────────────────────────────────────

    def move_object_up(self, obj: "GameObject") -> None:
        """Move object one step earlier in the list (renders behind more things)."""
        idx = self.objects.index(obj)
        if idx > 0:
            self._push_undo()
            self.objects[idx], self.objects[idx-1] = self.objects[idx-1], self.objects[idx]

    def move_object_down(self, obj: "GameObject") -> None:
        """Move object one step later in the list (renders in front of more things)."""
        idx = self.objects.index(obj)
        if idx < len(self.objects) - 1:
            self._push_undo()
            self.objects[idx], self.objects[idx+1] = self.objects[idx+1], self.objects[idx]

    def move_object_to_top(self, obj: "GameObject") -> None:
        """Move to end of list (draws last = on top)."""
        if obj in self.objects:
            self._push_undo()
            self.objects.remove(obj)
            self.objects.append(obj)

    def move_object_to_bottom(self, obj: "GameObject") -> None:
        """Move to start of list (draws first = behind everything)."""
        if obj in self.objects:
            self._push_undo()
            self.objects.remove(obj)
            self.objects.insert(0, obj)

    def reorder(self, from_idx: int, to_idx: int) -> None:
        """Drag-and-drop reorder — move object from from_idx to to_idx."""
        if 0 <= from_idx < len(self.objects) and 0 <= to_idx < len(self.objects):
            self._push_undo()
            obj = self.objects.pop(from_idx)
            self.objects.insert(to_idx, obj)

    def delete_object(self, obj: "GameObject") -> None:
        """Remove an object from the world, cleanly detaching it from
        its parent's children/child_local (if any) so nothing dangles."""
        if obj in self.objects:
            self._push_undo()
            self.objects.remove(obj)
            parent = getattr(obj, "parent", None)
            if parent is not None and hasattr(parent, "children") and obj.name in parent.children:
                parent.children.remove(obj.name)
                if hasattr(parent, "child_local"):
                    parent.child_local.pop(obj.name, None)
            if self.selected == obj:
                self.deselect()

    def delete_selected(self) -> None:
        if self.selected:
            self.delete_object(self.selected)

    def duplicate_selected(self) -> Optional["GameObject"]:
        """Duplicate the currently selected object (group-aware — see
        duplicate_object)."""
        if self.selected:
            self._push_undo()
            return self.duplicate_object(self.selected, select=True)
        return None

    def _unique_name(self, base: str) -> str:
        existing = {o.name for o in self.objects}
        if base not in existing:
            return base
        n = 1
        while f"{base}_{n}" in existing:
            n += 1
        return f"{base}_{n}"

    def duplicate_object(self, obj: "GameObject", offset: Tuple[float, float] = (20, 20),
                         select: bool = True) -> "GameObject":
        """Duplicate obj. If it's a Group (or any object with children,
        like a UIPanel) the members get duplicated too and the new
        group/panel points at the new copies — a plain .copy() alone
        would leave the members behind, still shared with the original.
        Any UI object ATTACHED to obj (a health bar/dialogue box via
        follow_target — see World.attach_ui) is duplicated too and
        re-pointed at the new copy, instead of ending up attached to
        (and fighting over) the original object."""
        new_obj = obj.copy()
        new_obj.name = self._unique_name(new_obj.name)
        new_obj.x += offset[0]
        new_obj.y += offset[1]
        self.objects.append(new_obj)

        child_names = list(getattr(obj, "children", []))
        if child_names:
            by_name = {o.name: o for o in self.objects}
            new_children = []
            for cname in child_names:
                child = by_name.get(cname)
                if child is None:
                    continue
                new_child = child.copy()
                new_child.name = self._unique_name(new_child.name)
                new_child.x += offset[0]
                new_child.y += offset[1]
                self.objects.append(new_child)
                new_children.append(new_child.name)
            new_obj.children = new_children

        self._duplicate_attached_ui(obj.name, new_obj.name)

        if select:
            self.select(new_obj)
        return new_obj

    def _duplicate_attached_ui(self, original_name: str, new_name: str) -> list:
        """Duplicate every UI object attached (follow_target) to
        `original_name`, re-pointing the copies at `new_name` instead —
        including each attached UI object's own children (e.g. a
        dialogue box's UILabel), same pattern as the Group/UIPanel child
        duplication above. Returns the list of newly created names."""
        from ui_objects import is_ui_type
        attached = [o for o in self.objects
                   if is_ui_type(o.object_type) and getattr(o, "follow_target", "") == original_name]
        created = []
        for ui_obj in attached:
            ui_copy = ui_obj.copy()
            ui_copy.name = self._unique_name(ui_obj.name)
            ui_copy.follow_target = new_name
            self.objects.append(ui_copy)
            created.append(ui_copy.name)

            child_names = list(getattr(ui_obj, "children", []))
            if child_names:
                by_name = {o.name: o for o in self.objects}
                new_children = []
                for cname in child_names:
                    child = by_name.get(cname)
                    if child is None:
                        continue
                    child_copy = child.copy()
                    child_copy.name = self._unique_name(child.name)
                    child_copy.parent_panel = ui_copy.name
                    self.objects.append(child_copy)
                    new_children.append(child_copy.name)
                ui_copy.children = new_children
        return created

    def group_objects(self, objs: List[Any], name: str = "Group") -> Optional[Any]:
        """Create a Group containing the given world objects (Roblox-Model
        style) — select several objects, then group() them to move,
        rotate, and resize them together (see sync_hierarchy_transform
        for how the transform actually cascades to members). Nested
        groups are allowed — grouping objects that include an existing
        Group just adds it as a member of the new outer Group, same as
        any other object. UI objects are skipped (not compatible with
        transform inheritance — see reparent()). Returns the new Group."""
        from objects import Group
        from ui_objects import is_ui_type
        objs = [o for o in objs if o is not None and not is_ui_type(getattr(o, "object_type", ""))]
        if len(objs) < 1:
            return None
        self._push_undo()

        min_x = min(o.x for o in objs)
        min_y = min(o.y for o in objs)
        max_x = max(o.x + o.width for o in objs)
        max_y = max(o.y + o.height for o in objs)
        g = Group(name=self._unique_name(name), x=min_x, y=min_y,
                  width=max(1.0, max_x - min_x), height=max(1.0, max_y - min_y))
        self.objects.append(g)
        for o in objs:
            self.reparent(o, g, push_undo=False)
        g._last_transform = (g.x, g.y, g.rotation, g.width, g.height)
        self.select(g)
        return g

    def ungroup(self, group_obj: Any) -> List[str]:
        """Dissolve a Group, leaving its members as independent top-level
        objects again (their current world transform is kept exactly as
        it looks right now). Returns the list of member names."""
        if group_obj is None or group_obj.object_type != "Group":
            return []
        self._push_undo()
        by_name = {o.name: o for o in self.objects}
        members = []
        for cname in list(group_obj.children):
            child = by_name.get(cname)
            if child is not None:
                child.parent = None
                members.append(cname)
        if group_obj in self.objects:
            self.objects.remove(group_obj)
        if self.selected is group_obj:
            self.selected = None
        return members

    # ─── True parent/child hierarchy (transform inheritance) ───────────────────
    # Works for ANY object type, not just Group — attach a Sprite as a child
    # of another Sprite, a Part under a Camera, etc. Position, rotation, AND
    # scale all inherit: moving/rotating/resizing a parent carries its
    # children along, pivoting around the parent's own origin. A child moved
    # independently (its own script, physics, or a manual drag) isn't forced
    # back — its stored local offset just quietly updates to match instead,
    # so the NEXT time the parent moves, the child follows from wherever it
    # currently is. See sync_hierarchy_transform() / sync_all_hierarchies().

    def reparent(self, child: "GameObject", new_parent: Optional["GameObject"],
                 push_undo: bool = True) -> bool:
        """Make `child` a child of `new_parent` (or a root object again
        if new_parent is None), preserving its current on-screen
        position/rotation/size by capturing a fresh local offset. Fails
        (returns False) if that would create a cycle.

        WORLD objects only (Part/Sprite/Camera/Group/Tilemap) — this is
        the transform-INHERITANCE hierarchy (position/rotation/scale
        cascade every frame, see sync_hierarchy_transform), which UI
        objects aren't built for (their rotation/size aren't even
        writable — see ui_objects.UIObject). To attach a UI element to a
        world object (a health bar, name tag, etc.), use attach_ui()
        instead, which tracks the target's SCREEN position each frame
        without trying to inherit its rotation/scale."""
        from ui_objects import is_ui_type
        if child is None or child is new_parent:
            return False
        if is_ui_type(getattr(child, "object_type", "")):
            return False
        if new_parent is not None:
            if is_ui_type(getattr(new_parent, "object_type", "")):
                return False
            p: Any = new_parent
            while p is not None:
                if p is child:
                    return False   # would make child its own ancestor
                p = getattr(p, "parent", None)
            if not hasattr(new_parent, "children"):
                return False

        if push_undo:
            self._push_undo()

        old_parent = getattr(child, "parent", None)
        if old_parent is not None and hasattr(old_parent, "children") and child.name in old_parent.children:
            old_parent.children.remove(child.name)
            if hasattr(old_parent, "child_local"):
                old_parent.child_local.pop(child.name, None)

        if new_parent is None:
            child.parent = None
            return True

        if child.name not in new_parent.children:
            new_parent.children.append(child.name)
        child.parent = new_parent
        self._capture_local_offset(new_parent, child)
        return True

    def _capture_local_offset(self, parent: "GameObject", child: "GameObject") -> None:
        """Record `child`'s CURRENT world position/rotation/size as an
        offset relative to `parent`'s CURRENT transform, so future
        parent moves/rotates/scales can reproduce it exactly."""
        rad = math.radians(-parent.rotation)
        cos_a, sin_a = math.cos(rad), math.sin(rad)
        dx, dy = child.x - parent.x, child.y - parent.y
        lx = dx * cos_a - dy * sin_a
        ly = dx * sin_a + dy * cos_a
        parent.child_local[child.name] = {
            "x": lx, "y": ly,
            "rotation": child.rotation - parent.rotation,
            "width": child.width, "height": child.height,
            "parent_w": parent.width, "parent_h": parent.height,
        }

    def sync_hierarchy_transform(self, parent: "GameObject") -> None:
        """Called once per frame (via sync_all_hierarchies) for every
        object that has children. If the parent's own transform changed
        since the last call, drive every child's world x/y/rotation/
        width/height from the parent's new transform + the child's
        stored local offset (this is the actual inheritance). Otherwise,
        refresh each child's stored offset from its current transform,
        so a child that moved on its own doesn't get silently
        overwritten later."""
        key = (round(parent.x, 4), round(parent.y, 4), round(parent.rotation, 4),
               round(parent.width, 4), round(parent.height, 4))
        last = getattr(parent, "_last_transform", None)
        by_name = {o.name: o for o in self.objects}

        # Defensive: UI objects can't participate in this system (their
        # rotation/size aren't even writable — see ui_objects.UIObject) —
        # reparent()/group_objects() already prevent this normally, but a
        # hand-edited or legacy save file could still list one, so skip
        # rather than crash the whole sync pass over it. This guard has to
        # cover the PARENT side too: a UIPanel has a `children` list (so it
        # gets picked up by sync_all_hierarchies) but no `child_local`.
        from ui_objects import is_ui_type
        if is_ui_type(getattr(parent, "object_type", "")):
            parent._last_transform = key
            return

        if last is not None and key != last:
            rad = math.radians(parent.rotation)
            cos_a, sin_a = math.cos(rad), math.sin(rad)
            for cname in list(parent.children):
                child = by_name.get(cname)
                off = parent.child_local.get(cname)
                if child is None or off is None or is_ui_type(getattr(child, "object_type", "")):
                    continue
                sx = (parent.width / off["parent_w"]) if off.get("parent_w") else 1.0
                sy = (parent.height / off["parent_h"]) if off.get("parent_h") else 1.0
                lx, ly = off["x"] * sx, off["y"] * sy
                wx = lx * cos_a - ly * sin_a
                wy = lx * sin_a + ly * cos_a
                child.x = parent.x + wx
                child.y = parent.y + wy
                child.rotation = parent.rotation + off["rotation"]
                if off.get("width") is not None:
                    child.width = max(0.01, off["width"] * sx)
                if off.get("height") is not None:
                    child.height = max(0.01, off["height"] * sy)
        elif last is not None:
            for cname in list(parent.children):
                child = by_name.get(cname)
                if child is not None and not is_ui_type(getattr(child, "object_type", "")):
                    self._capture_local_offset(parent, child)

        parent._last_transform = key

    def sync_all_hierarchies(self) -> None:
        """Run sync_hierarchy_transform() for every parent in the scene,
        parents-before-children so a multi-level hierarchy (a group
        inside a group) cascades correctly in a single pass instead of
        lagging a frame per nesting level."""
        def depth(o):
            d, p = 0, getattr(o, "parent", None)
            while p is not None:
                d += 1
                p = getattr(p, "parent", None)
            return d
        parents = [o for o in self.objects if getattr(o, "children", None)]
        parents.sort(key=depth)
        for obj in parents:
            self.sync_hierarchy_transform(obj)

    def is_effectively_visible(self, obj: Any) -> bool:
        """True if `obj` AND every ancestor in its parent chain is
        visible — hiding a parent hides its whole subtree without
        needing to overwrite each child's own `.visible` flag (which
        would lose whether it was independently hidden beforehand)."""
        o: Any = obj
        seen = set()
        while o is not None:
            if id(o) in seen:
                break
            seen.add(id(o))
            if not o.visible:
                return False
            o = getattr(o, "parent", None)
        return True

    # ─── Move / Snap ──────────────────────────────────────────────────────────

    def move_selected(self, new_x: float, new_y: float) -> None:
        """Move the selected object, applying grid snap if enabled.
        Children (if any) follow automatically via the hierarchy sync
        system (sync_all_hierarchies, called every frame) — no special
        per-type handling needed here anymore."""
        if not self.selected:
            return
        if self.snap_to_grid:
            gs = self.grid_size
            new_x = round(new_x / gs) * gs
            new_y = round(new_y / gs) * gs
        self.selected.x = float(new_x)
        self.selected.y = float(new_y)

    # ─── Undo / Redo ──────────────────────────────────────────────────────────

    def _relink_group_parents(self) -> None:
        """Rebuild obj.parent for every object's children (by name) — a
        live object reference that never gets serialized itself (only
        the NAME lists on the parent side do), so it must be
        reconstructed every time self.objects is rebuilt from JSON
        (load, undo/redo, play-mode snapshot restore). Works for ANY
        object with a non-empty children list, not just Group — see the
        hierarchy system above."""
        for o in self.objects:
            if hasattr(o, "parent"):
                o.parent = None
        by_name = {o.name: o for o in self.objects}
        for o in self.objects:
            for cname in getattr(o, "children", []):
                child = by_name.get(cname)
                if child is not None:
                    child.parent = o

    def _load_from_data(self, data: Any) -> None:
        """Populate objects, scripts, behaviors, and props from parsed JSON.
        Accepts either the CURRENT dict format:
            {"objects": [...], "world_scripts": [...], "behaviors": [...],
             "world_props": {...},
             "loading_screen_text": ..., "loading_screen_bg": ...,
             "letterbox_enabled": ..., "letterbox_ratio": ...}
        or the OLD flat-list format from before World Scripts existed
        (a plain list of object dicts) — old saved projects keep loading
        fine, they just start with the defaults for the newer settings."""
        if isinstance(data, list):
            self.objects = [object_from_dict(d) for d in data]
            self.world_scripts = []
            self.behaviors = []
            self.props = {}
            self.loading_screen_text = "Loading..."
            self.loading_screen_bg = (12, 12, 18)
            self.letterbox_enabled = False
            self.letterbox_ratio = 0.12
            self.gravity = DEFAULT_GRAVITY
            self.gravity_x = 0.0
            self.use_player_avatar = False
            self.avatar_animations = []
            self.language = "en"
            self.translations = {}
        else:
            self.objects = [object_from_dict(d) for d in data.get("objects", [])]
            self.world_scripts = [WorldScript.from_dict(d)
                                  for d in data.get("world_scripts", [])]
            self.behaviors = [BehaviorAsset.from_dict(d)
                              for d in data.get("behaviors", [])]
            self.props = copy.deepcopy(data.get("world_props", {}))
            self.loading_screen_text = data.get("loading_screen_text", "Loading...")
            self.loading_screen_bg = tuple(data.get("loading_screen_bg", [12, 12, 18]))
            self.letterbox_enabled = data.get("letterbox_enabled", False)
            self.letterbox_ratio = data.get("letterbox_ratio", 0.12)
            # Projects saved before gravity was per-scene have no key and keep
            # the platformer default.
            self.gravity = float(data.get("gravity", DEFAULT_GRAVITY))
            self.gravity_x = float(data.get("gravity_x", 0.0))
            self.use_player_avatar = data.get("use_player_avatar", None)
            self.avatar_animations = copy.deepcopy(data.get("avatar_animations", []))
            self.language = str(data.get("language", "en"))
            self.translations = copy.deepcopy(data.get("translations", {}))
        self.input_locked = False   # never persisted — always starts unlocked
        self.stop_avatar_animation()
        self._dialogue_choice_panel_name = None
        self._dialogue_choice_values = {}
        self._relink_group_parents()
        self.set_language(self.language)

    def _snapshot(self) -> str:
        """Create a JSON-serializable snapshot of current world state.
        default=json_safe_default means a script storing something odd
        (like a raw Vector2) in a custom prop can't crash undo/snapshot
        entirely — see vector.py's json_safe_default for why this matters."""
        return json.dumps({
            "objects": [o.to_dict() for o in self.objects],
            "world_scripts": [ws.to_dict() for ws in self.world_scripts],
            "behaviors": [behavior.to_dict() for behavior in self.behaviors],
            "world_props": self.props,
            "loading_screen_text": self.loading_screen_text,
            "loading_screen_bg": list(self.loading_screen_bg),
            "letterbox_enabled": self.letterbox_enabled,
            "letterbox_ratio": self.letterbox_ratio,
            "gravity": self.gravity,
            "gravity_x": self.gravity_x,
            "use_player_avatar": self.use_player_avatar,
            "avatar_animations": self.avatar_animations,
            "language": self.language,
            "translations": self.translations,
        }, default=json_safe_default)

    def _restore(self, snapshot: str) -> None:
        """Restore world state from a snapshot string.

        Script TEXT — legacy object scripts, Script components, and World
        Scripts — is always carried over from the LIVE (pre-restore)
        objects, matched by name (and component name), regardless of what
        the snapshot's copy says. This is what makes an edit you hot-
        reload while Play is running (via the Script Editor's Apply /
        Ctrl+S) survive pressing Stop, instead of silently reverting to
        whatever the script looked like before Play started — a script
        you deliberately edited and applied is a real change, not
        throwaway runtime experimentation.

        Everything else (position, velocity, physics state, custom
        prop() VALUES, ...) still reverts to the pre-play snapshot as
        before — that's the intentional "play is a sandbox" behavior;
        use the Properties panel's "Save Live" button while Play is
        running if you want THOSE to stick too.
        """
        # Snapshot live script text BEFORE we overwrite self.objects with
        # the restored (pre-play) data.
        live_scripts = {}        # obj_name -> script text
        live_comp_scripts = {}   # (obj_name, comp_name) -> script text
        for o in self.objects:
            if hasattr(o, "script") and o.script.strip():
                live_scripts[o.name] = o.script
            for comp in getattr(o, "components", []):
                if comp.comp_type == "Script" and comp.script.strip():
                    live_comp_scripts[(o.name, comp.name)] = comp.script
        live_world_scripts = {ws.name: ws.script for ws in self.world_scripts
                              if ws.script.strip()}
        live_behaviors = {behavior.name: behavior.script for behavior in self.behaviors
                          if behavior.script.strip()}

        data = json.loads(snapshot)
        self._load_from_data(data)

        # Re-apply the live (possibly hot-reloaded) script text over the
        # freshly-restored (pre-play) objects.
        for obj in self.objects:
            if hasattr(obj, "script") and obj.name in live_scripts:
                obj.script = live_scripts[obj.name]
            for comp in getattr(obj, "components", []):
                if comp.comp_type == "Script":
                    key = (obj.name, comp.name)
                    if key in live_comp_scripts:
                        comp.script = live_comp_scripts[key]
        for ws in self.world_scripts:
            if ws.name in live_world_scripts:
                ws.script = live_world_scripts[ws.name]
        for behavior in self.behaviors:
            if behavior.name in live_behaviors:
                behavior.script = live_behaviors[behavior.name]

        self.deselect()

    def _push_undo(self) -> None:
        try:
            snap = self._snapshot()
        except Exception as e:
            # A script almost certainly stored something JSON can't
            # handle (json_safe_default should catch the common case —
            # this is the last-resort net for anything it doesn't). The
            # action itself still happened; only undo-ing THIS specific
            # step is unavailable, rather than crashing the whole editor.
            print(f"[World] Warning: couldn't snapshot for undo ({e}) — "
                 f"skipping this undo step.")
            return
        self._undo_stack.append(snap)
        if len(self._undo_stack) > self._max_history:
            self._undo_stack.pop(0)
        self._redo_stack.clear()

    def begin_undo_gesture(self):
        """Capture world state at the START of a continuous edit gesture
        (dragging an object, resizing, rotating, scrub-dragging a color or
        slider). The caller commits it with end_undo_gesture, which skips
        the step entirely if the state never actually changed. Returns the
        snapshot string (opaque) or None if snapshotting failed."""
        try:
            return self._snapshot()
        except Exception as e:
            print(f"[World] Warning: couldn't snapshot for undo gesture "
                 f"({e}) — this edit gesture won't be undoable.")
            return None

    def end_undo_gesture(self, snapshot) -> None:
        """Commit a begin_undo_gesture snapshot to the undo stack. No-op if
        the world is unchanged since the snapshot (e.g. a plain click that
        never turned into a real drag) or if snapshotting had failed."""
        if snapshot is None:
            return
        try:
            current = self._snapshot()
        except Exception as e:
            print(f"[World] Warning: couldn't verify gesture for undo ({e}) — "
                 f"skipping this undo step.")
            return
        if current == snapshot:
            return
        self._undo_stack.append(snapshot)
        if len(self._undo_stack) > self._max_history:
            self._undo_stack.pop(0)
        self._redo_stack.clear()

    def undo(self) -> bool:
        if not self._undo_stack:
            return False
        redo_snap = self._snapshot()
        self._redo_stack.append(redo_snap)
        snap = self._undo_stack.pop()
        self._restore(snap)
        return True

    def redo(self) -> bool:
        if not self._redo_stack:
            return False
        undo_snap = self._snapshot()
        self._undo_stack.append(undo_snap)
        snap = self._redo_stack.pop()
        self._restore(snap)
        return True

    # ─── Save / Load ──────────────────────────────────────────────────────────

    def save(self, path: str = "world.json") -> bool:
        """Save the world to a JSON file."""
        data = {
            "objects": [o.to_dict() for o in self.objects],
            "world_scripts": [ws.to_dict() for ws in self.world_scripts],
            "behaviors": [behavior.to_dict() for behavior in self.behaviors],
            "world_props": self.props,
            "loading_screen_text": self.loading_screen_text,
            "loading_screen_bg": list(self.loading_screen_bg),
            "letterbox_enabled": self.letterbox_enabled,
            "letterbox_ratio": self.letterbox_ratio,
            "gravity": self.gravity,
            "gravity_x": self.gravity_x,
            "use_player_avatar": self.use_player_avatar,
            "avatar_animations": self.avatar_animations,
            "language": self.language,
            "translations": self.translations,
        }
        with open(path, "w") as f:
            json.dump(data, f, indent=2, default=json_safe_default)
        return True

    def load(self, path: str = "world.json") -> bool:
        """Load the world from a JSON file (old flat-list saves supported too)."""
        try:
            with open(path, "r") as f:
                data = json.load(f)
            self._push_undo()
            self._load_from_data(data)
            self.deselect()
            return True
        except Exception as e:
            return False

    # ─── Play Mode Snapshot ───────────────────────────────────────────────────

    def create_play_snapshot(self) -> str:
        """Save a deep snapshot before play mode starts."""
        return self._snapshot()

    def restore_play_snapshot(self, snapshot: str) -> None:
        """Restore world to pre-play state."""
        self._restore(snapshot)

    # ─── Sorted Render List ───────────────────────────────────────────────────

    def sorted_objects(self) -> List[Any]:
        """Return objects in draw order.
        World objects render in list order (first = behind, last = in front).
        UI objects always render after all world objects.
        """
        from ui_objects import is_ui_type
        world_objs: List[Any] = [o for o in self.objects if not is_ui_type(o.object_type)]
        ui_objs: List[Any]    = [o for o in self.objects if is_ui_type(o.object_type)]
        # Within each group, respect z_index as a secondary sort. Objects
        # flagged y_sorted=True additionally order by foot position
        # (y + height) INSIDE their z_index band — top-down depth, so a
        # player draws behind a tree when above it and in front when
        # below. Non-y-sorted objects keep stable list order (foot key 0).
        world_objs.sort(key=lambda o: (
            o.z_index,
            (o.y + o.height) if getattr(o, "y_sorted", False) else 0.0,
        ))
        ui_objs.sort(key=lambda o: o.z_index)
        return world_objs + ui_objs

    def find_by_tag(self, tag: str) -> List["GameObject"]:
        """Return all objects that have a Tag component with the given tag."""
        result = []
        for obj in self.objects:
            for comp in getattr(obj, "components", []):
                if comp.comp_type == "Tag" and comp.enabled:
                    if tag in comp.get_tags():
                        result.append(obj)
                        break
        return result
        """Return only non-UI objects in draw order."""
        from ui_objects import is_ui_type
        return [o for o in self.objects if not is_ui_type(o.object_type)]

    def ui_objects_only(self):
        """Return only UI objects."""
        from ui_objects import is_ui_type
        return [o for o in self.objects if is_ui_type(o.object_type)]
