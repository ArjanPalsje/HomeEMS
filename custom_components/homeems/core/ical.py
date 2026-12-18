"""Events of an iCalendar (.ics) feed, without Home Assistant.

``events_between`` gives the events of a feed in a window as Home Assistant's calendar does
(``{"start", "end", "summary", "description", "location"}``, the times ISO with their offset; a whole day as a date),
so a feed and a calendar entity are read the same way. Recurring events (RRULE: daily, weekly, monthly and yearly,
with INTERVAL, COUNT, UNTIL, BYDAY, BYMONTHDAY and BYMONTH), dates left out (EXDATE), single occurrences moved or
changed (RECURRENCE-ID) and cancelled events are taken into account. Times keep the clock of their time zone, also
across a change to or from summer time.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone, tzinfo
import re
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

MAX_STEPS = 20000  # occurrences looked at per recurring event, at most
_DAYS = {"MO": 0, "TU": 1, "WE": 2, "TH": 3, "FR": 4, "SA": 5, "SU": 6}
# time zone names of Outlook/Exchange feeds
_WINDOWS_TZ = {
    "w. europe standard time": "Europe/Berlin", "romance standard time": "Europe/Paris",
    "central europe standard time": "Europe/Budapest", "central european standard time": "Europe/Warsaw",
    "gmt standard time": "Europe/London", "greenwich standard time": "Atlantic/Reykjavik",
    "e. europe standard time": "Europe/Chisinau", "fle standard time": "Europe/Kiev", "gtb standard time": "Europe/Bucharest",
    "eastern standard time": "America/New_York", "central standard time": "America/Chicago",
    "mountain standard time": "America/Denver", "pacific standard time": "America/Los_Angeles", "utc": "UTC",
}


def to_url(url: str) -> str:
    """webcal:// is https:// (the scheme only tells a browser to open a calendar app)."""
    url = (url or "").strip()
    return "https://" + url[len("webcal://"):] if url.lower().startswith("webcal://") else url


def _unfold(text: str) -> list[str]:
    lines: list[str] = []
    for raw in text.replace("\r\n", "\n").replace("\r", "\n").split("\n"):
        if raw[:1] in (" ", "\t") and lines:
            lines[-1] += raw[1:]
        elif raw:
            lines.append(raw)
    return lines


def _split(line: str) -> tuple[str, dict[str, str], str]:
    """NAME;PARAM=value;...:value (a colon inside a quoted parameter is no separator)."""
    quoted, cut = False, -1
    for i, ch in enumerate(line):
        if ch == '"':
            quoted = not quoted
        elif ch == ":" and not quoted:
            cut = i
            break
    if cut < 0:
        return line.upper(), {}, ""
    head, value = line[:cut], line[cut + 1:]
    parts = head.split(";")
    params = {}
    for p in parts[1:]:
        k, _, v = p.partition("=")
        params[k.upper()] = v.strip('"')
    return parts[0].upper(), params, value


def _text(value: str) -> str:
    return re.sub(r"\\([\\;,nN])", lambda m: "\n" if m.group(1) in "nN" else m.group(1), value).strip()


def _zone(name: str | None, default: tzinfo) -> tzinfo:
    if not name:
        return default
    name = name.strip().strip("/")
    for cand in (name, _WINDOWS_TZ.get(name.lower())):
        if cand:
            try:
                return ZoneInfo(cand)
            except (ZoneInfoNotFoundError, ValueError):
                pass
    # e.g. "/freeassociation.sourceforge.net/Europe/Amsterdam": the Olson name at its end
    m = re.search(r"([A-Za-z]+/[A-Za-z_+\-]+(?:/[A-Za-z_+\-]+)?)$", name)
    if m:
        try:
            return ZoneInfo(m.group(1))
        except (ZoneInfoNotFoundError, ValueError):
            pass
    return default


def _when(value: str, params: dict[str, str], default: tzinfo) -> date | datetime | None:
    """A date (whole day) or an aware moment."""
    v = value.strip()
    try:
        if params.get("VALUE") == "DATE" or re.fullmatch(r"\d{8}", v):
            return date(int(v[:4]), int(v[4:6]), int(v[6:8]))
        d = datetime(int(v[:4]), int(v[4:6]), int(v[6:8]), int(v[9:11]), int(v[11:13]), int(v[13:15] or 0))
    except (ValueError, IndexError):
        return None
    if v.endswith("Z"):
        return d.replace(tzinfo=timezone.utc)
    return d.replace(tzinfo=_zone(params.get("TZID"), default))


def _rule(value: str) -> dict[str, str]:
    return {k.upper(): v for k, _, v in (p.partition("=") for p in value.split(";") if p)}


def parse(text: str, default: tzinfo) -> list[dict[str, Any]]:
    """The VEVENTs of a feed: {"uid", "start", "end", "summary", "description", "location", "rrule", "exdates",
    "recurrence_id", "cancelled"}."""
    events: list[dict[str, Any]] = []
    cur: dict[str, Any] | None = None
    depth = 0   # inside a VALARM or another part of an event: its properties are not the event's
    for line in _unfold(text):
        name, params, value = _split(line)
        if name == "BEGIN":
            if value.upper() == "VEVENT" and cur is None:
                cur = {"exdates": set(), "summary": "", "description": "", "location": ""}
            elif cur is not None:
                depth += 1
            continue
        if name == "END":
            if cur is not None and depth:
                depth -= 1
            elif cur is not None and value.upper() == "VEVENT":
                if cur.get("start") is not None:
                    events.append(cur)
                cur = None
            continue
        if cur is None or depth:
            continue
        if name == "UID":
            cur["uid"] = value.strip()
        elif name == "DTSTART":
            cur["start"] = _when(value, params, default)
        elif name == "DTEND":
            cur["end"] = _when(value, params, default)
        elif name == "DURATION":
            cur["duration"] = _duration(value)
        elif name in ("SUMMARY", "DESCRIPTION", "LOCATION"):
            cur[name.lower()] = _text(value)
        elif name == "RRULE":
            cur["rrule"] = _rule(value)
        elif name == "EXDATE":
            for v in value.split(","):
                d = _when(v, params, default)
                if d is not None:
                    cur["exdates"].add(_key(d))
        elif name == "RECURRENCE-ID":
            cur["recurrence_id"] = _when(value, params, default)
        elif name == "STATUS":
            cur["cancelled"] = value.strip().upper() == "CANCELLED"
    return events


def _duration(value: str) -> timedelta | None:
    m = re.fullmatch(r"([+-])?P(?:(\d+)W)?(?:(\d+)D)?(?:T(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?)?", value.strip())
    if not m:
        return None
    sign = -1 if m.group(1) == "-" else 1
    w, d, h, mi, s = (int(x or 0) for x in m.groups()[1:])
    return sign * timedelta(weeks=w, days=d, hours=h, minutes=mi, seconds=s)


def _key(d: date | datetime) -> str:
    """The same occurrence, whatever zone it is written in."""
    if isinstance(d, datetime):
        return d.astimezone(timezone.utc).strftime("%Y%m%dT%H%M%S")
    return d.strftime("%Y%m%d")


def _add_months(d: date, months: int) -> date | None:
    y, m = divmod(d.month - 1 + months, 12)
    try:
        return d.replace(year=d.year + y, month=m + 1)
    except ValueError:  # the 31st in a shorter month: no occurrence that month
        return None


def _month_days(y: int, m: int, byday: list[str], bymonthday: list[int], first: date) -> list[date]:
    """The days of a month a monthly or yearly rule names (no BYDAY/BYMONTHDAY: the day of the first event)."""
    nxt = date(y + (m == 12), m % 12 + 1, 1)
    last = (nxt - timedelta(days=1)).day
    out: set[date] = set()
    for md in bymonthday:
        day = md if md > 0 else last + 1 + md
        if 1 <= day <= last:
            out.add(date(y, m, day))
    for bd in byday:
        mm = re.fullmatch(r"([+-]?\d{1,2})?(MO|TU|WE|TH|FR|SA|SU)", bd.strip().upper())
        if not mm:
            continue
        wd = _DAYS[mm.group(2)]
        days = [date(y, m, d) for d in range(1, last + 1) if date(y, m, d).weekday() == wd]
        if mm.group(1):
            n = int(mm.group(1))
            if 1 <= abs(n) <= len(days):
                out.add(days[n - 1] if n > 0 else days[n])
        else:
            out.update(days)
    if not bymonthday and not byday and first.day <= last:
        out.add(date(y, m, first.day))
    return sorted(out)


def _occurrences(ev: dict[str, Any], until_dt: datetime) -> list[date | datetime]:
    """The starts of a recurring event up to `until_dt` (in its own zone and clock)."""
    start = ev["start"]
    rule = ev.get("rrule") or {}
    freq = rule.get("FREQ", "").upper()
    try:
        interval = max(1, int(rule.get("INTERVAL", "1")))
        count = int(rule["COUNT"]) if "COUNT" in rule else None
    except ValueError:
        return [start]
    until = _when(rule["UNTIL"], {}, start.tzinfo if isinstance(start, datetime) else timezone.utc) if "UNTIL" in rule else None
    byday = [x for x in rule.get("BYDAY", "").split(",") if x]
    bymonthday = [int(x) for x in rule.get("BYMONTHDAY", "").split(",") if re.fullmatch(r"-?\d+", x)]
    bymonth = [int(x) for x in rule.get("BYMONTH", "").split(",") if x.isdigit()]
    is_dt = isinstance(start, datetime)
    day0 = start.date() if is_dt else start
    end_day = until_dt.astimezone(start.tzinfo).date() if is_dt else until_dt.date()

    def at(d: date) -> date | datetime:
        # the same clock time on that day in the event's zone (summer time included)
        return datetime(d.year, d.month, d.day, start.hour, start.minute, start.second, tzinfo=start.tzinfo) if is_dt else d

    def beyond_until(x: date | datetime) -> bool:
        if until is None:
            return False
        if isinstance(x, datetime):
            u = until if isinstance(until, datetime) else datetime(until.year, until.month, until.day, 23, 59, 59, tzinfo=x.tzinfo)
            return x > u
        return x > (until.date() if isinstance(until, datetime) else until)

    out: list[date | datetime] = []
    n = 0

    def take(days: list[date]) -> bool:
        """Add these days; False when the rule ends."""
        nonlocal n
        for d in days:
            if d < day0:
                continue
            x = at(d)
            if beyond_until(x) or (count is not None and n >= count) or d > end_day:
                return False
            n += 1
            out.append(x)
        return True

    steps = 0
    if freq == "DAILY":
        d = day0
        while steps < MAX_STEPS and take([d] if not bymonth or d.month in bymonth else []):
            d += timedelta(days=interval)
            steps += 1
    elif freq == "WEEKLY":
        wds = sorted({_DAYS[x[-2:].upper()] for x in byday if x[-2:].upper() in _DAYS}) or [day0.weekday()]
        week = day0 - timedelta(days=day0.weekday())
        while steps < MAX_STEPS and take([week + timedelta(days=w) for w in wds]):
            week += timedelta(weeks=interval)
            steps += 1
    elif freq in ("MONTHLY", "YEARLY"):
        months = interval if freq == "MONTHLY" else 12 * interval
        first = date(day0.year, day0.month, 1)
        k = 0
        while steps < MAX_STEPS:
            if freq == "YEARLY" and bymonth:
                mlist = [date(first.year + k * interval, mo, 1) for mo in sorted(bymonth)]
            else:
                one = _add_months(first, k * months)
                mlist = [one] if one else []
            if not mlist or mlist[0] > end_day:
                break
            days: list[date] = []
            for mo in mlist:
                days += _month_days(mo.year, mo.month, byday, bymonthday, day0)
            if not take(days):
                break
            k += 1
            steps += 1
    else:
        return [start]
    return out


def events_between(text: str, start: datetime, end: datetime, default: tzinfo) -> list[dict[str, Any]]:
    """The events of a feed that end after `start` and begin before `end`, in Home Assistant's calendar form."""
    parsed = parse(text, default)
    moved: dict[str, set[str]] = {}
    for ev in parsed:
        if ev.get("recurrence_id") is not None and ev.get("uid"):
            moved.setdefault(ev["uid"], set()).add(_key(ev["recurrence_id"]))
    out: list[dict[str, Any]] = []
    for ev in parsed:
        s0 = ev["start"]
        if ev.get("end") is not None:
            length = (ev["end"] - s0) if type(ev["end"]) is type(s0) else timedelta(0)
        elif ev.get("duration") is not None:
            length = ev["duration"]
        else:
            length = timedelta(days=1) if not isinstance(s0, datetime) else timedelta(0)
        if ev.get("rrule") and ev.get("recurrence_id") is None:
            starts = _occurrences(ev, end)
            skip = ev["exdates"] | moved.get(ev.get("uid") or "", set())
            starts = [x for x in starts if _key(x) not in skip]
        else:
            starts = [s0]
        if ev.get("cancelled"):
            continue
        for s in starts:
            e = s + length
            sa = s if isinstance(s, datetime) else datetime(s.year, s.month, s.day, tzinfo=start.tzinfo)
            ea = e if isinstance(e, datetime) else datetime(e.year, e.month, e.day, tzinfo=start.tzinfo)
            if sa >= end or (ea <= start if ea > sa else sa < start):
                continue
            out.append({"start": s.isoformat(), "end": e.isoformat(), "summary": ev["summary"],
                        "description": ev["description"], "location": ev["location"]})
    out.sort(key=lambda x: x["start"])
    return out
