"""What HomeEMS decided, when and why: one line per change, for the timeline "why does it do this?".

A decision is what a device does (``act``) with the reason for it, as codes; the dashboard makes sentences of them. A
state that lasts shorter than ``MIN_S`` (a cloud, a setpoint on its way) is not a decision and leaves no line.
"""

from __future__ import annotations

from typing import Any

MIN_S = 60.0
KEEP_S = 7 * 86400.0
MAX_ITEMS = 1500


class DecisionLog:
    def __init__(self) -> None:
        self.items: list[dict[str, Any]] = []
        self._now: dict[str, dict[str, Any]] = {}  # per device the line that runs
        self._new: dict[str, dict[str, Any]] = {}  # and a change that has not lasted yet
        self.changed = False

    def note(self, now: float, dev: str, kind: str, act: str, reason: str | None, values: dict | None = None) -> None:
        cur = self._now.get(dev)
        # with or without control is another line: only worked out, or carried out
        key = (act, reason, (values or {}).get("shadow"))
        if cur is not None and (cur["act"], cur["reason"], cur["v"].get("shadow")) == key:
            self._new.pop(dev, None)
            cur["end"] = now
            return
        new = self._new.get(dev)
        if new is None or (new["act"], new["reason"], new["v"].get("shadow")) != key:
            self._new[dev] = new = {"t": now, "end": now, "dev": dev, "kind": kind, "act": act, "reason": reason,
                                    "v": dict(values or {})}
        new["end"] = now
        if cur is not None and now - new["t"] < MIN_S:
            return
        del self._new[dev]
        if cur is not None:
            cur["end"] = new["t"]
        self._now[dev] = new
        self.items.append(new)
        self.changed = True
        cut = now - KEEP_S
        if len(self.items) > MAX_ITEMS or self.items[0]["end"] < cut:
            running = {id(x) for x in self._now.values()}
            self.items = [x for x in self.items[-MAX_ITEMS:] if x["end"] >= cut or id(x) in running]

    def between(self, start: float, end: float) -> list[dict[str, Any]]:
        """The lines that ran in [start, end), newest first."""
        out = [x for x in self.items if x["t"] < end and x["end"] >= start]
        return sorted(out, key=lambda x: (-x["t"], x["dev"]))

    def to_dict(self) -> dict:
        return {"items": [{**x, "t": round(x["t"]), "end": round(x["end"])} for x in self.items]}

    def restore(self, data: dict | None) -> None:
        self.items = [dict(x) for x in (data or {}).get("items") or []
                      if isinstance(x, dict) and x.get("dev") and isinstance(x.get("t"), (int, float))
                      and isinstance(x.get("end"), (int, float))]
        self._now, self._new = {}, {}  # after a restart every device starts a new line
