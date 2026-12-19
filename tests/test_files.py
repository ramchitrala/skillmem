import os

import pytest

from skillmem import files


def test_atomic_write_creates_folder_and_writes(tmp_path):
    path = tmp_path / "a" / "b" / "note.md"
    files.atomic_write_text(path, "hello\n")
    assert path.read_text(encoding="utf-8") == "hello\n"
    assert [p.name for p in path.parent.iterdir()] == ["note.md"]   # no temp file left behind


def test_atomic_write_retries_when_file_is_busy(tmp_path, monkeypatch):
    real_replace, calls = os.replace, []

    def busy_twice(src, dst):
        calls.append(dst)
        if len(calls) <= 2:
            raise PermissionError("file is in use")
        real_replace(src, dst)

    monkeypatch.setattr(files.os, "replace", busy_twice)
    monkeypatch.setattr(files.time, "sleep", lambda s: None)
    path = tmp_path / "note.md"
    files.atomic_write_text(path, "x")
    assert path.read_text(encoding="utf-8") == "x" and len(calls) == 3


def test_atomic_write_gives_up_after_five_tries(tmp_path, monkeypatch):
    def always_busy(src, dst):
        raise PermissionError("file is in use")

    monkeypatch.setattr(files.os, "replace", always_busy)
    monkeypatch.setattr(files.time, "sleep", lambda s: None)
    with pytest.raises(PermissionError):
        files.atomic_write_text(tmp_path / "note.md", "x")
    assert list(tmp_path.iterdir()) == []   # the temp file is cleaned up
