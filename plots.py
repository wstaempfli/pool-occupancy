#!/usr/bin/env python3
"""Render occupancy charts for the README, straight from data/occupancy.csv.

Standard library only (same constraint as collect.py). For the two headline
pools (Hallenbad City, Hallenbad Bläsi) it writes two SVGs each into charts/:

  <pool>_average.svg  the average day: mean occupancy by hour, with a ±1 s.d.
                      band. Averaged over OPEN hours only — an hour counts for a
                      weekday/weekend only when the pool is actually in use then
                      (read from the data), so closed hours are never averaged in.
  <pool>_days.svg     a small-multiple calendar: one mini-plot per day collected,
                      laid out Mon–Sun × week, to inspect any single day.

It then rewrites the block between the markers in README.md. Output depends only
on the data, so a run with no new sample produces no diff (and no commit).

    python3 plots.py
"""
import csv
import statistics
from collections import defaultdict
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data" / "occupancy.csv"
CHARTS = ROOT / "charts"
README = ROOT / "README.md"
MARK_A, MARK_B = "<!-- charts:start -->", "<!-- charts:end -->"

# pools to chart: (slug, uid, display name, accent colour)
POOLS = [
    ("city",   "SSD-4", "Hallenbad City",  "#2563c9"),
    ("blaesi", "SSD-2", "Hallenbad Bläsi", "#0e8f86"),
]
DOW = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
RECENT_WEEKS = 8          # cap the per-day calendar to the most recent weeks

# chart ink (single light theme; renders on GitHub light & dark as a white card)
C = dict(card="#ffffff", edge="#e4e9ef", ink="#1b1f24", ink2="#5c6672",
         ink3="#8a94a2", grid="#eaeef3", base="#c3cad3")


def esc(s):
    return str(s).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def fnum(x):
    return f"{x:.2f}".rstrip("0").rstrip(".")


# --------------------------------------------------------------------- data

def load():
    rows = []
    with DATA.open(encoding="utf-8") as f:
        for r in csv.DictReader(f):
            try:
                dt = datetime.fromisoformat(r["timestamp"])
                ppl, cap = int(r["people"]), int(r["capacity"])
            except (ValueError, KeyError):
                continue
            if cap <= 0:
                continue
            rows.append({"uid": r["uid"], "dt": dt, "date": r["timestamp"][:10],
                         "h": dt.hour, "hf": dt.hour + dt.minute / 60.0,
                         "wend": dt.weekday() >= 5, "ppl": ppl, "cap": cap,
                         "pct": ppl / cap * 100.0})
    return rows


def average_profile(samples):
    """Mean + s.d. of % by hour, counting an hour only where the pool is open.

    open(weekend?, hour) := on at least half the sampled days of that type, the
    pool had someone in it that hour. So a closed weekend morning is dropped
    rather than averaged in as 0.
    """
    perdaytype = defaultdict(lambda: defaultdict(list))   # (wend,h) -> date -> [pct]
    for s in samples:
        perdaytype[(s["wend"], s["h"])][s["date"]].append(s["pct"])
    open_set = set()
    for key, daymap in perdaytype.items():
        active = sum(1 for pcts in daymap.values() if max(pcts) > 0)
        if daymap and active / len(daymap) >= 0.5:
            open_set.add(key)
    prof = []
    for h in range(24):
        vals, days = [], set()
        for s in samples:
            if s["h"] == h and (s["wend"], h) in open_set:
                vals.append(s["pct"]); days.add(s["date"])
        if vals:
            prof.append({"h": h, "avg": statistics.mean(vals),
                         "sd": statistics.pstdev(vals) if len(vals) > 1 else 0.0,
                         "n": len(days)})
    return prof


def nice_ymax(peak):
    for t in (100, 120, 140, 160, 180, 200):
        if peak <= t - 1:
            return t
    return 220


# --------------------------------------------------------------------- svg

def svg_open(w, h):
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" '
            f'viewBox="0 0 {w} {h}" font-family="-apple-system,Segoe UI,Roboto,'
            f'Helvetica,Arial,sans-serif">'
            f'<rect x="0.5" y="0.5" width="{w-1}" height="{h-1}" rx="12" '
            f'fill="{C["card"]}" stroke="{C["edge"]}"/>')


def text(x, y, s, size=12, fill=None, anchor="start", weight=None):
    a = f' text-anchor="{anchor}"' if anchor != "start" else ""
    wt = f' font-weight="{weight}"' if weight else ""
    return (f'<text x="{fnum(x)}" y="{fnum(y)}" font-size="{size}" '
            f'fill="{fill or C["ink"]}"{a}{wt}>{esc(s)}</text>')


def render_average(name, color, prof, cap, ndays, ymax):
    W, H = 760, 300
    l, r, t, b = 44, 16, 50, 38
    pw, ph = W - l - r, H - t - b
    hs = [p["h"] for p in prof]
    h0, h1 = min(hs), max(hs)
    X = lambda h: l + (pw * (h - h0) / (h1 - h0) if h1 > h0 else 0)
    Y = lambda v: t + ph * (1 - min(v, ymax) / ymax)
    s = [svg_open(W, H)]
    s.append(text(l, 26, f"{name} — average day", 15, weight="700"))
    s.append(text(l, 42, f"mean ± 1 s.d. of occupancy, by hour · % of the "
                  f"{cap}-person cap · {ndays} days · open hours only",
                  11.5, C["ink2"]))
    # y gridlines
    for g in [v for v in (0, 25, 50, 75, 100, 125, 150, 175, 200) if v <= ymax]:
        y = Y(g)
        dash = ' stroke-dasharray="4 4"' if g == 100 else ''
        s.append(f'<line x1="{l}" y1="{fnum(y)}" x2="{W-r}" y2="{fnum(y)}" '
                 f'stroke="{C["base"] if g==100 else C["grid"]}"{dash}/>')
        s.append(text(l - 7, y + 3.5, str(g), 10.5, C["ink3"], "end"))
    if ymax >= 100:
        s.append(text(W - r, Y(100) - 4, f"full · {cap}", 10, C["ink3"], "end"))
    for h in range(h0, h1 + 1):
        if h % 3 == 0:
            s.append(text(X(h), H - 14, f"{h:02d}", 10.5, C["ink3"], "middle"))
    s.append(text(l, H - 2, "hour of day →", 10, C["ink3"]))
    # s.d. band
    up = " ".join(f"{fnum(X(p['h']))},{fnum(Y(p['avg']+p['sd']))}" for p in prof)
    dn = " ".join(f"{fnum(X(p['h']))},{fnum(Y(max(0,p['avg']-p['sd'])))}"
                  for p in reversed(prof))
    s.append(f'<polygon points="{up} {dn}" fill="{color}" fill-opacity="0.14"/>')
    # mean line + dots
    line = " ".join(f"{fnum(X(p['h']))},{fnum(Y(p['avg']))}" for p in prof)
    s.append(f'<polyline points="{line}" fill="none" stroke="{color}" '
             f'stroke-width="2.4" stroke-linejoin="round" stroke-linecap="round"/>')
    for p in prof:
        s.append(f'<circle cx="{fnum(X(p["h"]))}" cy="{fnum(Y(p["avg"]))}" r="2.6" '
                 f'fill="{color}"/>')
    s.append("</svg>")
    return "".join(s)


def render_days(name, color, samples, ymax):
    # group samples by date; keep the most recent RECENT_WEEKS weeks
    bydate = defaultdict(list)
    for s in samples:
        bydate[s["date"]].append(s)
    dates = sorted(bydate)
    if not dates:
        return None
    last = datetime.fromisoformat(dates[-1] + "T00:00:00").date()
    # monday of the last date's week
    def monday(d):
        dd = datetime.fromisoformat(d + "T00:00:00").date()
        return (dd.toordinal() - dd.weekday())
    weeks = sorted({monday(d) for d in dates})
    weeks = weeks[-RECENT_WEEKS:]
    first_mon = weeks[0]
    dates = [d for d in dates if monday(d) >= first_mon]
    nrows = len(weeks)

    pad, gut, top = 14, 40, 54
    cellW, cellH, gap = 96, 74, 10
    W = pad * 2 + gut + 7 * cellW + 6 * gap
    H = top + nrows * (cellH + gap) + 8
    s = [svg_open(W, H)]
    s.append(text(pad, 26, f"{name} — each day", 15, weight="700"))
    s.append(text(pad, 42, f"occupancy through the day · % of cap · 06–22h "
                  f"· most recent {len(weeks)} week(s)", 11.5, C["ink2"]))
    gx = pad + gut
    for i, wd in enumerate(DOW):
        s.append(text(gx + i * (cellW + gap) + cellW / 2, top - 6, wd, 10.5,
                      C["ink3"], "middle"))

    H0, H1 = 6, 22
    for d in dates:
        dd = datetime.fromisoformat(d + "T00:00:00").date()
        col = dd.weekday()
        row = weeks.index(dd.toordinal() - col)
        cx = gx + col * (cellW + gap)
        cy = top + row * (cellH + gap)
        X = lambda hf: cx + cellW * min(max((hf - H0) / (H1 - H0), 0), 1)
        Y = lambda v: cy + cellH * (1 - min(v, ymax) / ymax)
        s.append(f'<rect x="{fnum(cx)}" y="{fnum(cy)}" width="{cellW}" '
                 f'height="{cellH}" rx="6" fill="none" stroke="{C["grid"]}"/>')
        if ymax >= 100:
            s.append(f'<line x1="{fnum(cx)}" y1="{fnum(Y(100))}" x2="{fnum(cx+cellW)}" '
                     f'y2="{fnum(Y(100))}" stroke="{C["base"]}" stroke-dasharray="3 3"/>')
        pts = sorted(bydate[d], key=lambda z: z["hf"])
        poly = " ".join(f"{fnum(X(p['hf']))},{fnum(Y(p['pct']))}" for p in pts
                        if H0 <= p["hf"] <= H1)
        if poly:
            # area + line
            x0 = fnum(X(max(H0, pts[0]["hf"]))); x1 = fnum(X(min(H1, pts[-1]["hf"])))
            s.append(f'<polyline points="{x0},{fnum(cy+cellH)} {poly} {x1},'
                     f'{fnum(cy+cellH)}" fill="{color}" fill-opacity="0.12" stroke="none"/>')
            s.append(f'<polyline points="{poly}" fill="none" stroke="{color}" '
                     f'stroke-width="1.6" stroke-linejoin="round"/>')
        pk = max((p["pct"] for p in pts), default=0)
        s.append(text(cx + 4, cy + 12, f"{dd.day:02d}.{dd.month:02d}", 9.5, C["ink2"]))
        s.append(text(cx + cellW - 4, cy + 12, f"{pk:.0f}%", 9.5, C["ink3"], "end"))
    s.append("</svg>")
    return "".join(s)


# --------------------------------------------------------------------- main

def main():
    rows = load()
    CHARTS.mkdir(exist_ok=True)
    blocks = []
    for slug, uid, name, color in POOLS:
        samples = [r for r in rows if r["uid"] == uid]
        if not samples:
            continue
        cap = statistics.mode([s["cap"] for s in samples])
        peak = max(s["pct"] for s in samples)
        prof = average_profile(samples)
        ymax = nice_ymax(max([peak] + [p["avg"] + p["sd"] for p in prof]))
        ndays = len({s["date"] for s in samples})
        (CHARTS / f"{slug}_average.svg").write_text(
            render_average(name, color, prof, cap, ndays, ymax), encoding="utf-8")
        days_svg = render_days(name, color, samples, ymax)
        if days_svg:
            (CHARTS / f"{slug}_days.svg").write_text(days_svg, encoding="utf-8")
        blocks.append(
            f"### {name}\n\n"
            f"**Average day** — mean occupancy by hour with a ±1 s.d. band "
            f"(open hours only, so closed hours aren't averaged in).\n\n"
            f"![{name} average day](charts/{slug}_average.svg)\n\n"
            f"**Each day** — one panel per day, laid out Mon–Sun, to inspect a "
            f"single day.\n\n"
            f"![{name} each day](charts/{slug}_days.svg)\n")
    section = (f"{MARK_A}\n\n## Occupancy charts\n\n"
               f"Auto-generated from `data/occupancy.csv` by `plots.py`, which runs "
               f"on every sample — so these refresh whenever new data lands. Times "
               f"are Europe/Zürich; occupancy is the headcount as a % of each pool's "
               f"capacity (a soft cap, so a reading can top 100%).\n\n"
               + "\n".join(blocks) + f"\n{MARK_B}")
    # splice idempotently into README
    text_md = README.read_text(encoding="utf-8") if README.exists() else "# pool-occupancy\n"
    if MARK_A in text_md and MARK_B in text_md:
        pre = text_md.split(MARK_A)[0]
        post = text_md.split(MARK_B)[1]
        new = pre.rstrip() + "\n\n" + section + post
    else:
        new = text_md.rstrip() + "\n\n" + section + "\n"
    if new != text_md:
        README.write_text(new, encoding="utf-8")
    print(f"charts: {len(blocks)} pool(s) rendered into {CHARTS}")


if __name__ == "__main__":
    main()
