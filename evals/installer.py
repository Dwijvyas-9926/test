"""Installs the finished BenchmateSetup.exe like somebody without Python, uses it, updates it and
takes it off again. Windows only, for a machine that nobody uses:

    python evals/installer.py dist/BenchmateSetup.exe
"""

import ctypes
import hashlib
import json
import os
import subprocess
import sys
import tempfile
import time
import winreg
from pathlib import Path

setup = Path(sys.argv[1]).resolve()
target = Path(os.environ["LOCALAPPDATA"], "Programs", "Bench mate")  # a space must not matter
data = Path(os.environ["APPDATA"], "Benchmate")
menu = Path(os.environ["APPDATA"], "Microsoft/Windows/Start Menu/Programs/Benchmate.lnk")
root = os.environ["SystemRoot"]
# No Python and nothing else of this machine on the path
bare = {k: v for k, v in os.environ.items() if not k.upper().startswith(("PYTHON", "PIP"))} | {
    "PATH": rf"{root}\System32;{root};{root}\System32\WindowsPowerShell\v1.0"}
python, failed = target / "python" / "python.exe", 0


def check(name, fine, more=""):
    global failed
    failed += not fine
    print("PASS" if fine else "FAIL", name, more, flush=True)


def ask(code, seconds=180):
    done = subprocess.run([str(python), "-c", code], capture_output=True, text=True, env=bare,
                          cwd=target / "app", timeout=seconds, encoding="utf-8", errors="replace")
    return (done.stdout.strip() if not done.returncode else
            f"error {done.returncode}: {done.stderr.strip()[-600:]}")


def until(done, seconds):
    end = time.time() + seconds
    while time.time() < end:
        if value := done():
            return value
        time.sleep(.3)
    return None


def window():
    return ctypes.windll.user32.FindWindowW(None, "Benchmate")


def starts_by_itself():
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                            r"Software\Microsoft\Windows\CurrentVersion\Run") as key:
            return winreg.QueryValueEx(key, "Benchmate")[0]
    except OSError:
        return ""


began = time.time()
subprocess.run([str(setup), "/VERYSILENT", "/SUPPRESSMSGBOXES", f"/DIR={target}"], env=bare,
               check=True, timeout=600)
check("installed", python.is_file(), f"in {time.time() - began:.0f} s")
check("it is in the Start menu", menu.is_file())
check("it knows where it is", str(target) in ask("import benchmate; print(benchmate.__file__)"),
      ask("import benchmate; print(benchmate.__version__, benchmate.__file__)"))

# Files of Microsoft's that this machine has and a new laptop may not have
print("from Windows itself:", ask("""
import ctypes, os, psutil
import benchmate.ui, benchmate.workshop.shapes, sherpa_onnx, webview, numpy, sounddevice
print(sorted({os.path.basename(m.path).lower() for m in psutil.Process().memory_maps()
              if 'system32' in m.path.lower() and any(
                  w in m.path.lower() for w in ('msvcp', 'vcomp', 'vcruntime', 'concrt'))}))"""))

made = ask("""
import tempfile
from pathlib import Path
from benchmate.workshop import cad, enclosure, spoken
print(spoken.answer('what torque does a motor give at 200 watts and 5000 rpm'))""")
check("workshop sums", "0.382" in made, made[:300])
check("the CAD kernel", "ok" in (said := ask("""
from benchmate.workshop import shapes
print('ok')""")), said[:300])

data.mkdir(exist_ok=True)
(data / "config.json").write_text(json.dumps({"voice": False, "name": "Sam"}))
began = time.time()
subprocess.Popen(["cmd", "/c", "start", "", str(menu)], env=bare)
check("it opens from the Start menu", bool(until(window, 90)), f"in {time.time() - began:.0f} s")
time.sleep(5)
check("and stays open", bool(window()))

# A newer version over it, while it runs
subprocess.run([str(setup), "/VERYSILENT", "/SUPPRESSMSGBOXES", f"/DIR={target}"], env=bare,
               check=True, timeout=600)
check("installed again while it was open", python.is_file() and not window())
check("the settings are still there", json.loads(
    (data / "config.json").read_text(encoding="utf-8")).get("name") == "Sam")

# The button Update, with these files as if they were a new release
release = Path(tempfile.mkdtemp()) / "benchmate.zip"
subprocess.run(["git", "archive", "--format=zip", "--prefix=benchmate/", "-o", str(release),
                "HEAD"], check=True)
digest = hashlib.sha256(release.read_bytes()).hexdigest()
prepared = f"""
from benchmate import __version__, update
update.__version__ = "0.0.1"
update._release = lambda: update.Release(
    __version__, {release.as_uri()!r}, {release.stat().st_size}, DIGEST)
try:
    update.install()
    print("done")
except update.UpdateError as error:
    print(error)
"""
said = ask(prepared.replace("DIGEST", repr("0" * 64)), 300)
check("a changed update is refused", "not the file that was published" in said, said[-300:])
said = ask(prepared.replace("DIGEST", repr(digest)), 900)
check("it updates itself", said.endswith("done"), said[-500:])
said = ask("import benchmate, benchmate.ui; print(benchmate.__version__, benchmate.__file__)")
check("and works after that", str(target) in said, said)

ask("from benchmate import windows; windows.start_with_windows(True)")
check("it starts with Windows", str(target) in starts_by_itself(), starts_by_itself())
subprocess.run([str(target / "unins000.exe"), "/VERYSILENT", "/SUPPRESSMSGBOXES"], env=bare,
               check=True, timeout=300)
until(lambda: not target.exists(), 60)
left = [str(p.relative_to(target)) for p in target.rglob("*")][:5] if target.exists() else []
check("it is gone again", not target.exists() and not menu.exists() and not starts_by_itself(),
      f"{left} {starts_by_itself()}")
check("and what it remembers stayed, because nobody said to delete it",
      (data / "config.json").exists())
sys.exit(bool(failed))
