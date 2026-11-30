"""Export (one-click .exe) tests.

Covers the friendly no-PyInstaller error, the exact PyInstaller command
line we build for a project (flags, --add-data lists, entry point + --play
argument), and the failure path when a project hasn't been saved yet.

The real PyInstaller binary is never invoked here — subprocess.Popen is
stubbed and `_find_pyinstaller` is forced to a deterministic value so the
tests stay hermetic and fast.
"""

import importlib.util
import os
import types

import pytest

_REAL_FIND_SPEC = importlib.util.find_spec


@pytest.fixture
def fake_pm(tmp_path):
    """A ProjectManager stand-in with a temp projects dir and one saved
    project file, matching export.py's expectations (projects_dir,
    _safe_name, and list of existing project json files)."""
    proj_dir = tmp_path / "projects"
    proj_dir.mkdir()
    (proj_dir / "My Game.json").write_text('{"objects": []}', encoding="utf-8")
    pm = types.SimpleNamespace(
        projects_dir=str(proj_dir),
        _safe_name=lambda name: name,   # identity — filename == project name
    )
    return pm


class _FakeProc:
    returncode = 0

    def __init__(self, cmd, **kwargs):
        self.stdout = iter([
            "INFO: PyInstaller: Building EXE",
            "INFO: PyInstaller: completed!",
        ])

    def wait(self):
        pass


def _install_fakes(monkeypatch, fake_pm):
    import export as export_module
    import project_manager as pm_module
    # export_project does `from project_manager import ProjectManager` at call
    # time, so patching the SOURCE module attribute routes it to our fake.
    monkeypatch.setattr(pm_module, "ProjectManager", lambda: fake_pm)
    monkeypatch.setattr(export_module, "_find_pyinstaller", lambda: ["python", "-m", "PyInstaller"])
    monkeypatch.setattr(export_module.subprocess, "Popen", _FakeProc)
    return export_module


def test_missing_pyinstaller_raises_friendly_error(monkeypatch):
    import export as export_module
    monkeypatch.setattr(export_module.shutil, "which", lambda name: None)
    # PyInstaller may genuinely be installed on the dev box — simulate it
    # being absent so the friendly-install-this URL branch actually runs.
    monkeypatch.setattr(importlib.util, "find_spec",
                        lambda name: None if name == "PyInstaller" else _REAL_FIND_SPEC(name))
    with pytest.raises(export_module.ExportError, match="pip install pyinstaller"):
        export_module._find_pyinstaller()


def test_export_project_builds_correct_command(monkeypatch, fake_pm, tmp_path):
    import export as export_module
    cmd = {}

    class SpyProc(_FakeProc):
        def __init__(self, command, **kwargs):
            cmd["argv"] = command
            dist_i = command.index("--distpath")
            dist = command[dist_i + 1]
            name_i = command.index("--name")
            os.makedirs(dist, exist_ok=True)
            exe = os.path.join(dist, command[name_i + 1]
                               + (".exe" if os.name == "nt" else ""))
            with open(exe, "w", encoding="utf-8") as f:
                f.write("")
            super().__init__(command, **kwargs)

    export_module = _install_fakes(monkeypatch, fake_pm)
    monkeypatch.setattr(export_module.subprocess, "Popen", SpyProc)

    captured = []
    exe = export_module.export_project(
        "My Game", log=captured.append, dist_dir=str(tmp_path / "build"))

    argv = cmd["argv"]
    assert argv[0] == "python"
    assert "--onefile" in argv
    assert "--noconsole" in argv
    assert "--name" in argv and argv[argv.index("--name") + 1] == "My Game"
    assert argv[-1] == "launcher.py"            # sole entry script, no app args
    assert "--play" not in argv                 # PyInstaller can't pass those
    assert argv.count("--add-data") >= 2
    # the autoplay marker file exists and is bundled to the app root
    marker = os.path.join(str(tmp_path / "build"), "autoplay.txt")
    assert os.path.exists(marker)
    with open(marker, encoding="utf-8") as f:
        assert f.read().strip() == "My Game"
    assert (marker + os.pathsep + ".") in argv
    # every --add-data SOURCE must be absolute — PyInstaller resolves them
    # against the spec dir (build/export), which would otherwise miss assets/
    for i, arg in enumerate(argv):
        if arg == "--add-data" and argv[i + 1].split(os.pathsep)[0]:
            src = argv[i + 1].split(os.pathsep)[0]
            assert os.path.isabs(src), f"add-data source not absolute: {src}"
            assert os.path.exists(src), f"add-data source missing: {src}"
    assert os.path.exists(exe)
    assert captured  # the fake's stdout lines were streamed to the log


def test_export_project_rejects_unsaved_project(monkeypatch, tmp_path):
    import export as export_module
    fake_pm = types.SimpleNamespace(
        projects_dir=str(tmp_path / "empty"),
        _safe_name=lambda name: name,
    )
    export_module = _install_fakes(monkeypatch, fake_pm)
    with pytest.raises(export_module.ExportError, match="not saved"):
        export_module.export_project("Ghost Project")


def test_export_project_raises_on_pyinstaller_failure(monkeypatch, fake_pm, tmp_path):
    import export as export_module

    class FailingProc(_FakeProc):
        returncode = 1

        def __init__(self, command, **kwargs):
            self.stdout = iter(["ERROR: Something broke"])
            super().__init__(command, **kwargs)

    export_module = _install_fakes(monkeypatch, fake_pm)
    monkeypatch.setattr(export_module.subprocess, "Popen", FailingProc)
    with pytest.raises(export_module.ExportError, match="exit code 1"):
        export_module.export_project("My Game", dist_dir=str(tmp_path / "build"))