"""Projects, serial, web, email, schedule phrases and the Claude connection."""

import json
import os
import sys
import time

import pytest

from benchmate import mail, research, schedule, serialport, sites, web
from benchmate.project import Project
from benchmate.web import Web, WebError


@pytest.fixture
def board(home, store, tmp_path):
    folder = home / "drone"
    folder.mkdir()
    (folder / "main.ino").write_text("int speed = 10;\nvoid loop() {}\n")
    library = tmp_path / "Arduino" / "libraries" / "MPU6050"
    library.mkdir(parents=True)
    (library / "library.properties").write_text("name=MPU6050\nversion=1.0.0\n")
    serial = ["temp: 20", "ready"]
    project = Project(
        folder, store, tmp_path / "blobs", lambda: serial, [tmp_path / "Arduino"]
    )
    project.serial_lines, project.library = serial, library / "library.properties"
    return project


def test_what_changed_finds_code_library_and_serial(board):
    assert "don't know yet" in board.what_changed()
    board.mark_working("motors spin")
    (board.folder / "main.ino").write_text("int speed = 99;\nvoid loop() {}\n")
    (board.folder / "new.h").write_text("x")
    board.library.write_text("name=MPU6050\nversion=2.0.0\n")
    board.serial_lines[:] = ["temp: 25", "I2C error 263"]
    report = board.what_changed()
    assert "motors spin" in report
    assert "-int speed = 10;" in report and "+int speed = 99;" in report
    assert "added    new.h" in report
    assert "Library MPU6050: 1.0.0 -> 2.0.0" in report
    assert "I2C error 263" in report and "ready" in report
    assert "temp: 25" not in report  # only the number differs


def test_unchanged_project_points_at_the_hardware(board):
    board.mark_working()
    assert "Suspect the hardware" in board.what_changed()


def test_restore_gives_a_copy_and_leaves_the_project(board):
    board.mark_working()
    (board.folder / "main.ino").write_text("broken")
    board.restore_copy()
    copy = next(p for p in board.folder.parent.iterdir() if "worked" in p.name)
    assert "speed = 10" in (copy / "main.ino").read_text()
    assert (board.folder / "main.ino").read_text() == "broken"
    assert "already" in board.restore_copy()


def test_automatic_snapshots_only_when_changed_and_cleaned_up(board, monkeypatch):
    monkeypatch.setattr("benchmate.project.KEEP_AUTO", 3)
    board.mark_working()
    assert not board.snapshot()
    for i in range(8):
        (board.folder / "main.ino").write_text(f"version {i} {'x' * i}")
        assert board.snapshot()
    rows = board.store.rows("SELECT kind FROM snapshots")
    assert len(rows) == 4
    assert len(list(board.blobs.glob("*/*"))) == 4  # the good version and the last three
    assert "speed = 10" in board.what_changed()


@pytest.mark.skipif(sys.platform == "win32", reason="needs a Unix pseudo-terminal")
def test_serial_is_recorded_with_a_table_and_crash_alert(tmp_path):
    import pty

    board_end, laptop_end = pty.openpty()
    crashes = []
    logger = serialport.SerialLogger(tmp_path, crashes.append)
    assert "Recording" in logger.start(os.ttyname(laptop_end))
    os.write(board_end, b"temp: 23.5 hum=40\r\nhello\r\n")
    os.write(board_end, b"Guru Meditation Error: Core 1 panic'ed\r\nBacktrace: 0x1\r\n")
    for _ in range(100):
        if len(logger.recent) == 4:
            break
        time.sleep(0.05)
    message = logger.stop()
    assert list(logger.recent)[1] == "hello" and len(crashes) == 1
    table = next(tmp_path.glob("*.csv")).read_text(encoding="utf-8-sig").splitlines()
    assert table[0] == "time,temp,hum" and table[1].endswith("23.5,40") and "csv" in message


def test_readings():
    assert serialport.readings("1.5, 2,-3") == {"value 1": "1.5", "value 2": "2", "value 3": "-3"}
    assert serialport.readings("connecting to wifi") == {}
    assert serialport.readings("Roll: -1.20 Pitch: 3") == {"Roll": "-1.20", "Pitch": "3"}


def test_schedule_phrases():
    parse = schedule.parse
    assert parse("every day at 8:30 briefing")[0] == "08:30"
    assert parse("every weekday at 7pm, check email") == (
        "19:00", "mon,tue,wed,thu,fri", "check email")
    assert parse("every morning tidy downloads") == (
        "08:00", ",".join(schedule.DAYS), "tidy downloads")
    assert parse("every friday at 12am x")[:2] == ("00:00", "fri")
    assert parse("every file in downloads") is None


@pytest.fixture
def open_network(monkeypatch):
    """Let the tests' own local server through the check that blocks local addresses."""
    monkeypatch.setattr(web, "clean", lambda url: url)


@pytest.mark.parametrize("url", [
    "http://127.0.0.1/", "http://localhost/", "http://192.168.1.1/", "http://[::1]/",
    "file:///etc/passwd", "ftp://example.com", "http://169.254.169.254/latest",
])
def test_local_addresses_are_refused(url):
    with pytest.raises(WebError):
        web.clean(url)


def test_only_known_addresses_are_read(server, open_network):
    server.html("/a", f"<title>A</title><p>{'Useful text. ' * 30}</p><a href='/b'>next</a>")
    reader = Web()
    with pytest.raises(WebError, match="did not come from"):
        reader.read(f"{server.url}/a")
    reader.learn(f"read {server.url}/a.")
    page = reader.read(f"{server.url}/a")
    assert page.title == "A" and "Useful text" in page.text
    assert f"{server.url}/b" in reader.known


def test_tables_are_safe_in_excel(server, open_network, tmp_path):
    server.html("/t", "<table><tr><th>Part<th>Price<tr><td>=HYPERLINK(1)<td>-5.2</table>")
    reader = Web()
    reader.learn(f"{server.url}/t")
    web.save_table(reader.tables(f"{server.url}/t")[0], tmp_path / "t.csv")
    text = (tmp_path / "t.csv").read_text(encoding="utf-8-sig")
    assert text.splitlines() == ["Part,Price", "'=HYPERLINK(1),-5.2"]


PAGE = """Frames for drones come in several shapes, and each one flies differently.

X frames have a motor at each corner. They weigh 90 to 120 grams at 5 inches and turn fast.

This site uses cookies. Subscribe to our newsletter for more offers and news every week.

H frames have more room for the battery. They weigh 150 grams and are slower to turn.
"""


@pytest.fixture
def found_online(monkeypatch):
    """A search with nine results on eight sites. Some are slow, broken or empty."""
    reader = Web()
    names = ["fast.com", "broken.com", "fast.com", "never.com", "b.com", "empty.com", "c.com",
             "d.com", "e.com"]
    monkeypatch.setattr(reader, "search", lambda query, limit: [
        {"title": n, "url": f"https://{n}/{i}", "text": f"What the search showed of {n}, " * 4}
        for i, n in enumerate(names)])

    def read(url):
        if "never" in url:
            time.sleep(20)
        if "broken" in url:
            raise WebError("down")
        time.sleep(0.2)
        return web.Page(url, f"Page {url}", "" if "empty" in url else PAGE)
    monkeypatch.setattr(reader, "read", read)
    return reader


def test_research_reads_pages_together_and_asks_the_ai_once(found_online, monkeypatch):
    prompts = []

    def ask(prompt):
        prompts.append(prompt)
        return "# Shapes of drone frames\n\nX frames are lighter [1]."
    monkeypatch.setattr(research, "ENOUGH", 0.8)
    began = time.monotonic()
    title, report = research.research("diffrent shapes of drone frames", found_online, ask)
    assert time.monotonic() - began < 2 and len(prompts) == 1
    assert title == "Shapes of drone frames" and report.startswith("X frames are lighter [1].")
    assert "[1] Page https://fast.com/0: https://fast.com/0" in report
    assert report.count("fast.com/") == 2 and "never" not in report  # one page of each site
    assert "90 to 120 grams" in prompts[0] and len(prompts[0]) < 10_000


def test_passages_that_say_nothing_are_left_out():
    page = web.Page("u", "t", PAGE + "\n" + "Nothing to do with it at all. " * 200)
    picked = research.pick("drone frame weight", [page], 600)[0]
    assert "90 to 120 grams" in picked and len(picked) <= 600


def test_research_goes_on_with_what_the_search_showed(found_online, monkeypatch):
    monkeypatch.setattr(found_online, "read", lambda url: web.Page(url, url, ""))
    title, report = research.research("drone frames", found_online, lambda prompt: "Text [1].")
    assert title == "Drone frames" and "https://fast.com/0" in report


def test_a_report_with_links_for_word(tmp_path):
    path = research.save("Drone frames: X/H", "Text [1].\n\n## Sources\n[1] T: https://a.com/b",
                         tmp_path / "Research")
    assert path.name == "Drone frames XH.docx"
    from docx import Document

    from benchmate import wordfile
    links = [link.address for p in Document(str(path)).paragraphs for link in p.hyperlinks]
    assert links == ["https://a.com/b"] and "https://a.com/b" in wordfile.as_page(path)


def test_website_check(server, open_network, monkeypatch):
    monkeypatch.setattr(sites, "fetch", web.fetch)
    server.html("/", "<a href='/ok'>x</a><a href='/gone'>y</a>")
    server.html("/ok", "fine")
    healthy, text = sites.check(f"{server.url}/")
    assert not healthy and "/gone" in text and "/ok" not in text
    assert not sites.check("http://127.0.0.1:9/")[0]


class FakeMailbox:
    commands: list = []

    def __init__(self, server, timeout):
        pass

    def login(self, user, password):
        pass

    def select(self, folder, readonly):
        assert readonly

    def uid(self, command, *rest):
        self.commands.append((command, rest))
        if command == "SEARCH":
            return "OK", [b"7 9"]
        raw = b"From: Ravi <r@x.com>\r\nSubject: =?utf-8?b?SMOp?=\r\n\r\nSee you  Monday"
        return "OK", [(b"x", raw), b")"]

    def list(self):
        return "OK", [b'(\\HasNoChildren \\Drafts) "/" "[Gmail]/Drafts"']

    def append(self, folder, flags, when, message):
        self.commands.append((folder, message))
        return "OK", []

    def logout(self):
        pass


def test_email_reads_quietly_and_only_drafts(monkeypatch):
    monkeypatch.setattr(mail.imaplib, "IMAP4_SSL", FakeMailbox)
    FakeMailbox.commands = []
    box = mail.Mail("x", "me@x.com", "p")
    messages = box.unread()
    assert [m.number for m in messages] == ["9", "7"]
    assert (messages[0].subject, messages[0].text) == ("Hé", "See you Monday")
    assert all("PEEK" in str(c) for c in FakeMailbox.commands if c[0] == "FETCH")
    box.save_draft("r@x.com", "Re: Hé", "Yes")
    assert FakeMailbox.commands[-1][0] == '"[Gmail]/Drafts"'
    with pytest.raises(mail.MailError):
        box.save_draft("r@x.com\nBcc: other@x.com", "s", "b")
    with pytest.raises(mail.MailError):
        box.read("1) (DELETED")
    with pytest.raises(mail.MailError, match="not set up"):
        mail.Mail("x", "", "").unread()


def test_claude_app_connection(make_brain, home, monkeypatch, tmp_path):
    import anyio
    from mcp.client import Client

    from benchmate import mcp_server

    brain = make_brain()
    (home / "a.txt").write_text("hello")

    async def talk():
        async with Client(mcp_server.make_server(brain)) as client:
            names = {t.name for t in (await client.list_tools()).tools}
            good = await client.call_tool("read_file", {"path": str(home / "a.txt")})
            bad = await client.call_tool("read_file", {"path": str(tmp_path / "b.txt")})
            return names, good, bad
    names, good, bad = anyio.run(talk)
    assert "sort_folder" in names and "web_search" not in names
    assert good.content[0].text == "hello" and not good.is_error and bad.is_error

    settings = tmp_path / "claude.json"
    settings.write_text('{"mcpServers": {"other": {"command": "x"}}, "theme": "dark"}')
    mcp_server.install(settings)
    saved = json.loads(settings.read_text())
    assert set(saved["mcpServers"]) == {"other", "benchmate"} and saved["theme"] == "dark"


def test_model_fits_the_laptop():
    from benchmate.local_ai import pick_model

    assert pick_model(7.8)[0].endswith("2b") and pick_model(15.7)[0].endswith("4b")


def test_search_falls_back_when_engines_refuse(monkeypatch):
    tried = []

    class Refusing:
        def __init__(self, timeout):
            pass

        def text(self, query, max_results, backend):
            tried.append(backend)
            raise RuntimeError("No results found.")
    monkeypatch.setattr(web, "DDGS", Refusing)
    feed = (
        b"<?xml version='1.0'?><rss><channel><item><title>T</title><link>https://a.com/1</link>"
        b"<description>D</description></item></channel></rss>"
    )
    monkeypatch.setattr(web, "fetch", lambda url, **options: (feed, "text/xml", url))
    reader = Web()
    assert reader.search("a b") == [{"title": "T", "url": "https://a.com/1", "text": "D"}]
    assert reader.allow("https://a.com/1") and "brave" in tried
    monkeypatch.setattr(
        web, "fetch", lambda url, **options: (b"<html>blocked", "text/html", url))
    with pytest.raises(WebError, match="no results"):
        reader.search("a b")


def test_search_does_not_wait_for_silent_engines(monkeypatch):
    """One engine after the other, a search took four minutes on a slow connection."""
    def engine(name, query, limit):
        time.sleep(0.05 if name == "brave" else 5)
        return [{"title": name, "url": "https://a.com", "text": "All about drone frames"}]
    monkeypatch.setattr(web, "_engine", engine)
    began = time.monotonic()
    assert Web().search("drone frames")[0]["title"] == "brave"
    assert time.monotonic() - began < 1
    monkeypatch.setattr(web, "_engine", lambda *given: time.sleep(5) or [])
    monkeypatch.setattr(web, "LONGEST", 0.5)
    with pytest.raises(WebError, match="no results"):
        Web().search("drone frames")
    assert time.monotonic() - began < 2


def test_a_page_that_comes_drop_by_drop_is_given_up(monkeypatch):
    monkeypatch.setattr(web, "_fetch", lambda *given: time.sleep(5))
    began = time.monotonic()
    with pytest.raises(WebError, match="too slow"):
        web.fetch("https://slow.example.com", most=0.3)
    assert time.monotonic() - began < 1
