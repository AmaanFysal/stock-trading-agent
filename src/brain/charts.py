"""Static charts for the PDF (matplotlib, PNG at 200 dpi, light surface).

Colors follow the dataviz reference palette: status green/red only where the color
means target/stop (always with a label or legend), one sequential blue ramp for the
replay bands, categorical slots for identity, hairline gray chrome, one y-axis per panel.
"""

from __future__ import annotations

from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.ticker  # noqa: E402
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.patches import Rectangle  # noqa: E402

# palette (references/palette.md, light mode)
INK = "#191919"
INK2 = "#666666"
GRID = "#e7e7e7"
AXIS = "#c2c2c2"
SURFACE = "#ffffff"
GOOD = "#0aac23"       # status good: target
CRIT = "#dc3c3d"       # status critical: stop
NEUTRAL = "#9c9c9c"    # neither / no signal
BLUE = {100: "#cce3fd", 200: "#9dc8f7", 300: "#6aabf1", 450: "#257de0", 600: "#1757ac"}
SLOT1, SLOT2 = "#257de0", "#f47230"

WIDTH = 7.5  # inches: US Letter minus margins
DPI = 200


def _style() -> None:
    plt.rcParams.update({
        "font.family": "sans-serif",
        "font.sans-serif": ["Helvetica Neue", "Helvetica", "Arial", "DejaVu Sans"],
        "font.size": 8,
        "axes.edgecolor": AXIS, "axes.linewidth": 0.6, "axes.labelcolor": INK2,
        "axes.titlesize": 9, "axes.titleweight": "bold", "axes.titlecolor": INK, "axes.titlelocation": "left",
        "axes.grid": True, "grid.color": GRID, "grid.linewidth": 0.5, "grid.linestyle": "-",
        "axes.spines.top": False, "axes.spines.right": False, "axes.axisbelow": True,
        "xtick.color": INK2, "ytick.color": INK2, "xtick.major.size": 0, "ytick.major.size": 0,
        "legend.frameon": False, "legend.fontsize": 7,
        "figure.facecolor": SURFACE, "axes.facecolor": SURFACE, "savefig.facecolor": SURFACE,
    })


_style()


def _save(fig, out: Path) -> Path:
    out.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out, dpi=DPI, bbox_inches="tight", pad_inches=0.05)
    plt.close(fig)
    return out


def _level(ax, y: float, label: str, color: str, x_text: float, va: str = "bottom") -> None:
    ax.axhline(y, color=color, linewidth=1, zorder=3)
    ax.annotate("%s %.2f" % (label, y), xy=(x_text, y), xycoords=("axes fraction", "data"),
                xytext=(-2, 2 if va == "bottom" else -2), textcoords="offset points",
                ha="right", va=va, fontsize=7, color=INK)


def _time_ticks(ax, times: list[str], every: int = 6) -> None:
    idx = list(range(0, len(times), every))
    ax.set_xticks(idx)
    ax.set_xticklabels([_ampm(times[i]) for i in idx])


def _ampm(hhmm: str) -> str:
    h, m = int(hhmm[:2]), hhmm[3:5]
    return "%d:%s" % (h - 12 if h > 12 else h, m)


# ---------------------------------------------------------------- intraday

def intraday(bars: dict, entry: dict | None, plan: dict | None, out: Path) -> Path:
    """Today's 5-minute candles with the opening range, the breakout bar and the plan levels."""
    bs = bars["bars"]
    times = [b["t"][11:16] for b in bs]
    fig, (ax, axv) = plt.subplots(2, 1, figsize=(WIDTH, 3.6), sharex=True,
                                  gridspec_kw={"height_ratios": [4, 1], "hspace": 0.06})
    orr = (entry or {}).get("opening_range") or (plan or {}).get("opening_range")
    if orr:
        n_or = (orr.get("minutes") or 15) // 5
        ax.add_patch(Rectangle((-0.5, orr["low"]), n_or, orr["high"] - orr["low"],
                               facecolor=BLUE[100], edgecolor="none", zorder=0))
        ax.axhline(orr["high"], color=BLUE[300], linewidth=0.8, zorder=1)
        ax.axhline(orr["low"], color=BLUE[300], linewidth=0.8, zorder=1)
        ax.annotate("opening range %.2f to %.2f" % (orr["low"], orr["high"]), xy=(-0.3, orr["high"]),
                    xytext=(0, 3), textcoords="offset points", fontsize=7, color=INK2)
    for i, b in enumerate(bs):
        up = b["c"] >= b["o"]
        col = GOOD if up else CRIT
        ax.vlines(i, b["l"], b["h"], color=col, linewidth=0.7, zorder=2)
        lo, hi = sorted((b["o"], b["c"]))
        ax.add_patch(Rectangle((i - 0.32, lo), 0.64, max(hi - lo, 1e-6), facecolor=col, edgecolor="none", zorder=2))
        axv.bar(i, b["v"], width=0.64, color=NEUTRAL, linewidth=0)
    # entry.json (written) is flat; `entry.py check --json` nests it under "trigger"
    trig = (entry or {}).get("trigger") or entry or {}
    if trig.get("bar_start") in times:
        i = times.index(trig["bar_start"])
        ax.plot(i, bs[i]["c"], marker="o", markersize=6, color=INK, markeredgecolor=SURFACE,
                markeredgewidth=1.5, zorder=5)
        ax.annotate("breakout close %s" % trig.get("time", ""), xy=(i, bs[i]["c"]), xytext=(-8, 10),
                    textcoords="offset points", ha="right", fontsize=7, color=INK,
                    bbox={"boxstyle": "square,pad=0.15", "facecolor": SURFACE, "edgecolor": "none"})
    if plan:
        _level(ax, plan["target"], "target", GOOD, 1.0)
        _level(ax, plan["entry"], "entry", INK, 1.0)
        _level(ax, plan["stop"], "stop", CRIT, 1.0, va="top")
    if bars.get("prev_close"):
        ax.axhline(bars["prev_close"], color=AXIS, linewidth=0.8, zorder=1)
        ax.annotate("prev close %.2f" % bars["prev_close"], xy=(0.0, bars["prev_close"]),
                    xycoords=("axes fraction", "data"), xytext=(2, -2), textcoords="offset points",
                    va="top", fontsize=7, color=INK2)  # below the line: the range label sits above its high
    ax.set_xlim(-1, 78)  # the whole session, 9:30 to 4:00
    ax.set_title("%s today, 5-minute bars (Yahoo, %s)" % (bars["symbol"], bars.get("fetched_at", "")))
    ax.set_ylabel("price")
    axv.set_ylabel("volume")
    axv.yaxis.set_major_formatter(matplotlib.ticker.FuncFormatter(lambda v, _: "%.0fk" % (v / 1e3) if v < 1e6 else "%.1fM" % (v / 1e6)))
    axv.grid(False)
    if times:
        _time_ticks(axv, times)
    return _save(fig, out)


# ---------------------------------------------------------------- time machine

def fan(tm: dict, out: Path) -> Path:
    """Replay percentile bands to the flat-by time, a few sample paths, stop and target."""
    mc, plan = tm["mc"], tm["plan"]
    bands, times = mc["bands"], mc["band_times"]
    x = list(range(len(bands)))
    p5, p25, p50, p75, p95 = (list(col) for col in zip(*bands))
    fig, ax = plt.subplots(figsize=(WIDTH, 3.0))
    for path in mc.get("sample_paths", [])[:40]:
        ax.plot(range(len(path)), path, color=NEUTRAL, linewidth=0.4, alpha=0.35, zorder=1)
    ax.fill_between(x, p5, p95, color=BLUE[100], linewidth=0, zorder=2, label="5th to 95th percentile")
    ax.fill_between(x, p25, p75, color=BLUE[300], linewidth=0, zorder=3, label="25th to 75th percentile")
    ax.plot(x, p50, color=BLUE[600], linewidth=2, zorder=4, label="median")
    _level(ax, plan["target"], "target", GOOD, 1.0)
    _level(ax, plan["stop"], "stop", CRIT, 1.0, va="top")
    ax.plot(0, plan["entry"], marker="o", markersize=6, color=INK, markeredgecolor=SURFACE,
            markeredgewidth=1.5, zorder=5)
    ax.annotate("entry %.2f" % plan["entry"], xy=(0, plan["entry"]), xytext=(6, 4),
                textcoords="offset points", fontsize=7, color=INK)
    _time_ticks(ax, times)
    ax.set_xlim(-0.5, len(x) - 0.5)
    ax.set_ylabel("price")
    ax.set_title("%s replays to %s ET: %s simulated sessions (seed %s)"
                 % (plan["symbol"], _ampm(mc.get("until") or times[-1]), "{:,}".format(mc["replays"]), mc["seed"]))
    ax.legend(loc="upper left", ncol=3)
    return _save(fig, out)


def outcomes(tm: dict, out: Path) -> Path:
    """One stacked bar: target first, stop first, neither. Labels on every segment that fits."""
    mc = tm["mc"]
    parts = [("target first", mc["p_target"], GOOD), ("stop first", mc["p_stop"], CRIT),
             ("neither by %s" % _ampm(mc.get("until") or "16:00"), mc["p_neither"], NEUTRAL)]
    fig, ax = plt.subplots(figsize=(WIDTH, 0.6))
    left = 0.0
    for label, p, col in parts:
        ax.barh(0, p, left=left, height=0.6, color=col, edgecolor=SURFACE, linewidth=2)
        if p >= 0.09:
            ax.text(left + p / 2, 0, "%s %.1f%%" % (label, p * 100), ha="center", va="center",
                    fontsize=7.5, color="#ffffff" if col != NEUTRAL else INK)
        left += p
    ax.set_xlim(0, 1)
    ax.set_yticks([])
    ax.xaxis.set_major_formatter(matplotlib.ticker.PercentFormatter(1.0))
    ax.grid(False)
    ax.spines["left"].set_visible(False)
    ax.set_title("Outcome of %s replays (green: %.1f%% ended at the target or above the entry)"
                 % ("{:,}".format(mc["replays"]), mc["p_green"] * 100))
    return _save(fig, out)


def histogram(tm: dict, out: Path) -> Path:
    """Where the price sat at the flat-by time across the replays."""
    mc, plan = tm["mc"], tm["plan"]
    h = mc["hist"]
    n = len(h["bins"])
    w = (h["hi"] - h["lo"]) / n
    xs = [h["lo"] + w * (i + 0.5) for i in range(n)]
    fig, ax = plt.subplots(figsize=(WIDTH / 2 - 0.1, 2.4))
    ax.bar(xs, h["bins"], width=w * 0.9, color=SLOT1, linewidth=0)
    for k, (y, label, col) in enumerate(((plan["stop"], "stop", CRIT), (plan["entry"], "entry", INK),
                                         (plan["target"], "target", GOOD))):
        ax.axvline(y, color=col, linewidth=1)
        ax.annotate(label, xy=(y, 1.0), xycoords=("data", "axes fraction"), xytext=(2, -8 - 9 * (k == 1)),
                    textcoords="offset points", fontsize=7, color=INK)
    ax.set_title("Price at %s ET (median %.2f)" % (_ampm(mc.get("until") or "16:00"), mc["median_close"]))
    ax.set_xlabel("price")
    ax.set_ylabel("replays")
    return _save(fig, out)


def history(tm: dict, out: Path) -> Path:
    """R of each real past trigger of the same rule, by date."""
    hist = tm["history"]
    trades = hist.get("trades") or []
    fig, ax = plt.subplots(figsize=(WIDTH / 2 - 0.1, 2.4))
    colors = {"target": GOOD, "stop": CRIT}
    if trades:
        ax.bar(range(len(trades)), [t["R"] for t in trades], width=0.7, linewidth=0,
               color=[colors.get(t["outcome"], NEUTRAL) for t in trades])
        ax.axhline(0, color=AXIS, linewidth=0.8)
        if hist.get("avg_R") is not None:
            ax.axhline(hist["avg_R"], color=INK, linewidth=1)
        idx = list(range(0, len(trades), max(1, len(trades) // 5)))
        ax.set_xticks(idx)
        ax.set_xticklabels([trades[i]["date"][5:] for i in idx])
        handles = [Rectangle((0, 0), 1, 1, color=c) for c in (GOOD, CRIT, NEUTRAL)]
        handles.append(plt.Line2D([], [], color=INK, linewidth=1))
        ax.legend(handles, ["target", "stop", "neither", "average"], loc="upper center", ncol=4,
                  bbox_to_anchor=(0.5, -0.12), handlelength=1.2, columnspacing=1.0)
    else:
        ax.text(0.5, 0.5, "The rule never fired in the pool", ha="center", va="center", transform=ax.transAxes)
    ax.set_ylabel("R")
    avg = hist.get("avg_R")
    ax.set_title("History: fired %d of %d sessions, avg %s"
                 % (hist.get("triggered", 0), hist.get("sessions", 0), "n/a" if avg is None else "%+.2fR" % avg))
    return _save(fig, out)


# ---------------------------------------------------------------- summary

def summary_r(rows: list[dict], out: Path) -> Path:
    """Per ticker: average R of all replays (dot) and of the real past trades with a
    2-standard-error range (bar), around zero. Average R counts every replay, so it has
    none of the stop-side tilt of "target first among replays that hit a side"."""
    rows = list(reversed(rows))  # first ticker on top
    fig, ax = plt.subplots(figsize=(WIDTH, 0.45 * len(rows) + 0.9))
    ys = list(range(len(rows)))
    ax.axvline(0, color=INK2, linewidth=0.8, zorder=1)
    for y, r in zip(ys, rows):
        h, se = r.get("hist_avg_R"), r.get("hist_se")
        if h is not None:
            lo, hi = (h - 2 * se, h + 2 * se) if se else (h, h)
            ax.hlines(y - 0.12, lo, hi, color=SLOT2, linewidth=2.2, alpha=0.55, zorder=2)
            ax.plot(h, y - 0.12, marker="|", markersize=9, color=SLOT2, zorder=3)
        if r.get("avg_R") is not None:
            ax.plot(r["avg_R"], y + 0.12, marker="o", markersize=6, color=SLOT1, markeredgecolor=SURFACE, zorder=4)
            ax.annotate("%+.2f" % r["avg_R"], xy=(r["avg_R"], y + 0.12), xytext=(6, 0), textcoords="offset points",
                        va="center", fontsize=7, color=INK)
    ax.plot([], [], marker="o", linestyle="none", color=SLOT1, label="replays: average R")
    ax.plot([], [], color=SLOT2, linewidth=2.2, alpha=0.55, label="history: average R, 2 standard errors")
    ax.set_yticks(ys)
    ax.set_yticklabels([r["symbol"] for r in rows])
    ax.set_ylim(-0.6, len(rows) - 0.4)
    span = max([0.5] + [abs(r.get("avg_R") or 0) + 0.1 for r in rows]
               + [abs(r["hist_avg_R"]) + 2 * (r.get("hist_se") or 0) + 0.05 for r in rows if r.get("hist_avg_R") is not None])
    ax.set_xlim(-span, span)  # symmetric, so neither side looks bigger
    ax.set_xlabel("R (multiples of the plan's risk)")
    ax.grid(axis="y", visible=False)
    ax.legend(loc="lower right", bbox_to_anchor=(1.0, 1.0), ncol=2)
    ax.set_title("Average R by ticker")
    return _save(fig, out)


# ---------------------------------------------------------------- daily mode

def _rsi(closes: list[float], n: int = 14) -> list[float | None]:
    out: list[float | None] = [None] * len(closes)
    if len(closes) <= n:
        return out
    gains = [max(closes[i] - closes[i - 1], 0) for i in range(1, len(closes))]
    losses = [max(closes[i - 1] - closes[i], 0) for i in range(1, len(closes))]
    ag, al = sum(gains[:n]) / n, sum(losses[:n]) / n
    for i in range(n, len(closes)):
        if i > n:
            ag = (ag * (n - 1) + gains[i - 1]) / n
            al = (al * (n - 1) + losses[i - 1]) / n
        out[i] = 100.0 if al == 0 else 100 - 100 / (1 + ag / al)
    return out


def daily(bars: dict, setups: list[str], out: Path, days: int = 63) -> Path:
    """About 3 months of daily closes with the 20-day average and 20-day closing high, RSI 14 below."""
    bs = bars["bars"]
    closes = [b["c"] for b in bs]
    ma = [None if i < 19 else sum(closes[i - 19:i + 1]) / 20 for i in range(len(closes))]
    hi20 = [None if i < 20 else max(closes[i - 20:i]) for i in range(len(closes))]
    rsi = _rsi(closes)
    s = max(0, len(bs) - days)
    x = list(range(len(bs) - s))
    fig, (ax, ar) = plt.subplots(2, 1, figsize=(WIDTH, 3.4), sharex=True,
                                 gridspec_kw={"height_ratios": [3, 1], "hspace": 0.08})
    ax.plot(x, closes[s:], color=SLOT1, linewidth=2, label="close")
    ax.plot(x, ma[s:], color=SLOT2, linewidth=1.2, label="20-day average")
    ax.step(x, hi20[s:], where="mid", color=NEUTRAL, linewidth=1, label="prior 20-day closing high")
    ax.annotate("%.2f" % closes[-1], xy=(x[-1], closes[-1]), xytext=(4, 0), textcoords="offset points",
                va="center", fontsize=7, color=INK)
    ax.set_ylabel("price")
    ax.set_title("%s, daily closes (Yahoo)%s" % (bars["symbol"], "  |  matched: " + ", ".join(setups) if setups else ""))
    ar.plot(x, rsi[s:], color=SLOT1, linewidth=1.2)
    for lvl in (30, 70):
        ar.axhline(lvl, color=AXIS, linewidth=0.8)
    ar.set_ylim(0, 100)
    ar.set_yticks([30, 70])
    ar.set_ylabel("RSI 14")
    idx = list(range(0, len(x), 10))
    ar.set_xticks(idx)
    ar.set_xticklabels([bs[s + i]["t"][5:] for i in idx])
    h, labels = ax.get_legend_handles_labels()
    fig.legend(h, labels, loc="upper center", bbox_to_anchor=(0.5, 0.02), ncol=3)
    return _save(fig, out)
