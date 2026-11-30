"""Tests for the script snippet library — built-in starter snippets plus
the user-file overlay behaviour (save/load/delete/precedence)."""

import os

from script_library import BUILTIN_SCRIPTS, ScriptLibrary


def test_builtin_snippets_all_compile():
    for name, src in BUILTIN_SCRIPTS.items():
        compile(src, f"<builtin:{name}>", "exec")


def test_builtin_snippets_have_names():
    assert len(BUILTIN_SCRIPTS) >= 10
    assert any("on_update" in s for s in BUILTIN_SCRIPTS.values())


def test_list_includes_builtins_without_disk(tmp_path):
    lib = ScriptLibrary(str(tmp_path))
    names = lib.list_scripts()
    assert "Chase the player" in names
    assert names == sorted(names)


def test_load_builtin_without_disk(tmp_path):
    lib = ScriptLibrary(str(tmp_path))
    code = lib.load_script("Move + jump (platformer)")
    assert code and "JUMP_SPEED" in code


def test_load_unknown_returns_none(tmp_path):
    lib = ScriptLibrary(str(tmp_path))
    assert lib.load_script("does not exist") is None


def test_saved_user_file_overrides_builtin(tmp_path):
    lib = ScriptLibrary(str(tmp_path))
    name = "Lifecycle (on_start/on_update)"
    lib.save_script(name, "# user override\n")
    assert lib.load_script(name).strip() == "# user override"
    assert lib.is_builtin(name) is False


def test_delete_user_file_restores_builtin(tmp_path):
    lib = ScriptLibrary(str(tmp_path))
    name = "Lifecycle (on_start/on_update)"
    lib.save_script(name, "# user override\n")
    assert lib.delete_script(name) is True
    assert lib.is_builtin(name) is True
    assert "def on_start" in lib.load_script(name)


def test_exists_covers_builtins_and_user(tmp_path):
    lib = ScriptLibrary(str(tmp_path))
    assert lib.exists("Chase the player") is True
    lib.save_script("my custom helper", "x = 1")
    assert lib.exists("my custom helper") is True
    assert lib.exists("nope") is False


def test_builtin_source_is_written_to_disk_on_save(tmp_path):
    lib = ScriptLibrary(str(tmp_path))
    code = lib.load_script("Face the mouse / aim")
    lib.save_script("Face the mouse / aim", code)
    files = [f for f in os.listdir(str(tmp_path)) if f.endswith(".py")]
    assert len(files) == 1
    assert files[0] == "Face the mouse  aim.py"   # '/' sanitized away
    with open(os.path.join(str(tmp_path), files[0]), encoding="utf-8") as f:
        assert "face_toward" in f.read()


def test_list_does_not_duplicate_overridden_builtin(tmp_path):
    lib = ScriptLibrary(str(tmp_path))
    lib.save_script("HUD label sync", "# override\n")
    count = sum(1 for n in lib.list_scripts() if n == "HUD label sync")
    assert count == 1
    assert lib.load_script("HUD label sync") == "# override\n"


def test_custom_dir_ignores_global_user_files(tmp_path, monkeypatch):
    """A ScriptLibrary pointed at its own dir must not read user files from
    the project-global assets/scripts/ dir."""
    import script_library as sl
    fake_global = tmp_path / "globaldir"
    fake_global.mkdir()
    (fake_global / "zzz_user_script.py").write_text("x = 1", encoding="utf-8")
    monkeypatch.setattr(sl, "SCRIPTS_DIR", str(fake_global))

    lib = ScriptLibrary(str(tmp_path / "mylib"))
    assert "zzz_user_script" not in lib.list_scripts()

    # A user file in the library's OWN dir is picked up normally
    lib.save_script("own helper", "x = 1")
    assert "own helper" in lib.list_scripts()


def test_delete_builtin_without_user_file_is_noop(tmp_path):
    lib = ScriptLibrary(str(tmp_path))
    assert lib.delete_script("Chase the player") is False