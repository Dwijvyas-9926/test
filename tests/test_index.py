def paths(index, query):
    return [h["path"] for h in index.search(query)]


def test_finds_by_name_and_content_and_tracks_changes(toolbox, home):
    code = home / "AVION" / "drop_zone.py"
    code.parent.mkdir()
    code.write_text("def detect_marker(): ...")
    (home / "BME280 datasheet.pdf").write_bytes(b"%PDF")
    (home / ".env").write_text("TOKEN=detect_marker")
    index = toolbox.index
    assert index.refresh() == 2  # the secret file is never indexed

    assert paths(index, "drop zone") == [str(code)]
    assert paths(index, "detect_marker") == [str(code)]
    assert paths(index, "avion") == [str(code)]
    assert paths(index, "bme280") == [str(home / "BME280 datasheet.pdf")]
    assert paths(index, '" OR *') == []

    code.write_text("def renamed_function(): return 1")
    index.refresh()
    assert paths(index, "detect_marker") == []
    assert paths(index, "renamed_function") == [str(code)]
    code.unlink()
    assert index.refresh() == 1
    assert paths(index, "renamed_function") == []


def test_newly_blocked_folder_disappears_at_once(toolbox, home):
    (home / "taxes").mkdir()
    (home / "taxes" / "salary.txt").write_text("x")
    toolbox.index.refresh()
    assert paths(toolbox.index, "salary")
    toolbox.policy.blocked.append(home / "taxes")
    assert paths(toolbox.index, "salary") == []
