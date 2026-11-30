"""
rig_clip_assets.py — Reusable Rig (skeletal) animation clips as
standalone assets — the Rig Editor's equivalent of animation_assets.py
for sprite-sheet clips.

A RigClip normally lives embedded in ONE Group's RigAnimatorComponent
(rig.clips). This lets you save a clip to disk (assets/rig_clips/*.rig.json)
and apply it to a DIFFERENT Group later — the fix for "I built a walk
cycle on one character and can't reuse it on another."

MATCHING RULE: a clip's tracks are keyed by bone NAME — the name each
member object had inside the Group it was captured from. Applying a
saved clip to another Group only copies over the tracks whose bone name
also exists as a child of THAT group, and silently skips any that don't
match. So this "just works" across Groups built with matching member
names (e.g. every character has "Torso", "ArmL", "ArmR", "LegL", "LegR"
children) — you don't need identical rigs, just overlapping bone names.
"""

import os
import json


RIG_CLIPS_DIR = os.path.join("assets", "rig_clips")


class RigClipAssetManager:
    def __init__(self, clips_dir=None):
        self.clips_dir = clips_dir or RIG_CLIPS_DIR
        os.makedirs(self.clips_dir, exist_ok=True)

    def _safe_name(self, name):
        return "".join(c for c in name if c.isalnum() or c in " _-").strip() or "rig_clip"

    def _path(self, name):
        return os.path.join(self.clips_dir, self._safe_name(name) + ".rig.json")

    def list_clips(self):
        names = []
        for f in os.listdir(self.clips_dir):
            if f.endswith(".rig.json"):
                names.append(f[:-len(".rig.json")])
        return sorted(names)

    def exists(self, name):
        return os.path.exists(self._path(name))

    def delete_clip(self, name):
        path = self._path(name)
        if os.path.exists(path):
            os.remove(path)
            return True
        return False

    def save_clip(self, name, clip):
        """clip is a rig_animation.RigClip instance."""
        data = clip.to_dict()
        with open(self._path(name), "w") as f:
            json.dump(data, f, indent=2)
        return data

    def load_clip_data(self, name):
        path = self._path(name)
        if not os.path.exists(path):
            return None
        try:
            with open(path) as f:
                return json.load(f)
        except Exception:
            return None

    def apply_to_group(self, name, group_obj, new_clip_name=None):
        """Instantiate the saved clip onto `group_obj`'s RigAnimatorComponent
        (creating the component if it doesn't already have one), keeping
        only the tracks whose bone name matches one of the group's
        current children. Returns the new RigClip, or None if the asset
        doesn't exist or NO bone names matched at all (nothing useful to
        add)."""
        data = self.load_clip_data(name)
        if data is None:
            return None
        from rig_animation import RigClip

        comp = group_obj.components.get_by_type("RigAnimator")
        if comp is None:
            comp = group_obj.components.add_new("RigAnimator")

        data = dict(data)
        if new_clip_name:
            data["name"] = new_clip_name
        clip = RigClip.from_dict(data)

        member_names = set(getattr(group_obj, "children", []) or [])
        matched_tracks = {b: kfs for b, kfs in clip.tracks.items() if b in member_names}
        if not matched_tracks:
            return None
        clip.tracks = matched_tracks

        # Don't clobber an existing clip of the same name on this rig.
        base = clip.name
        n = 1
        while clip.name in comp.rig.clips:
            n += 1
            clip.name = f"{base}_{n}"

        comp.rig.add_clip(clip)
        return clip
