"""The files of the technical log."""

from __future__ import annotations

import errno
import gzip
import json
import os
from datetime import timezone
from unittest.mock import patch

import pytest

from custom_components.homeems.core.logfiles import LogFolder, line, valid_day


def _names(tmp_path) -> list[str]:
    return sorted(p.name for p in tmp_path.iterdir())


def test_a_line_can_be_read_by_people_and_scripts() -> None:
    text = line(1_766_000_000.1234, "sent", "battery", {"value": -500, "é": None}, timezone.utc)
    when, kind, dev, data = text.rstrip("\n").split("\t")
    assert (when, kind, dev) == ("2025-12-17T19:33:20.123+00:00", "sent", "battery")
    assert json.loads(data) == {"value": -500, "é": None}


def test_a_file_per_day_packed_after_the_day_and_removed_in_time(tmp_path) -> None:
    f = LogFolder(str(tmp_path), keep_days=3)
    (tmp_path / "notes.txt").write_text("mine")
    for d in range(1, 6):
        f.write(f"2026-12-0{d}", [("sent", f"line {d}\n")])
        f.tidy(f"2026-12-0{d}")
    assert _names(tmp_path) == ["homeems-2026-12-03.log.gz", "homeems-2026-12-04.log.gz", "homeems-2026-12-05.log", "notes.txt"]
    assert [x["day"] for x in f.days()] == ["2026-12-05", "2026-12-04", "2026-12-03"]
    packed = f.read("2026-12-03").decode()
    assert packed.startswith("# HomeEMS technical log of 2026-12-03\n") and packed.endswith("line 3\n")
    assert f.read("2026-12-01") is None
    f.remove()
    assert _names(tmp_path) == ["notes.txt"]


def test_lines_for_a_day_already_packed_are_added(tmp_path) -> None:
    f = LogFolder(str(tmp_path), keep_days=5)
    f.write("2026-12-01", [("sent", "one\n")])
    f.tidy("2026-12-02")
    f.write("2026-12-01", [("sent", "two\n")])
    text = f.read("2026-12-01").decode()
    assert text.index("one\n") < text.index("two\n")
    f.tidy("2026-12-02")
    assert f.read("2026-12-01").decode() == text and _names(tmp_path) == ["homeems-2026-12-01.log.gz"]


def test_the_size_has_a_limit(tmp_path) -> None:
    f = LogFolder(str(tmp_path), keep_days=30, max_day=2000, max_all=600)
    f.write("2026-12-01", [("step", "x" * 3000 + "\n")])
    for _ in range(3):
        f.write("2026-12-01", [("step", "a step\n"), ("sent", "command\n")])
    text = f.read("2026-12-01").decode()
    assert "a step" not in text and text.count("command\n") == 3 and text.count("very large") == 1
    # more in all than allowed: the oldest go, today's never
    for d in (2, 3):
        with gzip.open(tmp_path / f"homeems-2026-12-0{d}.log.gz", "wb") as fh:
            fh.write(bytes((i * i * d) % 251 for i in range(4000)))
    f.tidy("2026-12-04")
    assert sum(x["bytes"] for x in f.days()) <= 600
    f.write("2026-12-04", [("sent", "y" * 5000)])
    f.tidy("2026-12-04")
    assert [x["day"] for x in f.days()] == ["2026-12-04"]


def test_only_a_day_is_a_day() -> None:
    assert valid_day("2026-12-01")
    assert not any(valid_day(x) for x in ("2026-13-01", "../secrets", "20261201", "", "2026-12-01/.."))


def _day_of(f: LogFolder, day: str) -> str:
    f.write(day, [("log", f"line {i} {os.urandom(8).hex()}\n") for i in range(60_000)])  # more than is packed in one go
    return f.read(day).decode()


def test_a_stop_halfway_the_packing_loses_nothing(tmp_path) -> None:
    f = LogFolder(str(tmp_path), keep_days=5)
    text = _day_of(f, "2026-12-01")
    whole = gzip.compress(text.encode())
    (tmp_path / "homeems-2026-12-01.log.gz").write_bytes(whole[:len(whole) // 3])  # as an earlier version left it
    (tmp_path / "homeems-2026-12-01.log.gz.tmp").write_bytes(whole[:100])
    f.tidy("2026-12-02")
    assert f.read("2026-12-01").decode() == text
    assert _names(tmp_path) == ["homeems-2026-12-01.log.gz", "homeems-2026-12-01.log.gz.bad"]  # what cannot be read is put aside
    f.tidy("2026-12-09")
    assert _names(tmp_path) == []  # and goes with its day


def test_a_disk_that_is_full_while_packing(tmp_path) -> None:
    f = LogFolder(str(tmp_path), keep_days=5)
    text = _day_of(f, "2026-12-01")
    write, n = gzip.GzipFile.write, 0

    def full(self, data):
        nonlocal n
        n += 1
        if n == 2:
            raise OSError(errno.ENOSPC, "No space left")
        return write(self, data)

    with patch.object(gzip.GzipFile, "write", full), pytest.raises(OSError):
        f.tidy("2026-12-02")
    assert _names(tmp_path) == ["homeems-2026-12-01.log"]
    f.tidy("2026-12-02")
    assert f.read("2026-12-01").decode() == text  # nothing twice


def test_all_is_removed_also_what_was_put_aside(tmp_path) -> None:
    f = LogFolder(str(tmp_path / "logs"), keep_days=5)
    f.write("2026-12-01", [("sent", "one\n")])
    for name in ("homeems-2026-12-01.log.gz.tmp", "homeems-2026-11-30.log.gz.bad"):
        (tmp_path / "logs" / name).write_bytes(b"x")
    f.remove()
    assert _names(tmp_path) == []


def test_lines_that_could_not_be_written_can_be_offered_again(tmp_path) -> None:
    f = LogFolder(str(tmp_path), keep_days=5)

    def cut():
        yield "sent", "one\n"
        raise OSError(errno.ENOSPC, "No space left")

    with pytest.raises(OSError):
        f.write("2026-12-01", cut())
    assert _names(tmp_path) == []
    f.write("2026-12-01", [("sent", "zero\n")])
    before = f.read("2026-12-01")
    with pytest.raises(OSError):
        f.write("2026-12-01", cut())
    assert f.read("2026-12-01") == before
    f.write("2026-12-01", [("sent", "one\n")])
    text = f.read("2026-12-01").decode()
    assert text.count("# HomeEMS technical log") == 1 and text.endswith("\nzero\none\n")
