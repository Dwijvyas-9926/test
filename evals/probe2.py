"""What a browser window says while a page is loading."""
import os, subprocess, sys, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
import speed
from benchmate import windows
d = speed.desktop
def look(ui, handle, note, seconds=4):
    began, last = time.time(), None
    while time.time() - began < seconds:
        t = time.time(); d._scan(ui); took = time.time() - t
        root = d._root(ui)
        labels = [i["label"] for i in d._items]
        doc = root.DocumentControl(searchDepth=12)
        has = doc.Exists(0, 0)
        kids = len(doc.GetChildren()) if has else -1
        now = (root.Name[:30], [l for l in labels if l.lower().startswith(("refresh", "stop", "reload", "back", "forward"))], has and doc.Name, kids, len(labels), len(d._texts))
        if now != last: print(f"  {note} {t - began:5.2f}s (read in {took:.2f}) {now}", flush=True)
        last = now
        time.sleep(.05)
subprocess.Popen([windows._browser_path("edge"), "--no-first-run", "--new-window", f"--user-data-dir={speed.home / 'edge'}", speed.SHOP])
w = speed.find("Parts shop"); time.sleep(4); d._window = w
d._call(lambda ui: look(ui, w[0], "first look"))
print(d.use(w)[:900])
for link in ("late page", None, "second page"):
    if link is None:
        d.press("alt+left"); continue
    n = d.named(link)
    def job(ui):
        d._items[n - 1]["control"].GetInvokePattern().Invoke(0)
        look(ui, w[0], link)
    d._call(job)
def nav(ui):
    d._front(ui); ui.SendKeys("{Ctrl}l", waitTime=.1); ui.SendKeys(speed.SHOP + "/late{Enter}", waitTime=0); look(ui, w[0], "address")
d._call(nav)
sys.stdout.flush(); os._exit(0)
