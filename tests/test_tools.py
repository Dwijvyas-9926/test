import os
import time

import pytest

from benchmate import tools, windows
from benchmate.tools import ToolError, printable


def test_move_waits_for_approval_then_moves(toolbox, home):
    (home / "a.txt").write_text("a")
    target = home / "new" / "b.txt"
    plan = toolbox.plan("move_files", {"moves": [
        {"source": str(home / "a.txt"), "destination": str(target)},
    ]})
    assert (home / "a.txt").exists() and str(target) in plan.approval.detail
    assert plan.run() == "Moved 1 of 1."
    assert target.read_text() == "a"


def test_move_never_overwrites(toolbox, home):
    for name in ("a", "b", "c"):
        (home / name).write_text(name)

    def move(*pairs):
        return toolbox.plan("move_files", {"moves": [
            {"source": str(home / s), "destination": str(home / d)} for s, d in pairs
        ]})
    with pytest.raises(ToolError):
        move(("a", "b"))
    with pytest.raises(ToolError):
        move(("a", "new"), ("b", "new"))
    plan = move(("a", "late"), ("b", "ok"))
    (home / "late").write_text("appeared after approval")
    with pytest.raises(ToolError, match="Moved 1 of 2"):
        plan.run()
    assert (home / "a").read_text() == "a" and (home / "ok").read_text() == "b"


def test_write_backs_up_the_old_version(toolbox, home):
    file = home / "x.txt"
    toolbox.plan("write_text_file", {"path": str(file), "content": "one"}).run()
    plan = toolbox.plan("write_text_file", {"path": str(file), "content": "two"})
    assert "Replace" in plan.approval.title and "two" in plan.approval.detail
    plan.run()
    assert file.read_text() == "two"
    assert [b.read_text() for b in toolbox.backups.iterdir()] == ["one"]


def test_read_in_parts(toolbox, home):
    file = home / "long.log"
    file.write_text("".join(f"line {i:04}\n" for i in range(1, 1001)))  # 5000 of 10000 characters
    first = toolbox.plan("read_file", {"path": str(file)}).run()
    assert "line 0500\n" in first and "line 0501\n" not in first and "start=501" in first
    last = toolbox.plan("read_file", {"path": str(file), "start": 801}).run()
    assert last.startswith("line 0801\n") and last.endswith("line 1000\n")
    (home / "b.bin").write_bytes(b"\0\1")
    with pytest.raises(ToolError):
        toolbox.plan("read_file", {"path": str(home / "b.bin")}).run()


def test_opening_asks_only_when_it_can_run_code(toolbox, home):
    for name in ("a.pdf", "b.exe", "c.bat", "d.lnk", "e.docm", "f.html"):
        (home / name).write_text("")
    asks = {
        p.name: toolbox.plan("open_path", {"path": str(p)}).approval is not None
        for p in home.iterdir()
    }
    assert asks.pop("a.pdf") is False and all(asks.values())
    assert toolbox.plan("open_path", {"path": str(home)}).approval is None


@pytest.mark.parametrize("url", ["file:///C:/x", "javascript:x", "--flag", "http://", "http://[x"])
def test_only_web_addresses_open(toolbox, url):
    with pytest.raises(ToolError):
        toolbox.plan("open_url", {"url": url})
    assert toolbox.plan("open_url", {"url": "https://a.com/x"}).approval


def test_start_app_matching(toolbox, monkeypatch):
    names = ("Arduino IDE", "Word", "WordPad", "Bambu Studio", "Uninstall Bambu Studio",
             "MATLAB R2025a", "MATLAB R2025b")
    apps = [{"Name": n, "AppID": n} for n in names]
    monkeypatch.setattr(windows, "list_apps", lambda: apps)
    assert "Arduino IDE" in toolbox.plan("start_app", {"name": "arduino"}).approval.detail
    assert toolbox.plan("start_app", {"name": "word"}).approval.detail == "Word\nWord"
    for heard in ("bamboo studio", "Bambu studio", "bamboostudio"):  # as speech comes back
        assert toolbox.plan("start_app", {"name": heard}).approval.named == "Bambu Studio"
    with pytest.raises(ToolError, match="Several"):
        toolbox.plan("start_app", {"name": "matlab"})
    with pytest.raises(ToolError, match="No Start menu"):
        toolbox.plan("start_app", {"name": "photoshop"})


def test_bad_model_input_is_rejected(toolbox):
    for name, arguments in [
        ("nope", {}), ("list_folder", {}), ("list_folder", {"path": 3}), ("list_folder", "x"),
        ("list_folder", {"path": "x", "extra": "y"}), ("move_files", {"moves": [{"source": "x"}]}),
        ("open_url", {"url": "https://a.com", "browser": "netscape"}),
    ]:
        with pytest.raises(ToolError):
            toolbox.plan(name, arguments)


def test_disguised_names_are_shown():
    assert printable("photo\u202egpj.exe") == "photo\\u202egpj.exe"


def test_recycle_reports_each_failure(toolbox, home, monkeypatch):
    (home / "a").write_text("")
    (home / "b").write_text("")

    def fake(path):
        if path.endswith("a"):
            raise OSError("locked")
    monkeypatch.setattr(tools, "send2trash", fake)
    plan = toolbox.plan("recycle_files", {"paths": [str(home / "a"), str(home / "b")]})
    with pytest.raises(ToolError, match="(?s)Recycled 1 of 2.*locked"):
        plan.run()


def test_sort_folder_groups_by_type_and_leaves_the_rest(toolbox, home):
    old = time.time() - 3600
    for name in ("a.pdf", "b.png", "c.ino", "strange.xyz", ".env"):
        (home / name).write_text("")
        os.utime(home / name, (old, old))
    (home / "still-downloading.zip").write_text("")
    (home / "Documents").mkdir()
    (home / "Documents" / "a.pdf").write_text("other")
    (home / "project").mkdir()
    plan = toolbox.plan("sort_folder", {"path": str(home)})
    assert plan.approval
    plan.run()
    assert (home / "Documents" / "a (2).pdf").exists() and (home / "Code" / "c.ino").exists()
    assert (home / "Pictures" / "b.png").exists()
    stays = {p.name for p in home.iterdir() if p.is_file()}
    assert stays == {"strange.xyz", ".env", "still-downloading.zip"}
    assert toolbox.plan("sort_folder", {"path": str(home)}).approval is None


def test_always_allow_covers_only_that_thing(toolbox, monkeypatch):
    opened, asked = [], []
    monkeypatch.setattr(windows, "open_url", lambda url, browser: opened.append(url))

    def approve(request):
        asked.append(request)
        return False
    toolbox.memory.allow("site:good.com")
    assert toolbox.execute("open_url", {"url": "https://good.com/a"}, approve).ok
    assert toolbox.execute("open_url", {"url": "https://bad.com/a"}, approve).outcome == "declined"
    assert opened == ["https://good.com/a"] and len(asked) == 1
