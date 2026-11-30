"""
prefab_manager.py — Reusable Prefab system (Unity/Godot/Roblox Model style).

Save any object — or a Group and its members — as a "prefab": a reusable
template stored on disk in prefabs/*.prefab.json. Place it into any scene
as many times as you like via the Prefab Browser (drag onto the viewport,
or double-click to place at the view center — see prefab_ui.py). Each
placed copy is an INSTANCE that stays linked back to the template:

  - Editing a property on one instance only affects that instance — it's
    recorded as a per-instance OVERRIDE (see GameObject.prefab_overrides
    in objects.py) and survives future updates.
  - update_instances(name, world) re-applies the prefab's current
    template to every placed instance of it, keeping each instance's own
    overrides, name, and position untouched.
  - Nested prefabs: a Group prefab can contain members that are
    themselves prefab instances. Those are stored as lightweight
    REFERENCES (not flattened data) — see _object_or_ref() — so
    re-instantiating (or updating) the outer prefab always pulls in
    whatever the inner prefab's template currently looks like.
  - unlink(obj) breaks the connection, turning an instance back into a
    plain, independent object (useful once you've customized it enough
    that "stays in sync with the template" isn't wanted anymore).
"""

import os
import json
import copy

from vector import json_safe_default


PREFABS_DIR = "prefabs"


class PrefabManager:

    def __init__(self, prefabs_dir=None):
        self.prefabs_dir = prefabs_dir or PREFABS_DIR
        os.makedirs(self.prefabs_dir, exist_ok=True)

    # ── File helpers ─────────────────────────────────────────────────────────

    def _safe_name(self, name):
        return "".join(c for c in name if c.isalnum() or c in " _-").strip() or "Prefab"

    def _path(self, name):
        return os.path.join(self.prefabs_dir, self._safe_name(name) + ".prefab.json")

    def exists(self, name):
        return os.path.exists(self._path(name))

    def list_prefabs(self):
        names = []
        for f in os.listdir(self.prefabs_dir):
            if f.endswith(".prefab.json"):
                names.append(f[:-len(".prefab.json")])
        return sorted(names)

    def delete_prefab(self, name):
        path = self._path(name)
        if os.path.exists(path):
            os.remove(path)
            return True
        return False

    def rename_prefab(self, old_name, new_name):
        old_path, new_path = self._path(old_name), self._path(new_name)
        if os.path.exists(old_path) and not os.path.exists(new_path):
            os.rename(old_path, new_path)
            return True
        return False

    def _load(self, name):
        path = self._path(name)
        if not os.path.exists(path):
            return None
        try:
            with open(path) as f:
                return json.load(f)
        except Exception:
            return None

    # ── Save (capture the current object as a template) ─────────────────────

    def save_prefab(self, name, world, obj):
        """Snapshot `obj` — and, if it's a container with .children, its
        member objects — into a prefab template on disk. Returns the
        saved data dict. If `obj` (or a member) is itself the ROOT of
        another prefab instance, it's stored as a nested reference
        rather than flattened data (see _object_or_ref)."""
        root_data = self._object_or_ref(obj)
        members = {}
        by_name = {o.name: o for o in world.objects}
        for cname in getattr(obj, "children", []) or []:
            child = by_name.get(cname)
            if child is None:
                continue
            key = getattr(child, "prefab_member_key", None) or cname
            members[key] = self._object_or_ref(child, relative_to=obj)
        data = {"name": name, "root": root_data, "members": members}
        with open(self._path(name), "w") as f:
            json.dump(data, f, indent=2, default=json_safe_default)
        return data

    def _object_or_ref(self, obj, relative_to=None):
        """Full serialized data, OR — if obj is itself the root of
        another prefab instance — a lightweight {"__prefab_ref__": ...}
        pointer so future updates to that inner prefab flow through."""
        prefab_name = getattr(obj, "prefab_name", None)
        is_member = getattr(obj, "prefab_member_key", None) is not None
        if prefab_name and not is_member:
            ox = obj.x - relative_to.x if relative_to else 0.0
            oy = obj.y - relative_to.y if relative_to else 0.0
            return {
                "__prefab_ref__": prefab_name,
                "offset_x": ox, "offset_y": oy,
                "overrides": copy.deepcopy(getattr(obj, "prefab_overrides", {}) or {}),
            }
        d = obj.to_dict()
        d["offset_x"] = obj.x - relative_to.x if relative_to else 0.0
        d["offset_y"] = obj.y - relative_to.y if relative_to else 0.0
        return d

    # ── Instantiate (place a new instance into the scene) ────────────────────

    def instantiate(self, name, world, x=None, y=None):
        """Create a new instance of prefab `name` in `world`, selecting
        it. Returns the new root object, or None if the prefab file
        doesn't exist."""
        data = self._load(name)
        if data is None:
            return None
        root = self._instantiate_data(data, world, x, y)
        if root is not None:
            world.select(root)
        return root

    def _instantiate_data(self, data, world, x=None, y=None, overrides=None):
        """Core recursive instantiation — also used by update_instances()
        to rebuild members fresh from the current template."""
        from objects import object_from_dict

        overrides = overrides or {}
        root_data = copy.deepcopy(data.get("root", {}))
        root_data.pop("offset_x", None); root_data.pop("offset_y", None)
        for k, v in overrides.items():
            root_data[k] = v
        root_data["name"] = world._unique_name(root_data.get("name", data.get("name", "Prefab")))
        if x is not None: root_data["x"] = x
        if y is not None: root_data["y"] = y
        root_obj = object_from_dict(root_data)
        root_obj.prefab_name = data.get("name")
        root_obj.prefab_overrides = copy.deepcopy(overrides)
        root_obj.prefab_member_key = None
        world.objects.append(root_obj)

        member_map = {}
        new_children = []
        for key, member_data in (data.get("members") or {}).items():
            new_name = self._instantiate_member(world, root_obj, key, member_data)
            if new_name is not None:
                member_map[key] = new_name
                new_children.append(new_name)

        if hasattr(root_obj, "children"):
            root_obj.children = new_children
        root_obj.prefab_member_map = member_map
        return root_obj

    def _instantiate_member(self, world, root_obj, key, member_data, override_overrides=None):
        from objects import object_from_dict

        ox = member_data.get("offset_x", 0.0)
        oy = member_data.get("offset_y", 0.0)

        if "__prefab_ref__" in member_data:
            nested_data = self._load(member_data["__prefab_ref__"])
            if nested_data is None:
                return None
            overrides = override_overrides if override_overrides is not None \
                else member_data.get("overrides", {})
            nested = self._instantiate_data(
                nested_data, world,
                x=root_obj.x + ox, y=root_obj.y + oy, overrides=overrides)
            nested.prefab_member_key = key
            if hasattr(nested, "parent"):
                nested.parent = root_obj
            return nested.name

        cdata = copy.deepcopy(member_data)
        cdata.pop("offset_x", None); cdata.pop("offset_y", None)
        for k, v in (override_overrides or {}).items():
            cdata[k] = v
        cdata["name"] = world._unique_name(cdata.get("name", key))
        cdata["x"] = root_obj.x + ox
        cdata["y"] = root_obj.y + oy
        child_obj = object_from_dict(cdata)
        child_obj.prefab_name = root_obj.prefab_name
        child_obj.prefab_member_key = key
        child_obj.prefab_overrides = copy.deepcopy(override_overrides or {})
        if hasattr(child_obj, "parent"):
            child_obj.parent = root_obj
        world.objects.append(child_obj)
        return child_obj.name

    # ── Update all instances ──────────────────────────────────────────────────

    def update_instances(self, name, world):
        """Re-apply the prefab's current template to every ROOT instance
        of it placed in `world` — members are regenerated fresh from the
        template (keeping each member's own recorded overrides), and the
        root's own non-position properties are refreshed too (keeping
        its overrides, name, and x/y). Returns how many were updated."""
        data = self._load(name)
        if data is None:
            return 0
        count = 0
        for obj in list(world.objects):
            if getattr(obj, "prefab_name", None) != name:
                continue
            if getattr(obj, "prefab_member_key", None) is not None:
                continue  # only roots — members are rebuilt as part of the root
            self._resync_instance(data, world, obj)
            count += 1
        return count

    def _resync_instance(self, data, world, obj):
        from objects import object_from_dict

        # Pull each existing member's own overrides before removing it,
        # so a per-member customization survives the regeneration below.
        old_overrides = {}
        by_name = {o.name: o for o in world.objects}
        for key, member_name in (getattr(obj, "prefab_member_map", None) or {}).items():
            member = by_name.get(member_name)
            if member is not None:
                old_overrides[key] = copy.deepcopy(getattr(member, "prefab_overrides", {}) or {})
                if member in world.objects:
                    world.objects.remove(member)
                    # A removed member might itself have been a nested
                    # prefab root with its own members — clean those up too.
                    for sub in list(world.objects):
                        if getattr(sub, "prefab_member_key", None) is not None and \
                           sub.name in (getattr(member, "prefab_member_map", None) or {}).values():
                            world.objects.remove(sub)

        root_data = copy.deepcopy(data.get("root", {}))
        root_data.pop("offset_x", None); root_data.pop("offset_y", None)
        for k, v in (getattr(obj, "prefab_overrides", None) or {}).items():
            root_data[k] = v
        root_data["name"] = obj.name
        root_data["x"] = obj.x
        root_data["y"] = obj.y
        new_root = object_from_dict(root_data)
        new_root.prefab_name = data.get("name")
        new_root.prefab_overrides = copy.deepcopy(getattr(obj, "prefab_overrides", {}) or {})
        new_root.prefab_member_key = None

        idx = world.objects.index(obj)
        world.objects[idx] = new_root
        if world.selected is obj:
            world.selected = new_root

        member_map = {}
        new_children = []
        for key, member_data in (data.get("members") or {}).items():
            new_name = self._instantiate_member(
                world, new_root, key, member_data, override_overrides=old_overrides.get(key))
            if new_name is not None:
                member_map[key] = new_name
                new_children.append(new_name)

        if hasattr(new_root, "children"):
            new_root.children = new_children
        new_root.prefab_member_map = member_map
        return new_root

    # ── Unlink (detach an instance from its prefab) ───────────────────────────

    def unlink(self, world, obj):
        """Break the connection between `obj` and its prefab — it (and
        its members, if any) become plain independent objects. The
        objects themselves are left exactly as they currently look."""
        by_name = {o.name: o for o in world.objects}
        for member_name in (getattr(obj, "prefab_member_map", None) or {}).values():
            member = by_name.get(member_name)
            if member is not None:
                member.prefab_name = None
                member.prefab_overrides = {}
                member.prefab_member_key = None
        obj.prefab_name = None
        obj.prefab_overrides = {}
        obj.prefab_member_map = {}
        obj.prefab_member_key = None
