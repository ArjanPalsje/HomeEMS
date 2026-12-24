"""A small PDF writer: A4 pages with text, lines and filled rectangles. No dependencies.

Uses the standard Helvetica fonts (every PDF reader has them) with the Windows
Latin-1 encoding, so € and accented letters print. Coordinates are in points
from the top left of the page.
"""

from __future__ import annotations

import unicodedata

A4 = (595.28, 841.89)

# advance widths (1/1000 em) of the characters 32..126
_HELV = [278, 278, 355, 556, 556, 889, 667, 191, 333, 333, 389, 584, 278, 333, 278, 278, 556, 556, 556, 556, 556,
         556, 556, 556, 556, 556, 278, 278, 584, 584, 584, 556, 1015, 667, 667, 722, 722, 667, 611, 778, 722, 278,
         500, 667, 556, 833, 722, 778, 667, 778, 722, 667, 611, 722, 667, 944, 667, 667, 611, 278, 278, 278, 469,
         556, 333, 556, 556, 500, 556, 556, 278, 556, 556, 222, 222, 500, 222, 833, 556, 556, 556, 556, 333, 500,
         278, 556, 500, 722, 500, 500, 500, 334, 260, 334, 584]
_BOLD = [278, 333, 474, 556, 556, 889, 722, 238, 333, 333, 389, 584, 278, 333, 278, 278, 556, 556, 556, 556, 556,
         556, 556, 556, 556, 556, 333, 333, 584, 584, 584, 611, 975, 722, 722, 722, 722, 667, 611, 778, 722, 278,
         556, 722, 611, 833, 722, 778, 667, 778, 722, 667, 611, 722, 667, 944, 667, 667, 611, 333, 278, 333, 584,
         556, 333, 556, 611, 556, 611, 556, 333, 611, 611, 278, 278, 556, 278, 889, 611, 611, 611, 611, 389, 556,
         333, 611, 556, 778, 556, 556, 500, 389, 280, 389, 584]


# letters outside the encoding of the standard fonts, written with letters that are in it
_LATIN = dict(zip("ŁłĐđĦħıĸŁłŊŋŦŧ", "LlDdHhikLlNnTt"))
_CYR = dict(zip("абвгдеёжзийклмнопрстуфхцчшщъыьэюяіїєґ",
                ["a", "b", "v", "g", "d", "e", "yo", "zh", "z", "i", "y", "k", "l", "m", "n", "o", "p", "r", "s", "t",
                 "u", "f", "kh", "ts", "ch", "sh", "shch", "", "y", "", "e", "yu", "ya", "i", "yi", "ye", "g"]))
_GREEK = dict(zip("αβγδεζηθικλμνξοπρσςτυφχψω",
                  ["a", "v", "g", "d", "e", "z", "i", "th", "i", "k", "l", "m", "n", "x", "o", "p", "r", "s", "s", "t",
                   "y", "f", "ch", "ps", "o"]))


def printable(s: str) -> str:
    """The text with only characters the standard fonts have: a letter from another alphabet as it is commonly
    written in Latin letters, an accent the fonts do not know left out."""
    out = []
    for ch in s:
        try:
            ch.encode("cp1252")
            out.append(ch)
            continue
        except UnicodeEncodeError:
            pass
        for part in (ch, unicodedata.normalize("NFKD", ch)[:1]):
            low = part.lower()
            got = _LATIN.get(part) or _CYR.get(low, _GREEK.get(low))
            if got is not None:
                out.append(got.capitalize() if part != low and part not in _LATIN else got)
                break
        else:
            plain = "".join(c for c in unicodedata.normalize("NFKD", ch) if not unicodedata.combining(c))
            out.append(plain.encode("cp1252", errors="replace").decode("cp1252"))
    return "".join(out)


def text_width(s: str, size: float, bold: bool = False) -> float:
    s = printable(s)
    table = _BOLD if bold else _HELV
    w = 0
    for ch in s:
        o = ord(ch)
        w += table[o - 32] if 32 <= o <= 126 else 278 if ch in "ìíîïÌÍÎÏ" else 556
    return w * size / 1000


def _rgb(c) -> str:
    if isinstance(c, str):
        c = c.lstrip("#")
        c = tuple(int(c[k:k + 2], 16) / 255 for k in (0, 2, 4))
    return " ".join(f"{v:.3f}" for v in c)


def _esc(s: str) -> str:
    out = []
    for b in printable(s).encode("cp1252", errors="replace"):
        ch = chr(b)
        if ch in "\\()":
            out.append("\\" + ch)
        elif 32 <= b <= 126:
            out.append(ch)
        else:
            out.append(f"\\{b:03o}")
    return "".join(out)


class PDF:
    def __init__(self, title: str = "") -> None:
        self.w, self.h = A4
        self.title = title
        self.pages: list[list[str]] = []
        self.page()

    def page(self) -> None:
        self._ops: list[str] = []
        self.pages.append(self._ops)

    def text(self, x: float, y: float, s: str, size: float = 10, bold: bool = False, color="#000000",
             align: str = "left") -> float:
        """Text with its baseline at ``y``; ``align`` left, right (x is the right end) or center. Returns its width."""
        w = text_width(s, size, bold)
        if align == "right":
            x -= w
        elif align == "center":
            x -= w / 2
        self._ops.append(f"BT /{'F2' if bold else 'F1'} {size:g} Tf {_rgb(color)} rg {x:.2f} {self.h - y:.2f} Td "
                         f"({_esc(s)}) Tj ET")
        return w

    def rect(self, x: float, y: float, w: float, h: float, fill="#000000") -> None:
        """A filled rectangle; (x, y) is its top left corner."""
        if w <= 0 or h <= 0:
            return
        self._ops.append(f"{_rgb(fill)} rg {x:.2f} {self.h - y - h:.2f} {w:.2f} {h:.2f} re f")

    def line(self, x1: float, y1: float, x2: float, y2: float, color="#000000", width: float = 0.5) -> None:
        self._ops.append(f"{_rgb(color)} RG {width:g} w {x1:.2f} {self.h - y1:.2f} m {x2:.2f} {self.h - y2:.2f} l S")

    def wrap(self, x: float, y: float, s: str, width: float, size: float = 9, color="#000000",
             leading: float | None = None) -> float:
        """Text broken into lines that fit ``width``; returns the y below the last line."""
        leading = leading or size * 1.35
        line = ""
        for word in s.split():
            test = f"{line} {word}".strip()
            if text_width(test, size) > width and line:
                self.text(x, y, line, size, color=color)
                y += leading
                line = word
            else:
                line = test
        if line:
            self.text(x, y, line, size, color=color)
            y += leading
        return y

    def output(self) -> bytes:
        objs: list[bytes] = []

        def add(body: str | bytes) -> int:
            objs.append(body.encode("latin-1") if isinstance(body, str) else body)
            return len(objs)

        add("<< /Type /Catalog /Pages 2 0 R >>")
        add("")  # the page tree, filled in below
        f1 = add("<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>")
        f2 = add("<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold /Encoding /WinAnsiEncoding >>")
        kids = []
        for ops in self.pages:
            data = "\n".join(ops).encode("latin-1")
            content = add(b"<< /Length " + str(len(data)).encode() + b" >>\nstream\n" + data + b"\nendstream")
            kids.append(add(f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 {self.w:.2f} {self.h:.2f}] "
                            f"/Resources << /Font << /F1 {f1} 0 R /F2 {f2} 0 R >> >> /Contents {content} 0 R >>"))
        objs[1] = f"<< /Type /Pages /Kids [{' '.join(f'{k} 0 R' for k in kids)}] /Count {len(kids)} >>".encode()
        info = add(f"<< /Title ({_esc(self.title)}) /Producer (HomeEMS) >>")
        out = bytearray(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
        offsets = []
        for n, body in enumerate(objs, 1):
            offsets.append(len(out))
            out += f"{n} 0 obj\n".encode() + body + b"\nendobj\n"
        xref = len(out)
        out += f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n".encode()
        for off in offsets:
            out += f"{off:010d} 00000 n \n".encode()
        out += f"trailer\n<< /Size {len(objs) + 1} /Root 1 0 R /Info {info} 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()
        return bytes(out)
