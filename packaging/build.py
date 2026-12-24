"""Makes one file that installs Benchmate, for people without Python. Runs on Windows:

    python packaging/build.py            makes dist/BenchmateSetup.exe

What it installs is a normal Python of its own and Benchmate's own files next to it, so the button
"Update" works as with any other copy.

    Benchmate/python/   Python with everything Benchmate needs
    Benchmate/app/      the files of this repository that Benchmate runs
"""

import compileall
import re
import shutil
import subprocess
import sys
from pathlib import Path

import tomllib

HERE = Path(__file__).resolve().parent
SOURCE, DIST = HERE.parent, HERE.parent / "dist"
WHOLE = DIST / "Benchmate"
PYTHON, APP = WHOLE / "python", WHOLE / "app"
# Of Python itself, what Benchmate never uses
NOT_NEEDED = ("Doc", "Tools", "include", "libs", "Scripts", "Lib/test", "Lib/idlelib",
              "Lib/site-packages", "Lib/turtledemo")
FILES = ("benchmate", "docs", "pyproject.toml", "README.md", "THIRD-PARTY.md")
ISCC = [Path(root) / "Inno Setup 6" / "ISCC.exe" for root in (
    r"C:\Program Files (x86)", r"C:\Program Files")]


def run(*command: object) -> None:
    print(">", *command, flush=True)
    subprocess.run([str(c) for c in command], check=True)


def main() -> None:
    shutil.rmtree(DIST, ignore_errors=True)
    WHOLE.mkdir(parents=True)
    print("Copying Python", sys.version.split()[0], flush=True)
    shutil.copytree(sys.base_prefix, PYTHON, ignore=lambda folder, names: {
        n for n in names if n == "__pycache__" or (
            Path(folder, n).relative_to(sys.base_prefix).as_posix() in NOT_NEEDED)})
    python = PYTHON / "python.exe"
    run(python, "-m", "ensurepip")
    project = tomllib.loads((SOURCE / "pyproject.toml").read_text(encoding="utf-8"))["project"]
    run(python, "-m", "pip", "install", "--no-warn-script-location", "--disable-pip-version-check",
        *project["dependencies"])
    for name in FILES:
        if (SOURCE / name).is_dir():
            shutil.copytree(SOURCE / name, APP / name,
                            ignore=shutil.ignore_patterns("__pycache__"))
        elif (SOURCE / name).exists():
            shutil.copy2(SOURCE / name, APP / name)
    # Where Benchmate is, as seen from here, so it can be installed anywhere
    (PYTHON / "Lib" / "site-packages" / "benchmate.pth").write_text("..\\..\\..\\app\n")
    compileall.compile_dir(WHOLE, quiet=2, workers=0, stripdir=str(WHOLE))
    run(python, "-c", "import benchmate.ui, benchmate.workshop.shapes, sherpa_onnx, webview")
    run(python, "-c", "from benchmate.ui import badge; badge().save(r'%s', sizes=[(16, 16), "
        "(32, 32), (48, 48), (64, 64), (256, 256)])" % (WHOLE / "benchmate.ico"))
    size = sum(f.stat().st_size for f in WHOLE.rglob("*") if f.is_file())
    print(f"{size / 1e6:.0f} MB in {sum(1 for _ in WHOLE.rglob('*'))} files", flush=True)
    version = re.search(r'"(.+)"', (SOURCE / "benchmate" / "__init__.py").read_text())[1]
    compiler = next((p for p in ISCC if p.exists()), None) or shutil.which("iscc")
    if not compiler:
        raise SystemExit("Install Inno Setup first: https://jrsoftware.org/isinfo.php")
    run(compiler, "/Qp", f"/DVersion={version}", f"/DWhole={WHOLE}", f"/O{DIST}",
        HERE / "benchmate.iss")
    made = DIST / "BenchmateSetup.exe"
    print(f"{made} with {made.stat().st_size / 1e6:.0f} MB")


if __name__ == "__main__":
    main()
