"""Moving files from plain words, and the clipboard."""

from pathlib import Path

import pytest

from benchmate import clips, system
from benchmate.commands import find
from benchmate.system import ControlError


@pytest.fixture
def place(make_brain, home):
    down, docs = home / "Downloads", home / "Documents"
    for path in ("Downloads/a.pdf", "Downloads/b.pdf", "Downloads/part.stl",
                 "Downloads/Avion/x.txt", "Documents/Lab/a.pdf", "Documents/Drone/readme.txt"):
        (home / path).parent.mkdir(parents=True, exist_ok=True)
        (home / path).write_text(path)
    return make_brain(folders=[str(down), str(docs)]), down, docs


def test_moving_and_undoing(place):
    brain, down, docs = place
    kind, text = brain.run("move part.stl from downloads to the drone folder")
    assert kind == "reply" and (docs / "Drone/part.stl").exists(), text
    assert "Put 1 back" in brain.run("undo the move")[1]
    assert (down / "part.stl").exists() and not (docs / "Drone/part.stl").exists()
    text = brain.run("move all pdfs from downloads to lab")[1]
    assert "2 items" in text and "a (2).pdf" in text  # nothing is overwritten
    assert (docs / "Lab/a.pdf").read_text() == "Documents/Lab/a.pdf"
    assert (docs / "Lab/a (2).pdf").read_text() == "Downloads/a.pdf"


def test_folders_copies_names_and_new_folders(place):
    brain, down, docs = place
    brain.run("shift the avion folder to documents")
    assert (docs / "Avion/x.txt").exists() and not (down / "Avion").exists()
    brain.run("copy the avion folder from documents to downloads")
    assert (docs / "Avion/x.txt").exists() and (down / "Avion/x.txt").exists()
    brain.run("rename part.stl to wing bracket")
    assert (down / "wing bracket.stl").exists()
    brain.run("make a folder called Prints in documents")
    assert (docs / "Prints").is_dir()
    brain.run("move the last downloaded stl to prints")
    assert (docs / "Prints/wing bracket.stl").exists()


def test_selected_files_and_unclear_names(place, monkeypatch, home):
    brain, down, docs = place
    chosen = [str(down / "a.pdf"), str(down / "b.pdf")]
    monkeypatch.setattr(system, "selected_files", lambda: chosen)
    brain.run("move these to drone")
    assert (docs / "Drone/a.pdf").exists() and (docs / "Drone/b.pdf").exists()
    (down / "twin").mkdir()
    (docs / "twin").mkdir()
    seen, before = [], brain.emit
    brain.emit = lambda kind, task_id, value: (before(kind, task_id, value), kind == "choice" and (
        seen.append([o.detail for o in value.options]), value.answer(False)))
    assert brain.run("move part.stl to twin")[1] == "Okay, I left it."
    assert len(set(seen[0])) == 2 and (down / "part.stl").exists()
    assert (down / "part.stl").exists()
    for other in ("move chrome to the left", "move the window to the right side"):
        assert "filing" not in str(find(brain, other))


def test_a_new_place_needs_a_yes(make_brain, home, tmp_path_factory):
    down, usb = home / "Downloads", tmp_path_factory.mktemp("usb")
    down.mkdir()
    (down / "a.pdf").write_text("a")
    asked = []
    brain = make_brain(folders=[str(down)])
    brain.approve = lambda request: asked.append(request.detail) or len(asked) > 1
    assert "leave it alone" in brain.run(f"move a.pdf from downloads to {usb}")[1]
    assert (down / "a.pdf").exists()
    brain.run(f"move a.pdf from downloads to {usb}")
    assert (usb / "a.pdf").exists() and asked == [str(usb.resolve())] * 2
    assert str(usb.resolve()) in brain.config.folders


def test_clipboard_history(make_brain, monkeypatch):
    brain, pasted = make_brain(), []
    for text in ("motor 2300 KV", "prop 5 inch", "motor 2300 KV", "https://example.com"):
        brain.clips.add(clips.Clip("text", text))
    brain.clips.add(clips.Clip("files", files=[Path("/x/test.stl")]))
    assert [str(c) for c in brain.clips.items] == [
        str(Path("/x/test.stl")), "https://example.com", "motor 2300 KV", "prop 5 inch"]
    assert "3. motor 2300 KV" in brain.run("what did I copy earlier")[1]
    assert brain.run("what did i copy about prop")[1] == "4. prop 5 inch"
    monkeypatch.setattr(brain.desktop, "use_front", lambda look=True: "Word")
    monkeypatch.setattr(brain.desktop, "write_here", pasted.append)
    brain.run("paste the second thing I copied")
    brain.run("paste number 4")
    assert pasted == ["https://example.com", "prop 5 inch"]
    with pytest.raises(ControlError):
        brain.clips.get(9)
    monkeypatch.setattr(clips, "write", pasted.append)
    brain.run("what is 15% of 800")
    brain.run("copy your answer")
    assert "120" in pasted[-1]


def test_the_ai_needs_the_user_to_mention_the_clipboard(make_brain, monkeypatch):
    brain, asked = make_brain(), []
    brain.clips.add(clips.Clip("text", "my address"))
    monkeypatch.setattr(brain, "approve", lambda request: asked.append(request.title) or False)
    assert "my address" not in brain.toolbox.execute(
        "clipboard", {"action": "history"}, brain.approve).text
    assert asked == ["Look at what you copied?"]
