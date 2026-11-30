"""
animation_assets.py — Reusable animation clips as standalone assets.

A Sprite's AnimationClips normally live embedded in that one Sprite
(Sprite.animator.clips). This lets you save a clip as a standalone,
named asset on disk (assets/animations/*.anim.json) and apply it to ANY
Sprite from the Asset Library's Animations tab — handy for a walk cycle
or hit-flash you want to reuse across multiple characters/enemies.
"""

import os
import json


ANIM_DIR = os.path.join("assets", "animations")


class AnimationAssetManager:
    def __init__(self, anim_dir=None):
        self.anim_dir = anim_dir or ANIM_DIR
        os.makedirs(self.anim_dir, exist_ok=True)

    def _safe_name(self, name):
        return "".join(c for c in name if c.isalnum() or c in " _-").strip() or "clip"

    def _path(self, name):
        return os.path.join(self.anim_dir, self._safe_name(name) + ".anim.json")

    def list_clips(self):
        names = []
        for f in os.listdir(self.anim_dir):
            if f.endswith(".anim.json"):
                names.append(f[:-len(".anim.json")])
        return sorted(names)

    def exists(self, name):
        return os.path.exists(self._path(name))

    def delete_clip(self, name):
        path = self._path(name)
        if os.path.exists(path):
            os.remove(path)
            return True
        return False

    def rename_clip(self, old_name, new_name):
        old_path, new_path = self._path(old_name), self._path(new_name)
        if os.path.exists(old_path) and not os.path.exists(new_path):
            os.rename(old_path, new_path)
            return True
        return False

    def save_clip(self, name, clip):
        """clip is an animation.AnimationClip instance."""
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

    def apply_to_sprite(self, name, sprite, new_clip_name=None):
        """Instantiate the saved clip and add it to `sprite`'s animator.
        Returns the new AnimationClip, or None if the asset doesn't exist
        or its source images can't be found."""
        data = self.load_clip_data(name)
        if data is None:
            return None
        from animation import AnimationClip
        data = dict(data)
        if new_clip_name:
            data["name"] = new_clip_name
        try:
            clip = AnimationClip.from_dict(data)
        except Exception as e:
            print(f"[AnimationAssetManager] couldn't apply '{name}': {e}")
            return None
        sprite.animator.add_clip(clip)
        return clip
