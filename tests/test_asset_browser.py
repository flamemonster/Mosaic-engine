"""Headless tests for bulk folder import in the Asset Library."""

import os
import shutil
import tempfile

import pytest
import pygame


@pytest.fixture
def tmp_project(monkeypatch):
    """Run inside a throwaway cwd so assets/ lands in temp, not the repo."""
    tmp = tempfile.mkdtemp(prefix="folder_import_")
    monkeypatch.chdir(tmp)
    try:
        yield tmp
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


@pytest.fixture
def source_dir():
    tmp = tempfile.mkdtemp(prefix="src_")
    os.makedirs(os.path.join(tmp, "sub"), exist_ok=True)
    for name, data in [("a.png", b"png-a"), ("b.jpg", b"jpg-b"),
                       ("skip.txt", b"text"), ("sub/c.png", b"png-c")]:
        with open(os.path.join(tmp, name), "wb") as f:
            f.write(data)
    try:
        yield tmp
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def test_folder_import_gathers_matching_exts(tmp_project, source_dir, monkeypatch):
    import asset_browser_ui as ab

    panel = ab.AssetLibraryPanel()
    panel.tab = "Images"
    monkeypatch.setattr(ab, "_open_folder_dialog", lambda *a, **k: source_dir)

    result = panel._do_import_folder()
    assert result[0] == "imported"
    assert result[1] == 3

    copied = []
    for root, _, files in os.walk("assets"):
        for fn in files:
            copied.append(os.path.relpath(os.path.join(root, fn), "assets").replace("\\", "/"))
    assert sorted(copied) == ["a.png", "b.jpg", "c.png"]
    assert all(p in [a["path"] for a in panel._images]
               for p in ["assets/a.png", "assets/b.jpg", "assets/c.png"])


def test_folder_import_skips_unrelated_tab(tmp_project, source_dir, monkeypatch):
    import asset_browser_ui as ab

    panel = ab.AssetLibraryPanel()
    panel.tab = "Fonts"
    monkeypatch.setattr(ab, "_open_folder_dialog", lambda *a, **k: source_dir)
    result = panel._do_import_folder()
    assert result == ("imported", 0)   # no .ttf/.otf in the folder


def test_folder_import_cancelled(tmp_project, monkeypatch):
    import asset_browser_ui as ab

    panel = ab.AssetLibraryPanel()
    monkeypatch.setattr(ab, "_open_folder_dialog", lambda *a, **k: "")
    assert panel._do_import_folder() is None


# ── Image list de-duplication (registry vs. disk-scan paths) ─────────────────

def _write_png(path):
    surf = pygame.Surface((8, 8))
    surf.fill((10, 20, 30))
    pygame.image.save(surf, path)


def test_reload_images_dedupes_registry_and_disk_paths(tmp_project):
    """The registry stores os.path.normpath paths (backslashes on Windows)
    while the assets/ scan builds '/'-separated ones — the same file must
    not show up as two cards."""
    import asset_browser_ui as ab
    from animation import ASSETS

    os.makedirs("assets", exist_ok=True)
    _write_png(os.path.join("assets", "dupe.png"))
    saved = dict(ASSETS._surfaces)
    try:
        ASSETS.clear()
        assert ASSETS.load("assets/dupe.png") is not None   # normpath → assets\dupe.png

        panel = ab.AssetLibraryPanel()
        panel._reload_images()

        paths = [a["path"] for a in panel._images]
        assert paths == ["assets/dupe.png"]
    finally:
        ASSETS._surfaces.clear()
        ASSETS._surfaces.update(saved)


def test_reload_images_stays_deduped_across_reopens(tmp_project):
    import asset_browser_ui as ab
    from animation import ASSETS

    os.makedirs("assets", exist_ok=True)
    _write_png(os.path.join("assets", "dupe.png"))
    saved = dict(ASSETS._surfaces)
    try:
        ASSETS.clear()
        ASSETS.load("assets/dupe.png")

        panel = ab.AssetLibraryPanel()
        panel._reload_images()
        panel._reload_images()
        panel._reload_images()

        assert len(panel._images) == 1
    finally:
        ASSETS._surfaces.clear()
        ASSETS._surfaces.update(saved)


def test_image_key_normalises_separators_and_case():
    import os
    import asset_browser_ui as ab

    key = ab.AssetLibraryPanel._image_key
    # "/" and the platform separator resolve to the same asset.
    assert key("assets/a.png") == key(os.path.join("assets", "a.png"))
    # Relative and absolute references to the same file match too.
    assert key("assets/a.png") == key(os.path.abspath("assets/a.png"))
    assert key("assets/a.png") != key("assets/b.png")


# ── Favorites de-duplication ─────────────────────────────────────────────────

def test_favorites_collapse_duplicate_separator_keys(tmp_project):
    import json
    import asset_favorites as af
    os.makedirs("assets", exist_ok=True)
    with open(os.path.join("assets", "favorites.json"), "w") as f:
        json.dump(["image:assets/a.png", "image:assets\\a.png"], f)

    favs = af.FavoritesManager()
    assert favs.list_favorites() == [("image", "assets/a.png")]

    # Toggling through the other separator hits the same entry, not a new one.
    assert favs.toggle("image", "assets\\a.png") is False
    assert favs.list_favorites() == []