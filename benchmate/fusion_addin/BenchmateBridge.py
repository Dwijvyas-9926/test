"""Runs inside Fusion. Does the few things Benchmate asks for through files in one folder.

It can list, open, export and picture designs. It never changes or deletes them.
"""

import json
import os
import re
import threading
import time
import traceback

import adsk.core
import adsk.fusion

EVENT = "BenchmateBridgeRequest"
FOLDER = os.path.join(os.environ["APPDATA"], "Benchmate", "fusion")
app = None
handlers = []
stopping = threading.Event()


def run(context):
    global app
    app = adsk.core.Application.get()
    os.makedirs(FOLDER, exist_ok=True)
    stopping.clear()
    event = app.registerCustomEvent(EVENT)
    handler = Handler()
    event.add(handler)
    handlers.append(handler)
    threading.Thread(target=watch, daemon=True).start()


def stop(context):
    stopping.set()
    app.unregisterCustomEvent(EVENT)


def watch():
    """Fusion may only be used from its own thread, so requests are passed on as an event."""
    while not stopping.wait(0.3):
        with open(os.path.join(FOLDER, "alive"), "w") as f:
            f.write(str(time.time()))
        request = os.path.join(FOLDER, "request.json")
        if os.path.exists(request):
            try:
                with open(request, encoding="utf-8") as f:
                    text = f.read()
                os.remove(request)
                app.fireCustomEvent(EVENT, text)
            except OSError:
                pass  # still being written: next round


class Handler(adsk.core.CustomEventHandler):
    def notify(self, args):
        try:
            request = json.loads(args.additionalInfo)
            answer = {"id": request["id"], "ok": True, "result": act(request)}
        except Problem as problem:
            answer = {"id": request["id"], "ok": False, "result": str(problem)}
        except Exception:
            answer = {"id": request.get("id"), "ok": False,
                      "result": traceback.format_exc().strip().splitlines()[-1]}
        part = os.path.join(FOLDER, "answer.part")
        with open(part, "w", encoding="utf-8") as f:
            json.dump(answer, f)
        os.replace(part, os.path.join(FOLDER, "answer.json"))


class Problem(Exception):
    pass


def act(request):
    if request["action"] == "list":
        return [d.name for d in app.documents]
    document = find(request.get("design", ""), request.get("exact", ""))
    if isinstance(document, list):
        return {"several": document}
    document.activate()
    design = adsk.fusion.Design.cast(
        document.products.itemByProductType("DesignProductType"))
    if not design:
        raise Problem(f"{document.name} is not a design.")
    path = request["path"]
    if request["action"] == "picture":
        view = app.activeViewport
        view.fit()
        adsk.doEvents()
        if not view.saveAsImageFile(path, 1920, 1080):
            raise Problem("Fusion could not save the picture.")
        return document.name
    exporter, root = design.exportManager, design.rootComponent
    make = {
        ".step": lambda: exporter.createSTEPExportOptions(path, root),
        ".iges": lambda: exporter.createIGESExportOptions(path, root),
        ".sat": lambda: exporter.createSATExportOptions(path, root),
        ".f3d": lambda: exporter.createFusionArchiveExportOptions(path, root),
        ".stl": lambda: exporter.createSTLExportOptions(root, path),
        ".3mf": lambda: exporter.createC3MFExportOptions(root, path),
    }[os.path.splitext(path)[1]]
    if not exporter.execute(make()):
        raise Problem("Fusion could not export it.")
    return document.name


def plain(name):
    return "".join(c for c in name.lower() if c.isalnum())


def fits(names, wanted):
    """Positions of the names that fit. A full name, apart from its version, beats a part of one."""
    whole = [i for i, n in enumerate(names) if plain(re.sub(r" v\d+$", "", n)) == wanted
             or plain(n) == wanted]
    return whole or [i for i, n in enumerate(names) if wanted in plain(n)]


def find(name, exact=""):
    """The open document with this name, or the saved one, or the one in front without a name.
    A list of (name, where, exact) if the name fits several. exact is the one the user chose."""
    if not name:
        if not app.activeDocument:
            raise Problem("No design is open in Fusion.")
        return app.activeDocument
    wanted = plain(name)
    if exact.startswith("open:"):
        for document in app.documents:
            if document.name == exact[5:]:
                return document
    opened = [d for d in app.documents]
    opened = [opened[i] for i in fits([d.name for d in opened], wanted)]
    if opened and not exact:
        if len({d.name for d in opened}) == 1:
            return opened[0]
        return [(d.name, "open now", "open:" + d.name) for d in opened]
    matches = []
    for project in app.data.dataProjects:
        search(project.rootFolder, wanted, matches, 0)
    if not matches:
        raise Problem(f"No design called {name} was found in Fusion.")
    matches = [matches[i] for i in fits([f.name for f in matches], wanted)]
    if exact:
        matches = [f for f in matches if f.id == exact] or matches
    if len(matches) > 1:
        return [(f.name, "in " + f.parentFolder.name, f.id) for f in matches[:8]]
    return app.documents.open(matches[0], True)


def search(folder, wanted, matches, depth):
    for file in folder.dataFiles:
        if wanted in plain(file.name) and file.fileExtension == "f3d":
            matches.append(file)
    if depth < 5:
        for inner in folder.dataFolders:
            search(inner, wanted, matches, depth + 1)
