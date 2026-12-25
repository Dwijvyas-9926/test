"""Everyday requests, in the words people use, and what each one must do. AI means that the words
leave something open, so nothing may be done on a guess.

After changing everyday.txt or what a request does, read every changed line:
    python tests/test_everyday.py
"""

import os
import re
from datetime import datetime
from pathlib import Path

from pypdf import PdfWriter

LIST = Path(__file__).with_name("everyday.txt")
OPEN = [(1, "Untitled - Notepad", "Notepad.exe"), (2, "YouTube - Google Chrome", "chrome.exe"),
        (3, "WhatsApp", "WhatsApp.exe"), (4, "report - Word", "WINWORD.EXE"),
        (5, "Untitled - BambuStudio", "bambu-studio.exe")]
PROGRAMS = ("Notepad", "Google Chrome", "Word", "Excel", "WhatsApp", "Bambu Studio", "Spotify",
            "Autodesk Fusion", "Calculator", "Camera", "Visual Studio Code", "File Explorer",
            "PowerPoint")


def doing(home, patch):
    """Returns a function that says something to a brain with pretend windows."""

    from benchmate import later, office, state, system, tools, windows, wordfile
    from benchmate.brain import Brain
    from benchmate.config import Config
    from benchmate.core.tasks import State
    from benchmate.reading import Found
    from benchmate.web import WebError

    did, last = [], []

    def note(name, answer="Done."):
        def act(*given, **named):
            named.pop("look", None)
            given = [g[1] if isinstance(g, tuple) else g for g in (*given, *named.values())]
            given = [[p.name for p in g] if isinstance(g, list) else g for g in given]
            did.append(" ".join([name, *(g.name if isinstance(g, Path) else str(g)
                                         for g in given)]).strip())
            return answer
        return act
    documents, downloads = home / "Documents", home / "Downloads"
    (documents / "College").mkdir(parents=True)
    downloads.mkdir()
    for path in (documents / "resume.pdf", documents / "report.docx", documents / "notes.txt",
                 downloads / "test.stl", documents / "College" / "physics.pdf"):
        path.write_text("The meeting is on Monday.\nBuy glue.\n")
    (documents / "battery.csv").write_text("time (s),voltage (V)\n" + "\n".join(
        f"{i},{12 - i / 9:.2f}" for i in range(30)))
    pdf = PdfWriter()
    for _ in range(6):
        pdf.add_blank_page(200, 200)
    pdf.write(documents / "resume.pdf")
    pdf.write(documents / "College" / "physics.pdf")
    wordfile.write(documents / "report.docx", "Report", "The meeting is on Monday.")
    patch(system, "windows_open", lambda: list(OPEN))
    patch(system, "selected_files", lambda: [])
    for name in ("set_volume", "change_volume", "mute", "media", "set_brightness", "lock", "power",
                 "open_settings", "show_desktop", "arrange", "radio",
                 "bring_forward", "screen_off", "empty_bin"):
        patch(system, name, note(name))
    programs = [{"Name": n, "Target": n, "AppID": n} for n in PROGRAMS]
    patch(windows, "list_apps", lambda: programs)
    patch(windows, "list_programs", lambda: programs)

    def screenshot(folder, *_):
        did.append("screenshot")
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "Screen.png").write_text("x")
        return f"Saved {folder / 'Screen.png'}"
    patch(system, "screenshot", screenshot)
    patch(windows, "start_app", note("start"))
    patch(windows, "open_url", lambda url, browser: did.append(f"go to {url}"))
    patch(windows, "open_with_default", lambda path: did.append(f"open {Path(path).name}"))
    patch(windows, "can_open", lambda path: True)

    def pdf(path):
        pdf = PdfWriter()
        pdf.add_blank_page(99, 99)
        pdf.write(path.with_suffix(".pdf"))
        return path.with_suffix(".pdf")
    patch(office, "pdf", pdf)
    patch(windows, "start_with_file", lambda app, file: did.append(f"load {Path(file).name}"))
    patch(tools.Toolbox, "_appears", lambda self, name, before: True)

    bin_ = documents.parent / "bin"
    bin_.mkdir(exist_ok=True)
    thrown = []

    def recycle(path):
        did.append(f"recycle {Path(path).name}")
        thrown.append((Path(path), bin_ / Path(path).name))
        Path(path).replace(thrown[-1][1])
    patch(tools, "send2trash", recycle)

    def emit(kind, task, value):
        if kind == "approval":
            did.append(f"ASKS {value.request.title}")
            value.answer(True)
        elif kind == "choice":
            did.append(f"ASKS {value.title}")
            if not value.say("some words"):
                value.answer(False)
        elif kind in ("reply", "error"):
            last[:] = [value]
    brain = Brain(Config(folders=[str(documents), str(downloads)], name="Dev",
                         url="http://127.0.0.1:9/v1"), emit)
    brain.index.refresh()
    brain.names.met("Ravi Kumar")
    for name in ("use", "press", "write_here", "scroll", "open_file", "open_chat", "send_chat",
                 "put_text", "save_as"):
        patch(brain.desktop, name, note(name, "Ravi Kumar"))
    patch(brain.desktop, "use_front", lambda look=True: None)
    patch(brain.desktop, "find_exactly", lambda window: window)
    page = [Found("link", name, (0, 0, 9, 9), goes=f"https://{at}") for name, at in (
        ("Drone frames", "a.com/1"), ("Build a drone", "www.youtube.com/watch?v=1"),
        ("Frame shapes", "b.com/2"), ("Third one", "c.com/3"))]
    patch(brain.desktop, "items", lambda: page)
    patch(brain.desktop, "everything", lambda: page)
    patch(brain.desktop, "address", lambda: "https://www.google.com/search?q=x")
    patch(brain.desktop, "do", lambda step, found: did.append(f"do {step}"))
    patch(brain, "clipboard_text", lambda: "copied words")

    def nothing(query, limit=6):
        did.append(f"searches {query}")
        raise WebError("Nothing.")
    patch(brain.web, "search", nothing)
    patch(brain, "new_mail", note("mail"))
    patch(brain, "_think", lambda task, text: (did.append("AI") or "Hm.", State.COMPLETED))
    patch(brain, "research", lambda *given: did.append(
        " ".join(str(g) for g in ("research", *given) if g)) or "A report")
    patch(brain, "weather", note("weather"))
    patch(brain, "time_in", note("time in"))
    patch(later, "said", lambda when: "then")
    patch(state, "busy", note("busy"))
    patch(brain, "ask_ai", lambda prompt: did.append("compose") or "a text")

    def say(text):
        did.clear()
        brain.links.forget()  # what was done for one request must not change the next
        brain.submit(brain.names.fix(text)).thread.join(20)
        while thrown:  # the next request finds everything again
            old, now = thrown.pop()
            now.replace(old)
        answer = last[0].replace(f"({datetime.now():%-d %b})" if os.name != "nt" else
                                 f"({datetime.now():%#d %b})", "(today)")
        return "; ".join(did) or " ".join(re.sub(r"\S*[\\/]", "", answer).split())[:60]
    say.brain = brain
    return say


def lines():
    return [line.split(" => ") for line in LIST.read_text(encoding="utf-8").splitlines()
            if " => " in line]


def test_everyday_requests(tmp_path, monkeypatch):
    monkeypatch.setenv("BENCHMATE_HOME", str(tmp_path / "data"))
    monkeypatch.setattr("benchmate.brain.vault.get", lambda name: "")
    say = doing(tmp_path, monkeypatch.setattr)
    wrong = []
    for text, right in lines():
        if (seen := say(text)) != right:
            wrong.append(f"{text}\n    should: {right}\n    did:    {seen}")
    say.brain.close()
    say.brain.store.close()
    assert not wrong, "\n" + "\n".join(wrong)


if __name__ == "__main__":
    import os
    import tempfile
    home = Path(tempfile.mkdtemp())
    os.environ["BENCHMATE_HOME"] = str(home / "data")
    speak = doing(home, setattr)
    LIST.write_text("".join(f"{text} => {speak(text)}\n" for text, _ in lines()), encoding="utf-8")
