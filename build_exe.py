"""Build a portable Windows exe: dist/Motion-Extraction.exe

Run with the global Python (needs PyInstaller, OpenCV, NumPy, Pillow, segno, av):
    C:\\Python314\\python.exe build_exe.py
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys

from make_icon import write_ico

HERE = os.path.dirname(os.path.abspath(__file__))
BUILD = os.path.join(HERE, "build")
ICON = os.path.join(BUILD, "icon.ico")


def main() -> int:
    write_ico(ICON)
    cmd = [
        sys.executable, "-m", "PyInstaller",
        "--noconfirm", "--clean", "--onefile", "--windowed",
        "--name", "Motion-Extraction",
        "--icon", ICON,
        "--hidden-import", "av",
        "--hidden-import", "segno",
        "--hidden-import", "help_qr",
        "--distpath", os.path.join(HERE, "dist"),
        "--workpath", BUILD,
        "--specpath", BUILD,
        "--exclude-module", "matplotlib",
        "--exclude-module", "scipy",
        "--exclude-module", "pandas",
        "--exclude-module", "IPython",
        "--exclude-module", "pytest",
        os.path.join(HERE, "app.py"),
    ]
    result = subprocess.run(cmd, cwd=HERE)
    if result.returncode:
        return result.returncode
    exe = os.path.join(HERE, "dist", "Motion-Extraction.exe")
    print("built:", exe, f"{os.path.getsize(exe) / 1e6:.1f} MB")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
