"""The month or year report as a PDF: key figures, a chart per day or month, money, battery, net metering,
prices below zero and the devices."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date

from .pdf import PDF
from .wording import money_sign

INK, INK2, LINE, TILE = "#191919", "#666666", "#c8ccd2", "#f2f4f7"
C_IMP, C_EXP = "#257de0", "#d28e05"
M = 40.0  # page margin

MONTHS = {
    "en": ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October",
           "November", "December"],
    "nl": ["januari", "februari", "maart", "april", "mei", "juni", "juli", "augustus", "september", "oktober",
           "november", "december"],
}

T = {
    "en": {
        "title_m": "Energy report {p}", "title_y": "Energy report {p}", "made": "made on {d}",
        "measured": "measured on {n} of {l} days (from {f})", "all": "all {l} days measured",
        "imp": "From the grid", "exp": "To the grid", "net": "Net cost", "sol": "Solar", "use": "Used",
        "sav": "Saved by the battery", "tsav": "Saved", "sav_split": "battery {a} · solar {b}", "sav_ev": "car {c}", "no_sensor": "no solar sensor", "avg": "avg {v} per kWh",
        "self_use": "{v} used at home", "self_suff": "{v} self-sufficient", "bat_io": "{a} in · {b} out",
        "chart_d": "Per day: from and to the grid (kWh)", "chart_m": "Per month: from and to the grid (kWh)",
        "money": "Money", "m_imp": "Energy from the grid", "m_exp": "Energy to the grid", "m_net": "Net",
        "m_avg_imp": "Average price paid", "m_avg_exp": "Average price earned", "battery": "Battery",
        "b_in": "Charged", "b_out": "Discharged", "b_rt": "Out / in", "b_sav": "Saved",
        "netting": "Net metering",
        "net_gave": "Net metering gave {v} more than export would have earned without it ({k} delivered).",
        "net_ends": "Net metering ends on {d}. After that delivering earns only the export compensation, with any "
                    "export costs deducted; storing solar power for the evening becomes worth more.",
        "net_ended": "Net metering ended on {d}.",
        "negative": "Prices below zero",
        "neg_none": "No prices below zero in this period.",
        "neg_text": "{h} with a price below zero. Taken from the grid then: {a} (earned {b}). Delivered then: {c} "
                    "(cost {d}).",
        "neg_cut": "The solar inverter was limited for {h}.",
        "devices": "Devices", "removed": "Removed device", "d_name": "Device", "d_kwh": "Energy", "d_share": "Share of use",
        "page": "page {n}", "hours": "{v} h", "nothing": "No measurements in this period yet.",
        "coverage": "Data coverage",
        "cov_meas": "Measured {p} of the time HomeEMS ran ({h} without a measurement).",
        "cov_price": "No price was known for {k} of the grid energy ({p} priced): the amounts marked * are incomplete.",
    },
    "nl": {
        "title_m": "Energieoverzicht {p}", "title_y": "Energieoverzicht {p}", "made": "gemaakt op {d}",
        "measured": "gemeten op {n} van {l} dagen (vanaf {f})", "all": "alle {l} dagen gemeten",
        "imp": "Afgenomen", "exp": "Teruggeleverd", "net": "Netto kosten", "sol": "Zonne-opwek", "use": "Verbruikt",
        "sav": "Bespaard door de accu", "tsav": "Bespaard", "sav_split": "accu {a} · zon {b}", "sav_ev": "auto {c}", "no_sensor": "geen zonnesensor", "avg": "gem. {v} per kWh",
        "self_use": "{v} zelf gebruikt", "self_suff": "{v} zelfvoorzienend", "bat_io": "{a} in · {b} uit",
        "chart_d": "Per dag: afgenomen en teruggeleverd (kWh)", "chart_m": "Per maand: afgenomen en teruggeleverd (kWh)",
        "money": "Geld", "m_imp": "Afgenomen energie", "m_exp": "Teruggeleverde energie", "m_net": "Netto",
        "m_avg_imp": "Gemiddelde afnameprijs", "m_avg_exp": "Gemiddelde terugleverprijs", "battery": "Accu",
        "b_in": "Geladen", "b_out": "Ontladen", "b_rt": "Uit / in", "b_sav": "Bespaard",
        "netting": "Salderen",
        "net_gave": "Salderen leverde {v} meer op dan teruglevering zonder salderen ({k} teruggeleverd).",
        "net_ends": "Salderen stopt op {d}. Daarna levert teruglevering alleen de terugleververgoeding op, min "
                    "eventuele terugleverkosten; zonnestroom opslaan voor de avond wordt dan meer waard.",
        "net_ended": "Salderen is gestopt op {d}.",
        "negative": "Negatieve prijzen",
        "neg_none": "Geen negatieve prijzen in deze periode.",
        "neg_text": "{h} met een prijs onder nul. Toen afgenomen: {a} (verdiend {b}). Toen teruggeleverd: {c} "
                    "(kostte {d}).",
        "neg_cut": "De omvormer is {h} beperkt.",
        "devices": "Apparaten", "removed": "Verwijderd apparaat", "d_name": "Apparaat", "d_kwh": "Energie", "d_share": "Deel van verbruik",
        "page": "pagina {n}", "hours": "{v} uur", "nothing": "Nog geen metingen in deze periode.",
        "coverage": "Datadekking",
        "cov_meas": "{p} van de tijd dat HomeEMS draaide is gemeten ({h} zonder meting).",
        "cov_price": "Voor {k} van de netenergie was geen prijs bekend ({p} geprijsd): de bedragen met * zijn onvolledig.",
    },
}


@dataclass
class ReportContext:
    lang: str = "en"
    currency: str = "EUR"
    title: str = "HomeEMS"
    today: date = field(default_factory=date.today)
    devices: dict[str, str] = field(default_factory=dict)  # id -> name
    has_battery: bool = False
    has_solar: bool = False
    net_end: date | None = None  # when net metering ends (or ended)
    net_enabled: bool = False


class _Fmt:
    def __init__(self, ctx: ReportContext) -> None:
        self.nl = ctx.lang == "nl"
        sign = money_sign(ctx.currency)
        self.cur = sign if sign != ctx.currency else f"{sign} "  # a code apart from the amount
        self.lang = ctx.lang

    def num(self, v: float, d: int = 1) -> str:
        s = f"{v:,.{d}f}"
        return s.replace(",", "_").replace(".", ",").replace("_", ".") if self.nl else s

    def kwh(self, v: float) -> str:
        return f"{self.num(v, 0 if abs(v) >= 100 else 1)} kWh"

    def money(self, v: float) -> str:
        sign = "-" if v < -0.005 else ""
        return f"{sign}{self.cur}{self.num(abs(v), 2)}"

    def price(self, v: float) -> str:
        return f"{self.cur}{self.num(v, 3)}"

    def pct(self, v: float) -> str:
        return f"{self.num(100 * v, 0)}%"

    def day(self, d: date) -> str:
        return f"{d.day} {MONTHS[self.lang][d.month - 1]} {d.year}"

    def hours(self, s: float, t: dict) -> str:
        return t["hours"].format(v=self.num(s / 3600, 1 if s < 36000 else 0))


def build_report(data: dict, ctx: ReportContext) -> bytes:
    """``data``: a month or year from :class:`EnergyLedger`."""
    lang = ctx.lang if ctx.lang in T else "en"
    ctx.lang = lang
    t, f = T[lang], _Fmt(ctx)
    month = data.get("kind") == "month"
    period = f"{MONTHS[lang][data['month'] - 1]} {data['year']}" if month else str(data["year"])
    title = (t["title_m"] if month else t["title_y"]).format(p=period)
    pdf = PDF(title)
    W = pdf.w - 2 * M
    pages = [1]

    def footer() -> None:
        pdf.line(M, pdf.h - 30, pdf.w - M, pdf.h - 30, LINE, 0.5)
        pdf.text(M, pdf.h - 18, "HomeEMS", 7.5, color=INK2)
        pdf.text(pdf.w - M, pdf.h - 18, t["page"].format(n=pages[-1]), 7.5, color=INK2, align="right")

    def need(y: float, h: float) -> float:
        if y + h <= pdf.h - 45:
            return y
        footer()
        pdf.page()
        pages.append(pages[-1] + 1)
        return 50.0

    # ---- heading
    pdf.text(M, 58, title, 20, bold=True, color=INK)
    n, length = data.get("days", 0), data.get("length", 0)
    sub = [ctx.title, t["made"].format(d=f.day(ctx.today))]
    if n and data.get("first"):
        sub.append(t["all"].format(l=length) if n >= length else
                   t["measured"].format(n=n, l=length, f=f.day(date.fromisoformat(data["first"]))))
    pdf.text(M, 76, "  ·  ".join(sub), 8.5, color=INK2)
    y = 96.0
    if not n:
        pdf.text(M, y + 20, t["nothing"], 11, color=INK2)
        footer()
        return pdf.output()

    # ---- coverage: money without a price for part of the energy is a lower bound, marked with *
    cov = data.get("coverage") or {}
    star = " *" if cov.get("money_complete") is False else ""

    def money_s(v: float) -> str:
        return f.money(v) + star

    # ---- key figures: two rows of three tiles
    tiles = [
        (t["imp"], f.kwh(data["imp"]), money_s(data["cost"])),
        (t["exp"], f.kwh(data["exp"]), money_s(data["rev"])),
        (t["net"], money_s(data["net_cost"]), t["avg"].format(v=f.price(data["avg_imp"])) if data["avg_imp"] else ""),
        (t["sol"], f.kwh(data["sol"]) if ctx.has_solar else "—",
         (t["self_use"].format(v=f.pct(data["self_use"])) if data["self_use"] is not None else "") if ctx.has_solar
         else t["no_sensor"]),
        (t["use"], f.kwh(data["use"]),
         t["self_suff"].format(v=f.pct(data["self_suff"])) if data["self_suff"] is not None else ""),
    ]
    ev = data.get("evsav", 0.0) if data.get("evn") else None
    if ctx.has_solar or ev is not None:  # the panels, the battery and charging the car at the right time together
        split = [t["sav_split"].format(a=f.money(data["sav"]), b=f.money(data.get("ssav", 0.0)))] \
            if ctx.has_solar and ctx.has_battery else []
        if ev is not None:
            split.append(t["sav_ev"].format(c=f.money(ev)))
        tiles.append((t["tsav"], f.money(data["sav"] + data.get("ssav", 0.0) + (ev or 0.0)), " · ".join(split)))
    elif ctx.has_battery:
        tiles.append((t["sav"], f.money(data["sav"]), t["bat_io"].format(a=f.kwh(data["bin"]), b=f.kwh(data["bout"]))))
    tw, th, gap = (W - 20) / 3, 54.0, 10.0
    for k, (label, value, note) in enumerate(tiles):
        x, ty = M + (k % 3) * (tw + gap), y + (k // 3) * (th + gap)
        pdf.rect(x, ty, tw, th, TILE)
        pdf.text(x + 10, ty + 15, label, 8, color=INK2)
        pdf.text(x + 10, ty + 34, value, 15, bold=True, color=INK)
        if note:
            pdf.text(x + 10, ty + 47, note, 7.5, color=INK2)
    y += 2 * (th + gap) + 14

    # ---- chart: import up, export down, per day or per month
    rows = data.get("rows") or []
    if month:
        by_day = {r["day"]: r for r in rows}
        bars = [(str(d), by_day.get(f"{data['year']:04d}-{data['month']:02d}-{d:02d}")) for d in range(1, length + 1)]
    else:
        bars = [(MONTHS[lang][r["month"] - 1][:3], r if r.get("days") else None) for r in rows]
    pdf.text(M, y, t["chart_d"] if month else t["chart_m"], 10.5, bold=True, color=INK)
    lx = pdf.w - M
    for label, col in ((t["exp"], C_EXP), (t["imp"], C_IMP)):
        lw = pdf.text(lx, y, label, 8, color=INK2, align="right")
        pdf.rect(lx - lw - 12, y - 7, 8, 8, col)
        lx -= lw + 24
    y += 12
    ch, ax = 150.0, M + 34
    top = max([b["imp"] for _l, b in bars if b] + [0.1])
    bot = max([b["exp"] for _l, b in bars if b] + [0.0])
    span = top + bot
    zero = y + ch * top / span
    scale = ch / span
    pdf.line(ax, zero, pdf.w - M, zero, INK2, 0.6)
    pdf.text(ax - 5, y + 7, f.num(top, 0 if top >= 10 else 1), 7.5, color=INK2, align="right")
    pdf.line(ax, y + 1, pdf.w - M, y + 1, LINE, 0.3)
    if bot > 0:
        pdf.text(ax - 5, y + ch, f.num(bot, 0 if bot >= 10 else 1), 7.5, color=INK2, align="right")
        pdf.line(ax, y + ch, pdf.w - M, y + ch, LINE, 0.3)
    if y + ch - zero >= 12 or bot == 0:
        pdf.text(ax - 5, zero + 3, "0", 7.5, color=INK2, align="right")
    slot = (pdf.w - M - ax) / max(1, len(bars))
    bw = max(1.5, slot * 0.62)
    for k, (label, b) in enumerate(bars):
        x = ax + k * slot + (slot - bw) / 2
        if b:
            pdf.rect(x, zero - b["imp"] * scale, bw, b["imp"] * scale, C_IMP)
            pdf.rect(x, zero + 0.6, bw, b["exp"] * scale, C_EXP)
        if not month or k % 2 == 0 or len(bars) <= 16:
            pdf.text(x + bw / 2, y + ch + 12, label, 7, color=INK2, align="center")
    y += ch + 34

    # ---- money and battery, side by side
    def table(x: float, ty: float, heading: str, items: list[tuple[str, str]], width: float) -> float:
        pdf.text(x, ty, heading, 10.5, bold=True, color=INK)
        ty += 8
        for label, value in items:
            ty += 15
            pdf.text(x, ty, label, 9, color=INK)
            pdf.text(x + width, ty, value, 9, bold=True, color=INK, align="right")
            pdf.line(x, ty + 5, x + width, ty + 5, LINE, 0.3)
        return ty + 22

    col_w = (W - 30) / 2
    money = [(t["m_imp"], money_s(data["cost"])), (t["m_exp"], money_s(-data["rev"])),
             (t["m_net"], money_s(data["net_cost"]))]
    if data["avg_imp"] is not None:
        money.append((t["m_avg_imp"], f.price(data["avg_imp"])))
    if data["avg_exp"] is not None:
        money.append((t["m_avg_exp"], f.price(data["avg_exp"])))
    y = need(y, 120)
    y1 = table(M, y, t["money"], money, col_w)
    y2 = y
    if ctx.has_battery:
        bat = [(t["b_in"], f.kwh(data["bin"])), (t["b_out"], f.kwh(data["bout"]))]
        if data["bat_rt"] is not None:
            bat.append((t["b_rt"], f.pct(data["bat_rt"])))
        bat.append((t["b_sav"], f.money(data["sav"])))
        y2 = table(M + col_w + 30, y, t["battery"], bat, col_w)
    y = max(y1, y2)

    # ---- coverage: only when something was not measured or not priced
    cov_lines = []
    if cov.get("measured") is not None and cov["measured"] < 0.995:
        cov_lines.append(t["cov_meas"].format(p=f.pct(cov["measured"]), h=f.hours(cov.get("gap_s") or 0.0, t)))
    if cov.get("money_complete") is False:
        cov_lines.append(t["cov_price"].format(k=f.kwh(cov.get("unpriced_kwh") or 0.0),
                                               p=f.pct(cov["priced_energy"]) if cov.get("priced_energy") is not None else "—"))
    if cov_lines:
        y = need(y, 60)
        pdf.text(M, y, t["coverage"], 10.5, bold=True, color=INK)
        y += 16
        for line in cov_lines:
            y = pdf.wrap(M, y, line, W, 9, INK) + 3
        y += 12

    # ---- net metering
    first = date.fromisoformat(data["first"]) if data.get("first") else ctx.today
    net_lines = []
    if abs(data.get("net", 0.0)) >= 0.005:
        net_lines.append(t["net_gave"].format(v=f.money(data["net"]), k=f.kwh(data["exp"])))
    if ctx.net_enabled and ctx.net_end is not None:
        if ctx.net_end > ctx.today:
            net_lines.append(t["net_ends"].format(d=f.day(ctx.net_end)))
        elif ctx.net_end >= first:
            net_lines.append(t["net_ended"].format(d=f.day(ctx.net_end)))
    if net_lines:
        y = need(y, 60)
        pdf.text(M, y, t["netting"], 10.5, bold=True, color=INK)
        y += 16
        for line in net_lines:
            y = pdf.wrap(M, y, line, W, 9, INK) + 3
        y += 12

    # ---- prices below zero
    y = need(y, 60)
    pdf.text(M, y, t["negative"], 10.5, bold=True, color=INK)
    y += 16
    if data.get("neg_s", 0) < 60:
        y = pdf.wrap(M, y, t["neg_none"], W, 9, INK)
    else:
        y = pdf.wrap(M, y, t["neg_text"].format(h=f.hours(data["neg_s"], t), a=f.kwh(data["nimp"]),
                                                b=f.money(data["nearn"]), c=f.kwh(data["nexp"]),
                                                d=f.money(data["ncost"])), W, 9, INK)
        if data.get("cut_s", 0) >= 60:
            y = pdf.wrap(M, y, t["neg_cut"].format(h=f.hours(data["cut_s"], t)), W, 9, INK)
    y += 12

    # ---- devices
    # a device removed before its name was kept: under one line (no internal ids in the report)
    per: dict[str, float] = {}
    for sid, v in (data.get("dev") or {}).items():
        name = ctx.devices.get(sid) or t["removed"]
        per[name] = per.get(name, 0.0) + v
    dev = sorted(((n, v) for n, v in per.items() if v >= 0.05), key=lambda r: -r[1])
    if dev:
        y = need(y, 50)
        pdf.text(M, y, t["devices"], 10.5, bold=True, color=INK)
        y += 16
        pdf.text(M, y, t["d_name"], 8, color=INK2)
        pdf.text(M + W * 0.7, y, t["d_kwh"], 8, color=INK2, align="right")
        pdf.text(M + W, y, t["d_share"], 8, color=INK2, align="right")
        for name, v in dev:
            y = need(y + 15, 10)
            pdf.text(M, y, name, 9, color=INK)
            pdf.text(M + W * 0.7, y, f.kwh(v), 9, color=INK, align="right")
            share = v / data["use"] if data["use"] > 0.05 else None
            pdf.text(M + W, y, f.pct(share) if share is not None else "—", 9, color=INK, align="right")
            pdf.line(M, y + 5, M + W, y + 5, LINE, 0.3)
    footer()
    return pdf.output()
