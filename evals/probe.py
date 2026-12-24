"""Compares ways of reading a window. Only for finding out which is fastest."""
import os, subprocess, sys, time, statistics
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parents[1])); sys.path.insert(0, str(Path(__file__).parent))
import speed
from benchmate import system, windows
from benchmate.desktop import USABLE

P = dict(type=30003, name=30005, box=30001, off=30022, on=30010, aid=30011, cls=30012, pid=30002, pw=30019)

def timed(what, job, times=3):
    took, out = [], None
    for _ in range(times):
        b = time.perf_counter()
        try: out = job()
        except Exception as e: out = f"{type(e).__name__}: {e}"
        took.append(time.perf_counter() - b)
    print(f"  {statistics.median(took)*1000:8.0f} ms  {what}: {out}", flush=True)

def methods(ui, handle):
    cl = ui.uiautomation._AutomationClient.instance(); a, core = cl.IUIAutomation, cl.UIAutomationCore
    def request(scope):
        r = a.CreateCacheRequest()
        for p in P.values(): r.AddProperty(p)
        r.TreeScope = scope
        return r
    one, true = request(1), a.CreateTrueCondition()
    control = a.ControlViewCondition
    root = a.ElementFromHandle(handle)
    def level(cond, limit=90, most=20):
        waiting, items, calls, seen, end = [root], 0, 0, 0, time.time() + most
        while waiting and items < limit and time.time() < end:
            e = waiting.pop(0); kids = e.FindAllBuildCache(2, cond, one); calls += 1
            for i in range(kids.Length):
                k = kids.GetElement(i); seen += 1
                off, on, name = k.CachedIsOffscreen, k.CachedIsEnabled, k.CachedName
                b = k.CachedBoundingRectangle
                shown = b.right > b.left and not off
                if shown and on and name and ui.uiautomation.ControlTypeNames.get(k.CachedControlType) in USABLE: items += 1
                if shown: waiting.append(k)
        return f"{items} items, {calls} calls, {seen} seen"
    ids = [k for k, v in ui.uiautomation.ControlTypeNames.items() if v in USABLE or v == "TextControl"]
    def cond(only_seen=True):
        c = a.CreatePropertyCondition(30003, ids[0])
        for i in ids[1:]: c = a.CreateOrCondition(c, a.CreatePropertyCondition(30003, i))
        return a.CreateAndCondition(c, a.CreatePropertyCondition(30022, False)) if only_seen else c
    c1, c2 = cond(), cond(False)
    def every(c):
        found = root.FindAllBuildCache(4, c, one); names = 0
        for i in range(found.Length):
            k = found.GetElement(i); names += bool(k.CachedName); k.CachedBoundingRectangle
        return f"{found.Length} found, {names} named"
    def sub():
        r = request(7); r.TreeFilter = control
        e = root.BuildUpdatedCache(r); n = 0; w = [e]
        while w:
            x = w.pop(); n += 1; kids = x.GetCachedChildren()
            if kids: w += [kids.GetElement(i) for i in range(kids.Length)]
        return n
    timed("level by level, all controls", lambda: level(true))
    timed("level by level, control view", lambda: level(control))
    timed("level by level, to the end", lambda: level(control, 10**6))
    timed("all at once, visible only", lambda: every(c1))
    timed("all at once, also hidden", lambda: every(c2))
    timed("the whole tree in one go", sub)
    def old():
        n = len(speed.desktop._scan.__func__(speed.desktop, ui)); return f"{n} items, {len(speed.desktop._texts)} texts"
    timed("as it is now", old)

def main():
    d = speed.desktop
    subprocess.Popen([windows._browser_path("edge"), "--no-first-run", "--new-window",
                      f"--user-data-dir={speed.home / 'edge'}", speed.SHOP])
    w = speed.find("Parts shop"); time.sleep(4); d.use(w)
    print("EDGE"); d._call(lambda ui: methods(ui, w[0]))
    f = speed.home / "P"; f.mkdir()
    for n in range(60): (f / f"part {n:02}.txt").write_text("x")
    os.startfile(f); w = speed.find("P - File Explorer"); time.sleep(2); d.use(w)
    print("EXPLORER"); d._call(lambda ui: methods(ui, w[0]))
    subprocess.Popen(["notepad.exe"]); w = speed.find("Notepad"); d.use(w)
    print("NOTEPAD"); d._call(lambda ui: methods(ui, w[0]))
    os.startfile("ms-settings:about"); w = speed.find("Settings"); time.sleep(3); d.use(w)
    print("SETTINGS"); d._call(lambda ui: methods(ui, w[0]))
main(); sys.stdout.flush(); os._exit(0)
