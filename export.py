"""
export.py — One-click standalone .exe export for the current project.

Bundles the engine's launcher with your project's .json and the assets/,
projects/ and input_actions.json folders into a single-file Windows .exe
via PyInstaller. The exported game autoplays the bundled project in a
resizable window (no launcher, no editor), so a player just double-clicks
the exe and plays.

Hard requirements (Python 3.12 toolchain):
    pip install pyinstaller

The exporter is engineered to give helpful errors when PyInstaller isn't
installed, rather than a confusing subprocess trace.
"""

import os
import shutil
import subprocess
import sys


class ExportError(Exception):
    pass


def _find_pyinstaller():
    """Return the command prefix to run PyInstaller, preferring the
    `pyinstaller` console script on PATH, else `python -m PyInstaller`."""
    exe = shutil.which("pyinstaller")
    if exe:
        return [exe]
    try:
        import importlib.util
        if importlib.util.find_spec("PyInstaller") is not None:
            return [sys.executable, "-m", "PyInstaller"]
    except Exception:
        pass
    raise ExportError(
        "PyInstaller is not installed.\n"
        "Install it once to enable export:  pip install pyinstaller")


def _sep():
    # PyInstaller --add-data uses os.pathsep on the BUNDLING machine.
    return os.pathsep


def export_project(project_name, log=print, dist_dir=None):
    """Build a standalone exe that plays PROJECT_NAME.

    `log(line)` receives each line of PyInstaller's output. Returns the
    path to the produced .exe. Raises ExportError with a helpful message
    if anything fatal happens (e.g. PyInstaller missing).

    PyInstaller can't bake default CLI args into a frozen app (there is no
    `--` pass-through — anything after the script name is parsed as its own
    options). So the exported project's name is embedded in a tiny marker
    file (autoplay.txt) bundled into the app root; launcher reads it when
    frozen and boots straight into that project.
    """
    from project_manager import ProjectManager

    pm = ProjectManager()
    safe = pm._safe_name(project_name)
    proj_file = os.path.join(pm.projects_dir, safe + ".json")
    if not os.path.exists(proj_file):
        raise ExportError(
            f"Project '{project_name}' is not saved yet — save it (Ctrl+S) "
            "before exporting.")

    dist_dir = dist_dir or os.path.join("build", "export")
    distpath = os.path.join(dist_dir, "dist")
    workpath = os.path.join(dist_dir, "work")
    specpath = dist_dir
    os.makedirs(distpath, exist_ok=True)
    os.makedirs(workpath, exist_ok=True)
    os.makedirs(specpath, exist_ok=True)

    # The marker the frozen app uses to know which project to autoplay.
    marker = os.path.abspath(os.path.join(dist_dir, "autoplay.txt"))
    with open(marker, "w", encoding="utf-8") as f:
        f.write(project_name)

    # Bundle the whole assets/ dir (sounds, images, fonts), the projects/
    # dir (so load_scene()/level sets keep working), the input actions file,
    # and the autoplay marker.
    # SOURCES MUST BE ABSOLUTE: PyInstaller resolves relative --add-data
    # paths against the spec's directory, and we point --specpath at the
    # build/export folder — a relative 'assets' would be hunted for inside
    # build/export/ and fail with "Unable to find".
    add_datas = []
    for src, target in (
        ("assets", "assets"),
        ("projects", "projects"),
        ("input_actions.json", "."),
        (marker, "."),
    ):
        if os.path.exists(src):
            add_datas.append(os.path.abspath(src) + _sep() + target)

    cmd = _find_pyinstaller() + [
        "--noconfirm",
        "--onefile",
        "--console" if os.name != "nt" else "--noconsole",
        "--name", safe,
        "--distpath", distpath,
        "--workpath", workpath,
        "--specpath", specpath,
        "--paths", os.getcwd(),
    ]
    for ad in add_datas:
        cmd += ["--add-data", ad]
    cmd += ["launcher.py"]

    log(f"Exporting '{project_name}' → {safe}.exe")
    log("Running: " + " ".join(cmd[:6]) + " …")

    proc = subprocess.Popen(
        cmd,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        bufsize=1,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    last_error = None
    for line in proc.stdout:
        line = line.rstrip()
        if line:
            log(line)
    proc.wait()
    if proc.returncode != 0:
        raise ExportError(
            f"PyInstaller failed (exit code {proc.returncode}). "
            "Read the build log above — usually a missing asset path.")

    exe = os.path.join(distpath, safe + (".exe" if os.name == "nt" else ""))
    if not os.path.exists(exe):
        raise ExportError("Build finished but no .exe was produced.")
    return exe


def reveal(path):
    """Open the folder containing `path` in the OS file manager."""
    folder = os.path.dirname(path) or "."
    if os.name == "nt":
        os.startfile(folder)
    elif sys.platform == "darwin":
        subprocess.Popen(["open", folder])
    else:
        subprocess.Popen(["xdg-open", folder])