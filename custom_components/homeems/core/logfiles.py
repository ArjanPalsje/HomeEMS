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
from typing import Any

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


def valid_day(day: str) -> bool:
    try:
        return date.fromisoformat(day).isoformat() == day
    except ValueError:
        return False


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

    def write(self, day: str, lines: Iterable[tuple[str, str]]) -> None:
        """Add (kind, line) pairs to the file of ``day``."""
        os.makedirs(self.path, exist_ok=True)
        path = os.path.join(self.path, f"homeems-{day}.log")
        size = os.path.getsize(path) if os.path.exists(path) else 0
        with open(path, "a", encoding="utf-8", newline="\n") as fh:
            if not size:
                fh.write(HEAD.format(day=day))
            if size > self.max_day:
                if self._full != day:
                    self._full = day
                    fh.write("# This file is very large: no more measurements today, only the rest\n")
                lines = [x for x in lines if x[0] not in MEASURES]
            fh.writelines(text for _, text in lines)

    def tidy(self, today: str) -> None:
        """Pack the days before today, and remove what is too old or too much."""
        files = self._files()
        oldest = (date.fromisoformat(today) - timedelta(days=self.keep_days - 1)).isoformat()
        for day, paths in files.items():
            if day < oldest:
                for p in paths:
                    os.remove(p)
                continue
            for p in paths:
                if day < today and p.endswith(".log"):
                    # in pieces, and added to what may already be packed (the clock went back, a stop halfway)
                    with open(p, "rb") as src, gzip.open(p + ".gz", "ab") as dst:
                        while piece := src.read(1 << 20):
                            dst.write(piece)
                    os.remove(p)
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
        for paths in self._files().values():
            for p in paths:
                os.remove(p)
        try:
            os.rmdir(self.path)
        except OSError:
            pass  # something else is in it, or it was never made
