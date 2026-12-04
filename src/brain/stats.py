"""Key numbers for a daily-mode page, from the run's saved bars. Offline and pure.

Every figure is a plain fact about past prices: changes, ranges, volume and averages.
None of it is a signal or a forecast.
"""

from __future__ import annotations

from . import charts


def _pct(a: float, b: float) -> float | None:
    return None if not b else (a / b - 1) * 100


def daily(bars: dict | None, closes: str | None = None) -> dict | None:
    """From ~6 months of daily bars. The last bar is today (or the latest session).
    `closes` is the day's close in New York, "HH:MM" (13:00 on an early close); default 16:00."""
    bs = (bars or {}).get("bars") or []
    if len(bs) < 22:
        return None
    last, prev = bs[-1], bs[-2]
    fetched = str((bars or {}).get("fetched_at") or "")
    today = fetched.startswith(last["t"])            # fetched on the last bar's day
    partial = today and fetched[11:16] < (closes or "16:00")   # session still open
    closes = [b["c"] for b in bs]
    ranges = [(b["h"] - b["l"]) / b["c"] * 100 for b in bs]
    avg20 = sum(closes[-21:-1]) / 20                   # the 20 sessions before the last
    vol20 = sum(b["v"] for b in bs[-21:-1]) / 20
    rng20 = sum(ranges[-21:-1]) / 20
    hi = max(bs, key=lambda b: b["h"])
    lo = min(bs, key=lambda b: b["l"])
    rsi = [r for r in charts._rsi(closes) if r is not None]
    five = [(_pct(closes[i], closes[i - 5]), bs[i]["t"]) for i in range(5, len(bs))]
    return {
        "date": last["t"], "close": last["c"], "partial": partial, "today": today, "fetched_at": fetched, "prev_close": prev["c"],
        "chg_1d": _pct(last["c"], prev["c"]),
        "chg_5d": _pct(last["c"], closes[-6]),
        "chg_20d": _pct(last["c"], closes[-21]),
        "chg_5d_before": _pct(prev["c"], closes[-7]),  # the five sessions up to yesterday
        "gap": _pct(last["o"], prev["c"]),
        "range_today": ranges[-1], "range_avg20": rng20,
        "vol_today": last["v"], "vol_avg20": vol20,
        "avg20": avg20, "vs_avg20": _pct(last["c"], avg20),
        "rsi14": rsi[-1] if rsi else None,
        "high": hi["h"], "high_date": hi["t"], "low": lo["l"], "low_date": lo["t"],
        "vs_high": _pct(last["c"], hi["h"]), "vs_low": _pct(last["c"], lo["l"]),
        "biggest_5d": max(five, key=lambda x: x[0]),
        "worst_5d": min(five, key=lambda x: x[0]),
        "first": bs[0]["t"], "sessions": len(bs),
    }


def rows(s: dict) -> list[list[str]]:
    """Label, value, what it is compared with."""
    def p(x): return "%+.1f%%" % x
    so_far = " so far" if s["partial"] else ""
    when = "today" if s.get("today", True) else "last session"   # a weekend or pre-market run
    return [
        ["Last price" if s["partial"] else "Close", "%.2f" % s["close"],
         ("at %s, session still open" % s["fetched_at"] if s["partial"] else "on %s" % s["date"])
         + "; %.2f the session before" % s["prev_close"]],
        ["Change, 1 day", p(s["chg_1d"]), "gap at the open %s" % p(s["gap"])],
        ["Change, 5 days", p(s["chg_5d"]), "%s in the 5 sessions up to the day before" % p(s["chg_5d_before"])],
        ["Change, 20 days", p(s["chg_20d"]), ""],
        ["Range %s%s" % (when, so_far), "%.1f%%" % s["range_today"], "%.1f%% average daily range, last 20 sessions" % s["range_avg20"]],
        ["Volume %s%s" % (when, so_far), "%.1fM" % (s["vol_today"] / 1e6),
         "%.1fM average, last 20 sessions (%.0f%%)" % (s["vol_avg20"] / 1e6, 100 * s["vol_today"] / s["vol_avg20"])],
        ["vs 20-day average", p(s["vs_avg20"]), "20-day average close %.2f" % s["avg20"]],
        ["RSI 14", "" if s["rsi14"] is None else "%.0f" % s["rsi14"], "above 70 or below 30 is stretched by the usual reading"],
        ["6-month high", "%.2f" % s["high"], "on %s; latest close is %s from it" % (s["high_date"], p(s["vs_high"]))],
        ["6-month low", "%.2f" % s["low"], "on %s; latest close is %s from it" % (s["low_date"], p(s["vs_low"]))],
        ["Biggest 5-day move", p(s["biggest_5d"][0]), "ending %s; worst was %s ending %s (%d sessions from %s)"
         % (s["biggest_5d"][1], p(s["worst_5d"][0]), s["worst_5d"][1], s["sessions"], s["first"])],
    ]
