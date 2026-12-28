"""Numbers and words of a spoken command, in Dutch and English. Pure Python."""

from __future__ import annotations

import re

_UNITS = {
    "nl": ["nul", "een", "twee", "drie", "vier", "vijf", "zes", "zeven", "acht", "negen", "tien", "elf", "twaalf",
           "dertien", "veertien", "vijftien", "zestien", "zeventien", "achttien", "negentien"],
    "en": ["zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten", "eleven", "twelve",
           "thirteen", "fourteen", "fifteen", "sixteen", "seventeen", "eighteen", "nineteen"],
}
_TENS = {
    "nl": ["twintig", "dertig", "veertig", "vijftig", "zestig", "zeventig", "tachtig", "negentig"],
    "en": ["twenty", "thirty", "forty", "fifty", "sixty", "seventy", "eighty", "ninety"],
}


def _words() -> dict[str, int]:
    out = {"honderd": 100, "hundred": 100, "one hundred": 100, "a hundred": 100}
    for lang in ("nl", "en"):
        units, tens = _UNITS[lang], _TENS[lang]
        out.update({w: n for n, w in enumerate(units)})
        for k, ten in enumerate(tens):
            base = (k + 2) * 10
            out[ten] = base
            for n in range(1, 10):
                if lang == "en":
                    out[f"{ten} {units[n]}"] = base + n
                else:
                    out[f"{units[n]}en{ten}"] = base + n  # vijfentachtig; tweeëntachtig is written without the dots here
    return out


WORDS = _words()


def percent(text: object) -> int | None:
    """"80", "80%", "80 procent", "tachtig procent", "eighty-five percent": 0..100; None: no such number in it."""
    t = str(text or "").lower().replace("ë", "e").replace("é", "e").replace("-", " ")
    t = re.sub(r"\b(procent|percent|per cent|pct)\b|%", " ", t)
    t = " ".join(t.split()).strip(" .!?")
    m = re.fullmatch(r"(\d{1,3})(?:[.,]\d+)?", t)
    n = int(m.group(1)) if m else WORDS.get(t)
    return n if n is not None and 0 <= n <= 100 else None


def sayable(name: str) -> str | None:
    """A device's name as part of a sentence to listen for: letters, digits and spaces only."""
    out = " ".join(re.sub(r"[^\w\s]|_", " ", name.lower()).split())
    return out if len(out) >= 2 else None
