#!/usr/bin/env python3
"""Render occupancy charts for the README, straight from data/occupancy.csv.

Standard library only (same constraint as collect.py). For the two headline
pools (Hallenbad City, Hallenbad Bläsi) it writes eight equal-size SVG cards
into charts/:

  <pool>_average.svg        the average day across all sampled days
  <pool>_{mon..sun}.svg     the average for that weekday

Each card shows, by hour:
  - the mean occupancy (one value per day first, then averaged over days);
  - a ±1 s.d. band measuring spread ACROSS days (for a weekday card, across
    past same-weekdays — so it needs ≥2 of that weekday before a band appears);
  - a bottom strip of bars = how many days back each hour (the sample points).

An hour counts only where the pool is actually OPEN (≥2 people on ≥half the
sampled days of that type), so closed hours are never averaged in. All eight
cards share size, axes and scales, so they read against each other.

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
# weekday: (file code, full name) in Mon..Sun order (datetime.weekday() index)
WEEKDAYS = [("mon", "Monday"), ("tue", "Tuesday"), ("wed", "Wednesday"),
            ("thu", "Thursday"), ("fri", "Friday"), ("sat", "Saturday"),
            ("sun", "Sunday")]
MIN_OPEN_PEOPLE = 2   # a lone single swimmer doesn't make an hour "open"

# chart ink (single light theme; renders on GitHub light & dark as a white card)
C = dict(card="#ffffff", edge="#e4e9ef", ink="#1b1f24", ink2="#5c6672",
         ink3="#8a94a2", grid="#eaeef3", base="#c3cad3")


def esc(s):
    return str(s).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def fnum(x):
    return f"{x:.2f}".rstrip("0").rstrip(".")


def daterange(a, b):
    """'25 Nov – 2 Dec 2026', collapsing a shared month/year on the left end."""
    if a.date() == b.date():
        return f"{a.day} {a:%b %Y}"
    left = f"{a.day}"
    if (a.month, a.year) != (b.month, b.year):
        left += f" {a:%b}"
    if a.year != b.year:
        left += f" {a:%Y}"
    return f"{left} – {b.day} {b:%b %Y}"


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
                         "wd": dt.weekday(), "wend": dt.weekday() >= 5,
                         "ppl": ppl, "cap": cap, "pct": ppl / cap * 100.0})
    return rows


def average_profile(samples):
    """Mean + s.d. of % by hour, spread measured ACROSS days.

    Each day is collapsed to its own hourly mean first; then for every hour the
    mean and population s.d. are taken over those per-day values. So the band is
    day-to-day variation (for a weekday card, variation across same-weekdays),
    not within-hour wobble, and `n` is the number of days behind each hour.

    An hour counts only where the pool is open: at least MIN_OPEN_PEOPLE people
    on at least half the sampled days of that type (weekday vs weekend).
    """
    perdaytype = defaultdict(lambda: defaultdict(int))   # (wend,h) -> date -> max ppl
    for s in samples:
        k = (s["wend"], s["h"])
        perdaytype[k][s["date"]] = max(perdaytype[k][s["date"]], s["ppl"])
    open_set = set()
    for key, daymap in perdaytype.items():
        active = sum(1 for mx in daymap.values() if mx >= MIN_OPEN_PEOPLE)
        if daymap and active / len(daymap) >= 0.5:
            open_set.add(key)
    byday = defaultdict(lambda: defaultdict(list))        # date -> h -> [pct]
    for s in samples:
        if (s["wend"], s["h"]) in open_set:
            byday[s["date"]][s["h"]].append(s["pct"])
    prof = []
    for h in range(24):
        day_means = [statistics.mean(byday[d][h]) for d in byday if h in byday[d]]
        if day_means:
            prof.append({"h": h, "avg": statistics.mean(day_means),
                         "sd": statistics.pstdev(day_means) if len(day_means) > 1 else 0.0,
                         "n": len(day_means)})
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


def render_card(name, color, prof, cap, ymax, h0, h1, nmax, suffix, meta, empty=False):
    """One occupancy card (760x320). Main plot = mean + cross-day ±1 s.d. band;
    bottom strip = bars for how many days back each hour. All cards share size,
    hour range h0..h1, y-scale ymax and day-count scale nmax, so they align."""
    W, H = 760, 320
    l, r = 44, 16
    PT, PB = 58, 246          # main plot top / bottom
    CLB, laneH = 288, 15      # count-lane baseline y, and max bar height
    pw = W - l - r
    X = lambda h: l + (pw * (h - h0) / (h1 - h0) if h1 > h0 else 0)
    Y = lambda v: PT + (PB - PT) * (1 - min(v, ymax) / ymax)
    s = [svg_open(W, H)]
    s.append(text(l, 26, f"{name} — {suffix}", 15, weight="700"))
    s.append(text(l, 44, meta, 11.5, C["ink2"]))
    # y gridlines
    for g in [v for v in (0, 25, 50, 75, 100, 125, 150, 175, 200) if v <= ymax]:
        y = Y(g)
        dash = ' stroke-dasharray="4 4"' if g == 100 else ''
        s.append(f'<line x1="{l}" y1="{fnum(y)}" x2="{W-r}" y2="{fnum(y)}" '
                 f'stroke="{C["base"] if g==100 else C["grid"]}"{dash}/>')
        s.append(text(l - 7, y + 3.5, str(g), 10.5, C["ink3"], "end"))
    if ymax >= 100:
        s.append(text(W - r, Y(100) - 4, f"full · {cap}", 10, C["ink3"], "end"))
    # x labels (shared by the plot and the count strip below)
    for h in range(int(h0), int(h1) + 1):
        if h % 3 == 0:
            s.append(text(X(h), 304, f"{h:02d}", 10.5, C["ink3"], "middle"))
    s.append(text(l, 316, "hour of day →", 10, C["ink3"]))
    pts = [p for p in prof if h0 <= p["h"] <= h1]
    if empty or not pts:
        s.append(text((l + W - r) / 2, PT + (PB - PT) / 2 + 4, "no data yet", 13,
                      C["ink3"], "middle"))
        s.append("</svg>")
        return "".join(s)
    # s.d. band (cross-day; invisible where only one day → sd 0)
    up = " ".join(f"{fnum(X(p['h']))},{fnum(Y(p['avg']+p['sd']))}" for p in pts)
    dn = " ".join(f"{fnum(X(p['h']))},{fnum(Y(max(0,p['avg']-p['sd'])))}"
                  for p in reversed(pts))
    s.append(f'<polygon points="{up} {dn}" fill="{color}" fill-opacity="0.14"/>')
    # mean line + dots
    line = " ".join(f"{fnum(X(p['h']))},{fnum(Y(p['avg']))}" for p in pts)
    s.append(f'<polyline points="{line}" fill="none" stroke="{color}" '
             f'stroke-width="2.4" stroke-linejoin="round" stroke-linecap="round"/>')
    for p in pts:
        s.append(f'<circle cx="{fnum(X(p["h"]))}" cy="{fnum(Y(p["avg"]))}" r="2.6" '
                 f'fill="{color}"/>')
    # count strip: bars = number of days behind each hour (the sample points)
    s.append(text(W - r, CLB - laneH - 3, "days sampled / hour", 9, C["ink3"], "end"))
    s.append(f'<line x1="{l}" y1="{fnum(CLB)}" x2="{W-r}" y2="{fnum(CLB)}" '
             f'stroke="{C["grid"]}"/>')
    s.append(text(l - 7, CLB + 2, "0", 9, C["ink3"], "end"))
    if nmax > 0:
        s.append(text(l - 7, CLB - laneH + 2, str(nmax), 9, C["ink3"], "end"))
    for p in pts:
        bh = (p["n"] / nmax) * laneH if nmax > 0 else 0
        if p["n"] > 0:
            bh = max(bh, 2.5)
        s.append(f'<rect x="{fnum(X(p["h"]) - 3)}" y="{fnum(CLB - bh)}" width="6" '
                 f'height="{fnum(bh)}" rx="1" fill="{color}" fill-opacity="0.4"/>')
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
        overall = average_profile(samples)
        wprof = {}                                   # code -> (prof, #days, full)
        for i, (code, full) in enumerate(WEEKDAYS):
            wsamp = [s for s in samples if s["wd"] == i]
            wprof[code] = (average_profile(wsamp),
                           len({s["date"] for s in wsamp}), full)
        # shared scales across all eight cards of this pool
        allprofs = [overall] + [pr for pr, _, _ in wprof.values()]
        tops = [p["avg"] + p["sd"] for pr in allprofs for p in pr]
        ymax = nice_ymax(max([peak] + tops))
        nmax = max((p["n"] for pr in allprofs for p in pr), default=1)
        hrs = [p["h"] for p in overall] or \
              [p["h"] for pr, _, _ in wprof.values() for p in pr]
        h0, h1 = (min(hrs), max(hrs)) if hrs else (6, 21)
        ndays = len({s["date"] for s in samples})

        # average day
        (CHARTS / f"{slug}_average.svg").write_text(
            render_card(name, color, overall, cap, ymax, h0, h1, nmax,
                        "average day",
                        f"mean ± 1 s.d. across {ndays} sampled days, by hour · "
                        f"open hours only"), encoding="utf-8")
        # one card per weekday
        for code, full in WEEKDAYS:
            prof, n, _ = wprof[code]
            if n == 0 or not prof:
                svg = render_card(name, color, [], cap, ymax, h0, h1, nmax,
                                  f"average {full}", f"no {full} sampled yet",
                                  empty=True)
            elif n == 1:
                svg = render_card(name, color, prof, cap, ymax, h0, h1, nmax,
                                  f"average {full}",
                                  f"mean across 1 {full} so far · a ±s.d. band "
                                  f"appears once ≥2 · open hours only")
            else:
                svg = render_card(name, color, prof, cap, ymax, h0, h1, nmax,
                                  f"average {full}",
                                  f"mean ± 1 s.d. across {n} {full}s, by hour · "
                                  f"open hours only")
            (CHARTS / f"{slug}_{code}.svg").write_text(svg, encoding="utf-8")

        # README: average day first, then Mon..Sun, each full-size and equal
        imgs = [f"![{name} — average day](charts/{slug}_average.svg)"]
        imgs += [f"![{name} — average {full}](charts/{slug}_{code}.svg)"
                 for code, full in WEEKDAYS]
        blocks.append(
            f"### {name}\n\n"
            f"**Average day**, then the **average for each weekday** — mean "
            f"occupancy by hour, with a ±1 s.d. band for how much days *of that "
            f"kind* differ and a bottom strip showing how many days back each "
            f"hour. Weekday bands fill in once there are ≥2 of that weekday.\n\n"
            + "\n\n".join(imgs) + "\n")

    # data freshness line, straight from the timestamps (stays deterministic)
    stamps = [r["dt"] for r in rows if r["uid"] in {u for _, u, _, _ in POOLS}]
    if stamps:
        tmin, tmax = min(stamps), max(stamps)
        intro = (f"**Data:** sampled {daterange(tmin, tmax)} · latest reading "
                 f"{tmax.day} {tmax:%b %Y}, {tmax:%H:%M} (Europe/Zürich).\n\n")
    else:
        intro = ""
    section = (f"{MARK_A}\n\n## Occupancy charts\n\n" + intro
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
    print(f"charts: {len(blocks)} pool(s) × (1 average + 7 weekdays) into {CHARTS}")


if __name__ == "__main__":
    main()
