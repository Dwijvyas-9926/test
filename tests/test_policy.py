import os

import pytest

from benchmate.policy import Denied


def test_allows_files_inside(policy, home):
    assert policy.check(home / "notes.txt") == home / "notes.txt"


@pytest.mark.parametrize("name", [
    ".env", ".env.local", "server.PEM", "id_rsa", "credentials.json", ".ssh/config",
    "AppData/x.txt",
])
def test_refuses_secrets(policy, home, name):
    with pytest.raises(Denied):
        policy.check(home / name)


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
