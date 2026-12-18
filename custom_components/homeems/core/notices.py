"""Short notices for the dashboard: what HomeEMS wants the user to know now.

A notice has an id (one per subject: posting it again updates it), a kind (its text in the dashboard), a level
(info, warning, error), the moment it appeared, its values for the text and, when it has one, the moment it ends by
itself. A notice whose cause is gone is cleared by whoever posted it; the user can dismiss one (it stays away until
it is cleared and posted anew, or its values change in what matters: ``key``).
"""

from __future__ import annotations

from typing import Any

LEVELS = ("error", "warning", "info")
MAX_NOTICES = 50


class NoticeBoard:
    def __init__(self) -> None:
        self.items: dict[str, dict[str, Any]] = {}

    def post(self, nid: str, kind: str, now: float, level: str = "info", params: dict | None = None,
             until: float | None = None, key: Any = None) -> bool:
        """Show notice ``nid`` (or update it). ``key``: what makes it a new notice when it changes (a dismissed one
        comes back then); by default its kind. True: it is new."""
        level = level if level in LEVELS else "info"
        old = self.items.get(nid)
        sig = repr(key if key is not None else kind)
        if old is not None and old["sig"] == sig:
            old.update(level=level, params=dict(params or {}), until=until)
            return False
        self.items[nid] = {"id": nid, "kind": kind, "level": level, "since": now, "params": dict(params or {}),
                           "until": until, "sig": sig, "dismissed": False}
        if len(self.items) > MAX_NOTICES:
            for k in sorted(self.items, key=lambda k: self.items[k]["since"])[:len(self.items) - MAX_NOTICES]:
                del self.items[k]
        return True

    def clear(self, nid: str) -> bool:
        return self.items.pop(nid, None) is not None

    def clear_prefix(self, prefix: str, keep: set[str] | None = None) -> None:
        for nid in [k for k in self.items if k.startswith(prefix) and k not in (keep or set())]:
            del self.items[nid]

    def dismiss(self, nid: str) -> bool:
        item = self.items.get(nid)
        if item is None:
            return False
        item["dismissed"] = True
        return True

    def active(self, now: float) -> list[dict[str, Any]]:
        """The notices to show: not dismissed, not ended; errors first, then the newest."""
        for nid in [k for k, v in self.items.items() if v["until"] is not None and v["until"] <= now]:
            del self.items[nid]
        out = [{k: v for k, v in n.items() if k not in ("sig", "dismissed")}
               for n in self.items.values() if not n["dismissed"]]
        out.sort(key=lambda n: (LEVELS.index(n["level"]), -n["since"]))
        return out

    def to_dict(self) -> dict:
        return {"items": list(self.items.values())}

    def restore(self, data: dict | None) -> None:
        self.items = {}
        for n in (data or {}).get("items") or []:
            if isinstance(n, dict) and n.get("id") and n.get("kind"):
                self.items[str(n["id"])] = {
                    "id": str(n["id"]), "kind": str(n["kind"]),
                    "level": n.get("level") if n.get("level") in LEVELS else "info",
                    "since": float(n.get("since") or 0.0), "params": dict(n.get("params") or {}),
                    "until": float(n["until"]) if n.get("until") is not None else None,
                    "sig": str(n.get("sig") or repr(n["kind"])), "dismissed": bool(n.get("dismissed"))}
