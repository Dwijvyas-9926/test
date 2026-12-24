import pytest

from benchmate import windows


def test_parse_hotkey():
    assert windows.parse_hotkey("Ctrl+Alt+Space") == (3, 0x20)
    assert windows.parse_hotkey("win+j") == (8, ord("J"))
    for bad in ("space", "ctrl+", "ctrl+nope", "foo+a"):
        with pytest.raises(ValueError):
            windows.parse_hotkey(bad)


@pytest.mark.skipif(not windows.IS_WINDOWS, reason="needs Windows")
def test_hotkey_registers_once():
    windows.listen_for_hotkey("ctrl+alt+shift+k", lambda: None)
    with pytest.raises(OSError):
        windows.listen_for_hotkey("ctrl+alt+shift+k", lambda: None)


@pytest.mark.skipif(not windows.IS_WINDOWS, reason="needs Windows")
def test_start_menu_is_readable():
    apps = windows.list_apps()
    assert apps and {"Name", "AppID"} <= apps[0].keys()
