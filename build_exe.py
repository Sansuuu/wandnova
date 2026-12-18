"""Build WandNova standalone Windows release artifacts with PyInstaller.

Produces:
    release/WandNova-v1.0.0-win64.zip   (fast-launching portable folder with profiles/)
    release/WandNova.exe                (single-file standalone executable)
"""

from __future__ import annotations

import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

from core import __version__

ROOT = Path(__file__).resolve().parent
DIST_DIR = ROOT / "dist"
RELEASE_DIR = ROOT / "release"

COMMON_PYINSTALLER_ARGS = [
    "--noconfirm",
    "--clean",
    "--windowed",
    "--collect-all",
    "vgamepad",
    "--collect-submodules",
    "pynput",
    "--add-data",
    f"{ROOT / 'profiles'};profiles",
    "--hidden-import",
    "pynput.keyboard._win32",
    "--hidden-import",
    "pynput.mouse._win32",
]


def _build_onedir_zip() -> Path:
    cmd = [
        sys.executable,
        "-m",
        "PyInstaller",
        *COMMON_PYINSTALLER_ARGS,
        "--name",
        "WandNova",
        str(ROOT / "gui.py"),
    ]
    print("\n=== Building portable onedir bundle ===")
    subprocess.run(cmd, cwd=ROOT, check=True)

    app_dir = DIST_DIR / "WandNova"
    dst_profiles = app_dir / "profiles"
    dst_profiles.mkdir(parents=True, exist_ok=True)
    for item in (ROOT / "profiles").iterdir():
        if item.is_file():
            shutil.copy2(item, dst_profiles / item.name)
    for extra in ("README.md", "LICENSE"):
        src = ROOT / extra
        if src.is_file():
            shutil.copy2(src, app_dir / extra)

    RELEASE_DIR.mkdir(parents=True, exist_ok=True)
    zip_path = RELEASE_DIR / f"WandNova-v{__version__}-win64.zip"
    if zip_path.exists():
        zip_path.unlink()

    with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
        for file_path in sorted(app_dir.rglob("*")):
            if file_path.is_file():
                zf.write(file_path, arcname=file_path.relative_to(DIST_DIR))

    return zip_path


def _build_onefile_exe() -> Path:
    cmd = [
        sys.executable,
        "-m",
        "PyInstaller",
        *COMMON_PYINSTALLER_ARGS,
        "--onefile",
        "--name",
        "WandNova-OneFile",
        str(ROOT / "gui.py"),
    ]
    print("\n=== Building single-file WandNova.exe ===")
    subprocess.run(cmd, cwd=ROOT, check=True)

    RELEASE_DIR.mkdir(parents=True, exist_ok=True)
    src_exe = DIST_DIR / "WandNova-OneFile.exe"
    dst_exe = RELEASE_DIR / "WandNova.exe"
    shutil.copy2(src_exe, dst_exe)
    return dst_exe


def main() -> int:
    zip_path = _build_onedir_zip()
    exe_path = _build_onefile_exe()

    print("\n[OK] Release artifacts ready:")
    print(f"     {zip_path} ({zip_path.stat().st_size / (1024 * 1024):.1f} MB)")
    print(f"     {exe_path} ({exe_path.stat().st_size / (1024 * 1024):.1f} MB)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
