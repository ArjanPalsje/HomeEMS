"""Events of an iCalendar (.ics) feed, without Home Assistant.

``events_between`` gives the events of a feed in a window as Home Assistant's calendar does
(``{"start", "end", "summary", "description", "location"}``, the times ISO with their offset; a whole day as a date),
so a feed and a calendar entity are read the same way. Recurring events (RRULE: daily, weekly, monthly and yearly,
with INTERVAL, COUNT, UNTIL, BYDAY, BYMONTHDAY, BYMONTH, BYSETPOS and WKST), extra dates (RDATE), dates left out (EXDATE), single occurrences moved or
changed (RECURRENCE-ID) and cancelled events are taken into account. Times keep the clock of their time zone, also
across a change to or from summer time.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone, tzinfo
import logging
import re
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

_LOGGER = logging.getLogger(__name__)

MAX_STEPS = 20000  # occurrences looked at per recurring event, at most
_DAYS = {"MO": 0, "TU": 1, "WE": 2, "TH": 3, "FR": 4, "SA": 5, "SU": 6}
# time zone names of Outlook/Exchange feeds
_WINDOWS_TZ = {
    "aus central standard time": "Australia/Darwin", "aus eastern standard time": "Australia/Sydney",
    "afghanistan standard time": "Asia/Kabul", "alaskan standard time": "America/Anchorage",
    "arab standard time": "Asia/Riyadh", "arabian standard time": "Asia/Dubai", "arabic standard time": "Asia/Baghdad",
    "argentina standard time": "America/Argentina/Buenos_Aires", "atlantic standard time": "America/Halifax",
    "azerbaijan standard time": "Asia/Baku", "azores standard time": "Atlantic/Azores",
    "bangladesh standard time": "Asia/Dhaka", "belarus standard time": "Europe/Minsk",
    "canada central standard time": "America/Regina", "cape verde standard time": "Atlantic/Cape_Verde",
    "caucasus standard time": "Asia/Yerevan", "cen. australia standard time": "Australia/Adelaide",
    "central america standard time": "America/Guatemala", "central asia standard time": "Asia/Almaty",
    "central brazilian standard time": "America/Cuiaba", "central europe standard time": "Europe/Budapest",
    "central european standard time": "Europe/Warsaw", "central pacific standard time": "Pacific/Guadalcanal",
    "central standard time": "America/Chicago", "central standard time (mexico)": "America/Mexico_City",
    "china standard time": "Asia/Shanghai", "e. africa standard time": "Africa/Nairobi",
    "e. australia standard time": "Australia/Brisbane", "e. europe standard time": "Europe/Chisinau",
    "e. south america standard time": "America/Sao_Paulo", "eastern standard time": "America/New_York",
    "eastern standard time (mexico)": "America/Cancun", "egypt standard time": "Africa/Cairo",
    "ekaterinburg standard time": "Asia/Yekaterinburg", "fle standard time": "Europe/Kyiv",
    "fiji standard time": "Pacific/Fiji", "gmt standard time": "Europe/London", "gtb standard time": "Europe/Bucharest",
    "georgian standard time": "Asia/Tbilisi", "greenland standard time": "America/Nuuk",
    "greenwich standard time": "Atlantic/Reykjavik", "hawaiian standard time": "Pacific/Honolulu",
    "india standard time": "Asia/Kolkata", "iran standard time": "Asia/Tehran", "israel standard time": "Asia/Jerusalem",
    "jordan standard time": "Asia/Amman", "kaliningrad standard time": "Europe/Kaliningrad",
    "korea standard time": "Asia/Seoul", "mauritius standard time": "Indian/Mauritius",
    "middle east standard time": "Asia/Beirut", "montevideo standard time": "America/Montevideo",
    "morocco standard time": "Africa/Casablanca", "mountain standard time": "America/Denver",
    "myanmar standard time": "Asia/Yangon", "namibia standard time": "Africa/Windhoek",
    "nepal standard time": "Asia/Kathmandu", "new zealand standard time": "Pacific/Auckland",
    "newfoundland standard time": "America/St_Johns", "north asia standard time": "Asia/Krasnoyarsk",
    "pacific sa standard time": "America/Santiago", "pacific standard time": "America/Los_Angeles",
    "pakistan standard time": "Asia/Karachi", "paraguay standard time": "America/Asuncion",
    "romance standard time": "Europe/Paris", "russian standard time": "Europe/Moscow",
    "sa eastern standard time": "America/Cayenne", "sa pacific standard time": "America/Bogota",
    "sa western standard time": "America/La_Paz", "se asia standard time": "Asia/Bangkok",
    "singapore standard time": "Asia/Singapore", "south africa standard time": "Africa/Johannesburg",
    "sri lanka standard time": "Asia/Colombo", "syria standard time": "Asia/Damascus",
    "taipei standard time": "Asia/Taipei", "tasmania standard time": "Australia/Hobart",
    "tokyo standard time": "Asia/Tokyo", "turkey standard time": "Europe/Istanbul",
    "us eastern standard time": "America/Indiana/Indianapolis", "us mountain standard time": "America/Phoenix",
    "utc": "UTC", "coordinated universal time": "UTC", "venezuela standard time": "America/Caracas",
    "vladivostok standard time": "Asia/Vladivostok", "w. australia standard time": "Australia/Perth",
    "w. central africa standard time": "Africa/Lagos", "w. europe standard time": "Europe/Berlin",
    "west asia standard time": "Asia/Tashkent", "west pacific standard time": "Pacific/Port_Moresby",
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
                cur = {"exdates": set(), "rdates": [], "summary": "", "description": "", "location": ""}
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
        elif name == "RDATE":
            for v in value.split(","):
                d = _when(v.split("/")[0], params if params.get("VALUE") != "PERIOD" else {**params, "VALUE": ""}, default)
                if d is not None:
                    cur["rdates"].append(d)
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


def _month_days(y: int, m: int, byday: list[str], bymonthday: list[int], first: date) -> list[date]:
    """The days of a month a monthly or yearly rule names (no BYDAY/BYMONTHDAY: the day of the first event)."""
    nxt = date(y + (m == 12), m % 12 + 1, 1)
    last = (nxt - timedelta(days=1)).day
    out: set[date] = set()
    named: set[date] = set()  # by weekday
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
                named.add(days[n - 1] if n > 0 else days[n])
        else:
            named.update(days)
    out |= named
    if byday and bymonthday:  # both: the days that are in both ("Friday the 13th")
        dates = {md if md > 0 else last + 1 + md for md in bymonthday}
        return sorted(d for d in out if d.day in dates and d in named)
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
    until = _when(rule["UNTIL"], {}, (start.tzinfo if isinstance(start, datetime) else None) or timezone.utc) \
        if "UNTIL" in rule else None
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

    if freq not in ("DAILY", "WEEKLY", "MONTHLY", "YEARLY") or "BYWEEKNO" in rule or "BYYEARDAY" in rule:
        return [start]  # a rule that is not understood: the first one only, never made-up days
    setpos = [int(x) for x in rule.get("BYSETPOS", "").split(",") if re.fullmatch(r"[+-]?\d+", x)]
    wkst = _DAYS.get(rule.get("WKST", "MO").strip().upper(), 0)
    weekdays = {_DAYS[x[-2:].upper()] for x in byday if x[-2:].upper() in _DAYS}

    def period(k: int) -> tuple[date, list[date]]:
        """The first day of period ``k`` and the days in it the rule names, before BYSETPOS."""
        if freq == "DAILY":
            d = day0 + timedelta(days=k * interval)
            ok = ((not bymonth or d.month in bymonth) and (not weekdays or d.weekday() in weekdays)
                  and (not bymonthday or d in _month_days(d.year, d.month, [], bymonthday, d)))
            return d, [d] if ok else []
        if freq == "WEEKLY":
            week = day0 - timedelta(days=(day0.weekday() - wkst) % 7) + timedelta(weeks=k * interval)
            names = weekdays or {day0.weekday()}
            week_days = [week + timedelta(days=x) for x in range(7)]
            return week, [d for d in week_days if d.weekday() in names and (not bymonth or d.month in bymonth)]
        if freq == "MONTHLY":
            y, m = divmod(day0.year * 12 + day0.month - 1 + k * interval, 12)
            m += 1
            if bymonth and m not in bymonth:
                return date(y, m, 1), []
            return date(y, m, 1), _month_days(y, m, byday, bymonthday, day0)
        y = day0.year + k * interval
        months = sorted({m for m in bymonth if 1 <= m <= 12}) if bymonth else \
            [day0.month] if not (byday or bymonthday) else list(range(1, 13))
        if byday and not bymonth and any(x[:-2] for x in byday):
            # the n-th weekday of the year ("20MO"), not of a month
            every = [d for m in months for d in _month_days(y, m, [x[-2:] for x in byday], bymonthday, day0)]
            days: set[date] = set()
            for x in byday:
                same = [d for d in every if d.weekday() == _DAYS.get(x[-2:].upper())]
                n_th = int(x[:-2]) if re.fullmatch(r"[+-]?\d+", x[:-2]) else None
                days.update(same if n_th is None else same[n_th - 1:n_th] if n_th > 0 else same[n_th:][:1])
            return date(y, 1, 1), sorted(days)
        return date(y, 1, 1), [d for m in months for d in _month_days(y, m, byday, bymonthday, day0)]

    out: list[date | datetime] = []
    n = 0
    for k in range(MAX_STEPS):
        try:
            first, days = period(k)
        except (OverflowError, ValueError):  # beyond the calendar
            break
        if first > end_day:
            break
        if setpos and days:
            picked = {p - 1 if p > 0 else len(days) + p for p in setpos if p}
            days = [d for j, d in enumerate(days) if j in picked]
        for d in days:
            if d < day0:
                continue
            x = at(d)
            if beyond_until(x) or (count is not None and n >= count) or d > end_day:
                return out
            n += 1
            out.append(x)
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
        try:
            out += _event_rows(ev, moved, start, end)
        except (ArithmeticError, ValueError, TypeError, KeyError) as err:  # one odd event must not hide the others
            _LOGGER.debug("Calendar event %s skipped: %s", ev.get("uid"), err)
    out.sort(key=lambda x: x["start"])
    return out


def _event_rows(ev: dict[str, Any], moved: dict[str, set[str]], start: datetime, end: datetime) -> list[dict[str, Any]]:
    """One event of a feed (all its occurrences) in the window."""
    out: list[dict[str, Any]] = []
    s0 = ev["start"]
    if ev.get("end") is not None:
        length = (ev["end"] - s0) if type(ev["end"]) is type(s0) else timedelta(0)
    elif ev.get("duration") is not None:
        length = ev["duration"]
    else:
        length = timedelta(days=1) if not isinstance(s0, datetime) else timedelta(0)
    if (ev.get("rrule") or ev["rdates"]) and ev.get("recurrence_id") is None:
        starts = _occurrences(ev, end) if ev.get("rrule") else [s0]
        have = {_key(x) for x in starts}
        starts += [x for x in ev["rdates"] if type(x) is type(s0) and _key(x) not in have]
        skip = ev["exdates"] | moved.get(ev.get("uid") or "", set())
        starts = [x for x in starts if _key(x) not in skip]
    else:
        starts = [s0]
    if ev.get("cancelled"):
        return []
    for s in starts:
        e = s + length
        sa = s if isinstance(s, datetime) else datetime(s.year, s.month, s.day, tzinfo=start.tzinfo)
        ea = e if isinstance(e, datetime) else datetime(e.year, e.month, e.day, tzinfo=start.tzinfo)
        if sa >= end or (ea <= start if ea > sa else sa < start):
            continue
        out.append({"start": s.isoformat(), "end": e.isoformat(), "summary": ev["summary"],
                    "description": ev["description"], "location": ev["location"]})
    return out
