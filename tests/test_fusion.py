"""The add-in runs inside Fusion, so here it runs against a small stand-in for Fusion."""

import importlib.util
import sys
import threading
import types
from pathlib import Path

import pytest

from benchmate import fusion
from benchmate.system import ControlError

ADDIN = Path(fusion.__file__).parent / "fusion_addin" / "BenchmateBridge.py"


class Thing(types.SimpleNamespace):
    pass


@pytest.fixture
def bridge(home, monkeypatch, tmp_path):
    """The real add-in, loaded with a pretend adsk module, and the Fusion class talking to it."""
    monkeypatch.setenv("APPDATA", str(tmp_path / "appdata"))
    handlers, active = [], []

    def save(path, *size):
        Path(path).write_text("made")
        return True

    def document(name, design=True):
        exporter = Thing(
            createSTEPExportOptions=lambda path, root: path,
            createSTLExportOptions=lambda root, path: path, execute=save)
        product = Thing(exportManager=exporter, rootComponent=1) if design else None
        return Thing(name=name, activate=lambda: active.append(name),
                     products=Thing(itemByProductType=lambda kind: product))

    class Documents(list):
        def open(self, file, visible):
            self.append(document(file.name))
            return self[-1]

    documents = Documents([document("AVION v12"), document("Drawing1", design=False)])
    saved = Thing(dataFiles=[Thing(name="Gimbal mount", fileExtension="f3d")], dataFolders=[])
    app = Thing(
        documents=documents, activeDocument=documents[0], unregisterCustomEvent=lambda e: None,
        registerCustomEvent=lambda e: Thing(add=handlers.append),
        fireCustomEvent=lambda e, text: handlers[0].notify(Thing(additionalInfo=text)),
        activeViewport=Thing(fit=lambda: None, saveAsImageFile=save),
        data=Thing(dataProjects=[Thing(rootFolder=Thing(dataFiles=[], dataFolders=[saved]))]))
    core = types.ModuleType("adsk.core")
    core.Application = Thing(get=lambda: app)
    core.CustomEventHandler = object
    design = types.ModuleType("adsk.fusion")
    design.Design = Thing(cast=lambda product: product)
    adsk = types.ModuleType("adsk")
    adsk.core, adsk.fusion, adsk.doEvents = core, design, lambda: None
    for name, module in (("adsk", adsk), ("adsk.core", core), ("adsk.fusion", design)):
        monkeypatch.setitem(sys.modules, name, module)
    spec = importlib.util.spec_from_file_location("BenchmateBridge", ADDIN)
    addin = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(addin)
    (tmp_path / "appdata" / "Autodesk" / "Autodesk Fusion 360" / "API").mkdir(parents=True)
    client = fusion.Fusion(
        tmp_path / "appdata" / "Benchmate", home, lambda: threading.Thread(
            target=addin.run, args=(None,)).start())
    client.active = active
    yield client
    addin.stop(None)


def test_exports_and_pictures_designs(bridge, home):
    step = bridge.export("avion", "stp")
    assert step.exists() and step.suffix == ".step" and step.is_relative_to(home)
    assert bridge.active == ["AVION v12"]
    assert bridge.picture("").suffix == ".png"
    assert bridge.export("gimbal mount", "stl").exists()  # not open yet, found in a project
    assert "Gimbal mount" in bridge.open_designs()
    assert (bridge.addins() / "BenchmateBridge" / "BenchmateBridge.manifest").exists()


def test_problems_are_explained(bridge):
    with pytest.raises(ControlError, match="No design called rocket"):
        bridge.export("rocket", "step")
    with pytest.raises(ControlError, match="not a design"):
        bridge.export("Drawing1", "step")
    with pytest.raises(ControlError, match="I can export"):
        bridge.export("avion", "exe")


def test_export_design_picture_it_and_send_both(make_brain, ai, home, bridge, monkeypatch):
    """"Export the STEP file of AVION in Fusion 360, screenshot it and send to Ravi"."""
    sent = []
    brain = make_brain()
    brain.fusion = bridge
    monkeypatch.setattr(brain, "open_whatsapp", lambda person: "Ravi Kumar")
    monkeypatch.setattr(brain.desktop, "send_chat", lambda *given: sent.append(given))

    def last_two(body):
        files = [m["content"].removeprefix("Saved ") for m in body["messages"]
                 if m["role"] == "tool"]
        ai.replies.insert(0, [("send_whatsapp", {"person": "Ravi", "files": files})])
        return chat(body)

    chat = ai.server.pages["/v1/chat/completions"]
    ai.replies += [[("fusion", {"action": "export", "design": "AVION design", "format": "step"})],
                   [("fusion", {"action": "picture", "design": "AVION"})]]
    calls = []

    def route(body):
        calls.append(1)
        return last_two(body) if len(calls) == 3 else chat(body)
    ai.server.pages["/v1/chat/completions"] = route
    ai.replies.append("Sent both to Ravi.")
    brain.answers.append((True,))
    assert brain.run("get the avion design out of fusion 360 as a step file with a picture, and "
                     "send both to ravi on whatsapp") == ("reply", "Sent both to Ravi.")
    title, text, files = sent[0]
    assert title == "Ravi Kumar" and [f.suffix for f in files] == [".step", ".png"]
    question = [v for k, v in brain.events if k == "approval"][0].request
    assert "To: Ravi Kumar\nFile: " in question.detail and ".step and " in question.spoken


def test_export_alone_needs_no_ai(make_brain, ai, bridge):
    brain = make_brain()
    brain.fusion = bridge
    for said in ("export step file of avion design in fusion 360", "Export AVION as STL in Fusion"):
        assert brain.run(said)[1].startswith("Saved ")
    assert ai.seen == []


@pytest.mark.parametrize("said, files", [
    ("export the step file of the Avion design in fusion 360, take a screenshot and send both to "
     "Ravi on WhatsApp", 2),
    ("expoet step file of avion design in fusion 360 , screenshot it and send to ravi on whatsapp",
     2),
    ("export the stl of avion and send it to ravi on whatsapp", 1),
])
def test_export_picture_and_send_in_one_go(make_brain, home, monkeypatch, said, files):
    brain, sent = make_brain(), []
    monkeypatch.setattr(brain.fusion, "export", lambda design, ending, stop: home / (
        f"{design.lower()}.{ending}"))
    monkeypatch.setattr(
        brain.fusion, "picture", lambda design, stop: home / f"{design.lower()}.png")
    monkeypatch.setattr(brain, "tool", lambda name, given: sent.append((name, given)) or "Sent.")
    assert brain.run(said) == ("reply", "Sent.")
    name, given = sent[0]
    assert name == "send_whatsapp" and given["person"].lower() == "ravi"
    assert [Path(f).stem for f in given["files"]] == ["avion"] * files


def test_two_designs_with_a_similar_name(bridge, monkeypatch):
    """The add-in lists them, the user says which, and one job asks only once."""
    asked = []
    bridge.choose = lambda title, found: asked.append((title, found)) or 1
    bridge.export("avion", "step")
    assert not asked  # only one is open
    app = sys.modules["adsk.core"].Application.get()
    folder = app.data.dataProjects[0].rootFolder.dataFolders[0]
    where = Thing(name="Racing")
    folder.dataFiles[:] = [
        Thing(name=n, fileExtension="f3d", id=n, parentFolder=where)
        for n in ("Frame left", "Frame right", "Frame right old")]
    bridge.export("frame", "step")
    bridge.picture("frame")
    assert [title for title, _ in asked] == ["Which frame?"]
    assert asked[0][1][1] == ("Frame right", "in Racing")
    assert app.documents[-1].name == "Frame right"
    bridge.export("frame right", "step")  # a full name is clear
    assert len(asked) == 1
