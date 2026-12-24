"""What the slicers keep about the choices of the user, after their window was open once."""
import json, os, subprocess, time
from pathlib import Path
exe = Path(os.environ["ProgramFiles"]) / "Bambu Studio" / "bambu-studio.exe"
p = subprocess.Popen([str(exe)]); time.sleep(45); subprocess.run(["taskkill", "/im", "bambu-studio.exe"]); time.sleep(8)
subprocess.run(["taskkill", "/f", "/im", "bambu-studio.exe"])
base = Path(os.environ["APPDATA"]) / "BambuStudio"
print([str(f.relative_to(base)) for f in list(base.rglob("*"))[:60]])
for conf in base.glob("*.conf"):
    text = conf.read_text(encoding="utf-8", errors="replace")
    print(conf.name, len(text), repr(text[-120:]))
    data = json.JSONDecoder().raw_decode(text.lstrip())[0]
    print({k: (v if len(str(v)) < 400 else str(v)[:400]) for k, v in data.items()})
for name in ("Bambu Lab A1 0.4 nozzle", "Bambu Lab A1 mini 0.4 nozzle", "Bambu Lab P1S 0.4 nozzle", "Bambu Lab A1", "Bambu Lab P1S", "Bambu Lab X1 Carbon", "Bambu Lab H2D"):
    for f in (exe.parent / "resources" / "profiles" / "BBL" / "machine").glob(name + ".json"):
        d = json.loads(f.read_text(encoding="utf-8")); print(f.name, {k: v for k, v in d.items() if "bed" in k or "plate" in k})
