import os

import pytest

from benchmate.config import Config
from benchmate.policy import Denied, Policy


def test_allows_files_inside(policy, home):
    assert policy.check(home / "notes.txt") == home / "notes.txt"


@pytest.mark.parametrize("name", [
    ".env", ".env.local", "server.PEM", "id_rsa", "credentials.json", ".ssh/config",
    "AppData/x.txt",
])
def test_refuses_secrets(policy, home, name):
    with pytest.raises(Denied):
        policy.check(home / name)


def test_folder_inside_appdata_can_be_approved_directly(home):
    boards = home / "AppData" / "Local" / "Arduino15"
    boards.mkdir(parents=True)
    with pytest.raises(Denied):
        Policy(Config(folders=[str(home)])).check(boards / "boards.txt")
    policy = Policy(Config(folders=[str(home), str(boards)]))
    assert policy.check(boards / "boards.txt") == boards / "boards.txt"
    with pytest.raises(Denied):
        policy.check(boards.parent / "other.txt")


def test_refuses_outside_and_tricks(policy, home, tmp_path):
    outside = [tmp_path / "x.txt", home / ".." / "x.txt", tmp_path / "Documents-2" / "x"]
    odd = ["notes.txt", r"\\server\share\x", "//server/share/x", r"\\?\C:\x", f"{home}/a.txt:s"]
    for path in [*outside, *odd]:
        with pytest.raises(Denied):
            policy.check(path)


def test_follows_links_before_deciding(policy, home, tmp_path):
    (tmp_path / "private").mkdir()
    try:
        os.symlink(tmp_path / "private", home / "link", target_is_directory=True)
    except OSError:
        pytest.skip("this Windows account cannot create links")
    with pytest.raises(Denied):
        policy.check(home / "link" / "x.txt")


def test_approved_folder_itself_cannot_be_changed(policy, home):
    with pytest.raises(Denied):
        policy.check_change(home)


def test_short_paths_mean_the_approved_folder(policy, home):
    (home / "notes.txt").write_text("x")
    assert policy.check("Documents/new.txt") == home / "new.txt"
    assert policy.check("notes.txt") == home / "notes.txt"
    for raw in ("missing.txt", "Documents/../../x.txt", "../x.txt"):
        with pytest.raises(Denied):
            policy.check(raw)
