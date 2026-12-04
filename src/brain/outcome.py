"""What the plan actually did today, from the 5-minute bars saved with the run.

The time machine replays the trade from its entry time. When a run starts later
(say a breakout at 11:30 AM, a run at 3:20 PM), today's bars after the entry already
show part or all of the answer. `actual(plan, bars)` reads it off those bars:

    stop      a bar's low reached the stop (filled at the open if the bar opened below it)
    target    a bar's high reached the target (filled at the open if it opened above it)
    both      one bar reached both; 5-minute bars cannot say which came first
    flat_by   neither by the plan's flat-by time, marked at the last bar's close
    open      neither yet, and flat-by has not come: marked at the last saved bar's close

R is in units of the plan's risk per share, like the time machine's. Offline and pure.
"""

from __future__ import annotations

from datetime import datetime


def _hhmm(text: str) -> str | None:
    """'11:30 AM' or '11:30' -> '11:30'."""
    text = (text or "").strip()
    for fmt in ("%I:%M %p", "%H:%M"):
        try:
            return datetime.strptime(text, fmt).strftime("%H:%M")
        except ValueError:
            pass
    return None


def ampm(hhmm: str) -> str:
    return datetime.strptime(hhmm, "%H:%M").strftime("%I:%M %p").lstrip("0")


def actual(plan: dict | None, bars: dict | None) -> dict | None:
    """None when there is nothing to read: no plan, no bars, or no completed bar after the entry."""
    if not plan or not bars or not bars.get("bars"):
        return None
    start, flat_by = _hhmm(plan.get("entry_time", "")), _hhmm(plan.get("flat_by", "")) or "15:55"
    day = plan.get("date") or ""
    if not start:
        return None
    entry, stop, target, risk = plan["entry"], plan["stop"], plan["target"], plan["risk_per_share"]
    after = [b for b in bars["bars"] if b["t"].startswith(day) and start <= b["t"][11:16] < flat_by]
    if not after:
        return None

    def done(status: str, bar: dict, price: float | None, how: str) -> dict:
        return {"status": status, "bar": bar["t"][11:16], "price": price,
                "R": None if price is None else round((price - entry) / risk, 2),
                "bars_seen": after.index(bar) + 1, "from": start, "how": how}

    for b in after:
        hit_stop, hit_target = b["l"] <= stop, b["h"] >= target
        if hit_stop and hit_target:
            return done("both", b, None, "the %s bar reached the stop (low %.2f) and the target (high %.2f); "
                        "5-minute bars cannot say which came first" % (ampm(b["t"][11:16]), b["l"], b["h"]))
        if hit_stop:
            gap = b["o"] < stop
            return done("stop", b, b["o"] if gap else stop, "the %s bar's low was %.2f%s" % (
                ampm(b["t"][11:16]), b["l"], ", and it opened at %.2f, below the stop" % b["o"] if gap else ""))
        if hit_target:
            gap = b["o"] > target
            return done("target", b, b["o"] if gap else target, "the %s bar's high was %.2f%s" % (
                ampm(b["t"][11:16]), b["h"], ", and it opened at %.2f, above the target" % b["o"] if gap else ""))

    last = after[-1]
    reached_flat_by = _plus5(last["t"][11:16]) >= flat_by
    return done("flat_by" if reached_flat_by else "open", last, last["c"],
                "neither the stop nor the target was reached; close of the %s bar %.2f"
                % (ampm(last["t"][11:16]), last["c"]))


def _plus5(hhmm: str) -> str:
    h, m = int(hhmm[:2]), int(hhmm[3:5]) + 5
    return "%02d:%02d" % (h + m // 60, m % 60)


def sentence(a: dict) -> str:
    """One plain line for the report and the news check."""
    after = "After the %s entry" % ampm(a["from"])
    r = "" if a["R"] is None else " (%sR)" % ("%+.2f" % a["R"]).replace("-0.00", "+0.00")
    if a["status"] == "stop":
        return "%s, the stop was hit at %.2f%s: %s." % (after, a["price"], r, a["how"])
    if a["status"] == "target":
        return "%s, the target was hit at %.2f%s: %s." % (after, a["price"], r, a["how"])
    if a["status"] == "both":
        return "%s, the stop and the target were both reached: %s." % (after, a["how"])
    if a["status"] == "flat_by":
        return "%s, %s; at flat-by that is %s." % (after, a["how"], r.strip(" ()") or "n/a")
    return "%s, %d bars so far: %s (%s so far)." % (after, a["bars_seen"], a["how"], r.strip(" ()"))


def short(a: dict | None) -> str:
    """A few words for the summary table."""
    if not a:
        return ""
    r = "" if a["R"] is None else " %s" % ("%+.2fR" % a["R"]).replace("-0.00", "+0.00")
    if a["status"] in ("stop", "target", "both"):
        return "%s %s%s" % (a["status"], ampm(a["bar"]), r)
    return ("flat-by" if a["status"] == "flat_by" else "open") + r
