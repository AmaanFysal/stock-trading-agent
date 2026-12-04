"""Pick the run mode from the NYSE clock (trader-alerts knows the holidays and early closes)."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from . import skills

ORB_FROM = "09:50"           # the scanner refuses an ORB scan before 9:50 AM
NO_ENTRIES_AFTER = "15:30"   # trader-entry's default


@dataclass
class Clock:
    now: str          # "2026-12-04 12:24" New York
    date: str
    open: bool
    reason: str
    closes: str | None
    mode: str         # "orb" or "daily"
    why: str


def hhmm(now: str) -> str:
    return now.split(" ")[1][:5]


def decide(info: dict) -> Clock:
    now = info["now_new_york"]
    t = hhmm(now)
    closes = info.get("closes")
    cutoff = min(NO_ENTRIES_AFTER, closes) if closes else NO_ENTRIES_AFTER
    if not info.get("open"):
        mode, why = "daily", "market closed (%s): daily setups from closes" % info.get("reason", "closed")
    elif t < ORB_FROM:
        mode, why = "daily", "before 9:50 AM ET: the opening range is not complete yet"
    elif t >= cutoff:
        mode, why = "daily", "after %s ET: no new entries today, daily setups instead" % cutoff
    else:
        mode, why = "orb", "regular session: opening-range breakouts so far today"
    return Clock(now=now, date=info["date"], open=bool(info.get("open")), reason=info.get("reason", ""),
                 closes=closes, mode=mode, why=why)


def read(cwd: Path) -> Clock:
    _, info = skills.run_json("alerts", ["clock"], cwd, timeout=30)
    return decide(info)
