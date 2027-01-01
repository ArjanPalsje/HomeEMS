"""The files of the technical log: one per day, the days before packed, old ones removed. No Home Assistant here.

A line is ``time <tab> kind <tab> device <tab> JSON``: readable as it is, easy to search and to load in a script.
"""

from __future__ import annotations

from collections.abc import Iterable
from datetime import date, datetime, timedelta, tzinfo
import gzip
import json
import os
import re
import shutil
from typing import Any
import zlib

HEAD = """# HomeEMS technical log of {day}
# Each line: time <tab> kind <tab> device <tab> details (JSON)
#   start     HomeEMS (re)started, or a new day: version, settings and which sensors belong to which device
#             (devices: the settings; defaults: what counts for a setting not in them; learned: what it found out itself)
#   entity    how a sensor or setting in use looks: its attributes (of a list the length, first and last), the integration
#             and device it is of; at the start and when that changes. text(12): a text of 12 characters, not shown
#   related   what else the same device shows of its state, and how its integration is doing
#   state     a sensor or setting of a device changed, as Home Assistant has it ("hand": changed by a person,
#             "automation": by an automation or script)
#   step      what HomeEMS works with: power in W (grid + is import, battery + is charging, sp its setpoint), phases in A
#   decide    a decision or a protection changed, with the reason
#   session   what happened at a charger, in order: plugged in, card there, card gone (while plugged in), waits for card,
#             charging, not charging, unplugged, card cleared (after the car left); with the seconds since plugging in, since
#             the card came and since charging began, the last start or pause sent before it and how long ago (sent_now: one
#             sent in that same step), what its switch shows and what the charger itself says. Never which card.
#             A charger that lost its card: look for "card gone", and at what came before it (with "unplugged" within
#             seconds after it, it was the car that left). "now known": the charger did not tell until then
#   sent      a command to a device, how long it took and whether it failed
#   other     an action on a device or on a setting of HomeEMS that was not HomeEMS's: of a person, an automation
#   plan      a new plan, with what it was made from (inputs, sources); per slot: start, minutes, price, export price, use, sun, battery, cars (W)
#   check     a sensor check changed
#   gap       no control step for a while
#   log       a message of HomeEMS, or a warning of an integration in use (times_since: how often it came again meanwhile)
#   stop      HomeEMS stopped
# Names, addresses, calendars, cards and people are left out; the entity ids of the devices are as in Home Assistant.
"""
MEASURES = ("state", "step")  # what a file that gets too large does without
MAX_DAY_BYTES = 40_000_000
MAX_ALL_BYTES = 250_000_000

_FILE = re.compile(r"^homeems-(\d{4}-\d{2}-\d{2})\.log(\.gz)?$")
# no part of the log: a packed file that is being made, and one that could not be read
_ASIDE = re.compile(r"^homeems-(\d{4}-\d{2}-\d{2})\.log\.gz\.(tmp|bad)$")
UNREADABLE = (EOFError, gzip.BadGzipFile, zlib.error)  # a packed file that was cut off


def valid_day(day: str) -> bool:
    try:
        return date.fromisoformat(day).isoformat() == day
    except ValueError:
        return False


def _whole(path: str) -> bool:
    try:
        with gzip.open(path, "rb") as fh:
            while fh.read(1 << 20):
                pass
    except UNREADABLE:
        return False
    return True


def line(t: float, kind: str, dev: str, data: Any, tz: tzinfo) -> str:
    when = datetime.fromtimestamp(t, tz).isoformat(timespec="milliseconds")
    return f"{when}\t{kind}\t{dev}\t{json.dumps(data, ensure_ascii=False, separators=(',', ':'), default=str)}\n"


class LogFolder:
    """Every method reads or writes files: call them outside the event loop, one at a time."""

    def __init__(self, path: str, keep_days: int, max_day: int = MAX_DAY_BYTES, max_all: int = MAX_ALL_BYTES) -> None:
        self.path = path
        self.keep_days = max(1, int(keep_days))
        self.max_day = max_day
        self.max_all = max_all
        self._full: str | None = None  # the day whose file has reached its largest size

    def _files(self) -> dict[str, list[str]]:
        """Day -> its files (the packed one and, while it is being packed, the plain one)."""
        out: dict[str, list[str]] = {}
        try:
            names = sorted(os.listdir(self.path))
        except FileNotFoundError:
            return out
        for name in names:
            m = _FILE.match(name)
            if m is not None and valid_day(m[1]):
                out.setdefault(m[1], []).append(os.path.join(self.path, name))
        return out

    def _aside(self) -> list[tuple[str, str, str]]:
        """(day, tmp or bad, path) of what is left of packing."""
        names = os.listdir(self.path) if os.path.isdir(self.path) else []
        return [(m[1], m[2], os.path.join(self.path, name)) for name in names if (m := _ASIDE.match(name))]

    def write(self, day: str, lines: Iterable[tuple[str, str]]) -> None:
        """Add (kind, line) pairs to the file of ``day``: all of them, or none when it fails (they can be offered again)."""
        os.makedirs(self.path, exist_ok=True)
        path = os.path.join(self.path, f"homeems-{day}.log")
        size = os.path.getsize(path) if os.path.exists(path) else 0
        full = size > self.max_day
        try:
            with open(path, "a", encoding="utf-8", newline="\n") as fh:
                if not size:
                    fh.write(HEAD.format(day=day))
                if full:
                    if self._full != day:
                        fh.write("# This file is very large: no more measurements today, only the rest\n")
                    lines = [x for x in lines if x[0] not in MEASURES]
                fh.writelines(text for _, text in lines)
        except OSError:
            if size:
                os.truncate(path, size)
            elif os.path.exists(path):
                os.remove(path)
            raise
        if full:
            self._full = day

    def _pack(self, path: str) -> None:
        """Pack a plain file, added to what may already be packed of that day (the clock went back). Made beside it and
        put in its place when it is whole: a stop or a full disk halfway leaves everything as it was."""
        packed, tmp = path + ".gz", path + ".gz.tmp"
        if os.path.exists(packed) and not _whole(packed):
            os.replace(packed, packed + ".bad")  # nothing can be added to it
        try:
            with open(tmp, "wb") as raw:
                if os.path.exists(packed):
                    with open(packed, "rb") as old:
                        shutil.copyfileobj(old, raw)
                with open(path, "rb") as src, gzip.GzipFile(filename="", mode="wb", fileobj=raw) as dst:
                    shutil.copyfileobj(src, dst, 1 << 20)
                raw.flush()
                os.fsync(raw.fileno())
            os.replace(tmp, packed)
        except OSError:
            if os.path.exists(tmp):
                os.remove(tmp)
            raise
        os.remove(path)

    def tidy(self, today: str) -> None:
        """Pack the days before today, and remove what is too old or too much."""
        files = self._files()
        oldest = (date.fromisoformat(today) - timedelta(days=self.keep_days - 1)).isoformat()
        for day, kind, p in self._aside():
            if kind == "tmp" or day < oldest:
                os.remove(p)
        for day, paths in files.items():
            if day < oldest:
                for p in paths:
                    os.remove(p)
                continue
            for p in paths:
                if day < today and p.endswith(".log"):
                    self._pack(p)
        rows = [(day, sum(os.path.getsize(p) for p in paths), paths) for day, paths in sorted(self._files().items())]
        total = sum(r[1] for r in rows)
        for day, size, paths in rows:
            if total <= self.max_all or day >= today:
                break
            for p in paths:
                os.remove(p)
            total -= size

    def days(self) -> list[dict]:
        """The days there are, the last one first, with the size on the disk."""
        return [{"day": day, "bytes": sum(os.path.getsize(p) for p in paths)}
                for day, paths in sorted(self._files().items(), reverse=True)]

    def read(self, day: str) -> bytes | None:
        paths = self._files().get(day)
        if not paths:
            return None
        out = b""
        for p in sorted(paths, reverse=True):  # the packed part is the older one
            with (gzip.open(p, "rb") if p.endswith(".gz") else open(p, "rb")) as fh:
                out += fh.read()
        return out

    def remove(self) -> None:
        for p in [*(p for paths in self._files().values() for p in paths), *(p for _, _, p in self._aside())]:
            os.remove(p)
        try:
            os.rmdir(self.path)
        except OSError:
            pass  # something else is in it, or it was never made
