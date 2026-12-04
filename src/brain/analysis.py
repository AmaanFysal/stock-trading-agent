"""The news check: Claude (via the /brain-report skill) reads a run's news and writes
analysis.json; the report shows it next to the brain's numbers.

`context(run_dir)` gives Claude one compact view of the run. `load(run_dir)` reads
analysis.json back, keeps only known fields, and lists what it dropped or flagged.
`strength(tm)` says how much a time machine result can carry.
"""

from __future__ import annotations

import json
import statistics
from pathlib import Path

from . import outcome, stats

VS_SIM = {
    "aligned": "News agrees with the simulation",
    "conflicts": "News conflicts with the simulation",
    "not_comparable": "News changes what the simulation can say",
    "unclear": "News is mixed or could not be read",
    "no_news": "No news found",
    "no_simulation": "No simulation to check against",   # no time machine for this ticker
}
NEEDS_A_READ_SOURCE = {"aligned", "conflicts"}

# Older time machine documents (no mc["no_edge"]) judge "target first among replays
# that hit a side" against 1 / (1 + R). Below this share of replays reaching a side,
# that verdict is pulled toward the stop even with no edge: with little time left the
# closer barrier (the stop) is reached more often. A driftless random walk shows it:
# 28% decided gives a 10% target share against a 33% break-even, with average R at 0.
# Newer documents compare with a no-edge run of the same plan and have no such tilt.
DECIDED_MIN = 0.80
# The news effect: per simulated number, which way the news points, against what the
# time machine shows. A direction, never a new number: there is no data to compute one.
NUMBERS = {"target_first": "Target first", "stop_first": "Stop first", "neither": "Neither by flat-by",
           "avg_R": "Average R"}
EFFECTS = {"higher": "higher than shown", "lower": "lower than shown", "no_effect": "no effect found",
           "cant_tell": "can't tell"}
CATALYST_TYPES = {"earnings", "guidance", "offering", "analyst", "deal", "legal", "regulatory", "people",
                  "halt", "macro", "sector", "product", "other"}


def _load(path: Path) -> dict | None:
    try:
        return json.loads(path.read_text())
    except (OSError, ValueError):
        return None


def resolve(run_dir: str | Path, root: Path = Path(".")) -> Path:
    """'latest' means the newest folder in runs/."""
    if str(run_dir) == "latest":
        base = root / "runs"
        runs = sorted(p for p in base.iterdir() if (p / "run.json").exists()) if base.is_dir() else []
        if not runs:
            raise FileNotFoundError("no runs yet: run `uv run brain run` first")
        return runs[-1].resolve()
    return Path(run_dir).resolve()


def strength(tm: dict) -> dict:
    """How much the time machine's numbers can carry, from timemachine.json.

    decided: share of replays that reached the target or the stop.
    verdict_tilted: True for an older document (no no-edge comparison) when decided is low
        enough that its verdict leans toward the stop by construction.
    hist_se: standard error of the history's average R (None under 2 trades).
    hist_within_noise: the history's average R is less than 2 standard errors from zero.
    """
    mc, h = tm.get("mc") or {}, tm.get("history") or {}
    decided = (mc.get("p_target") or 0) + (mc.get("p_stop") or 0)
    rs = [t["R"] for t in h.get("trades") or [] if t.get("R") is not None]
    se = statistics.stdev(rs) / len(rs) ** 0.5 if len(rs) >= 2 else None
    avg = h.get("avg_R")
    return {
        "decided": decided,
        "verdict_tilted": "no_edge" not in mc and decided < DECIDED_MIN,
        "no_edge_share": (mc.get("no_edge") or {}).get("share"),
        "avg_R": mc.get("avg_R"),
        "hist_n": len(rs),
        "hist_avg_R": avg,
        "hist_se": se,
        "hist_within_noise": avg is None or se is None or abs(avg) < 2 * se,
    }


def strength_notes(tm: dict) -> list[str]:
    """Plain sentences on how far to trust the verdict and the history."""
    st = strength(tm)
    until = "%s ET" % ((tm.get("mc") or {}).get("until") or "16:00")
    notes = []
    if st["verdict_tilted"]:
        notes.append(
            "Only %.0f%% of the replays reached the target or the stop by %s. At that rate the verdict's "
            "\"target first\" share sits below break-even even for a stock with no edge, because the stop is "
            "closer than the target. Average R over all replays (%s) does not have this tilt."
            % (100 * st["decided"], until, "n/a" if st["avg_R"] is None else "%+.3f" % st["avg_R"]))
    if st["hist_n"] == 0:
        notes.append("History: the rule never fired in the pool.")
    elif st["hist_se"] is not None:
        notes.append("History: average R %+.3f, give or take %.3f (1 standard error, %d trades)%s."
                     % (st["hist_avg_R"], st["hist_se"], st["hist_n"],
                        ": within noise of zero" if st["hist_within_noise"] else ""))
    return notes


def context(run_dir: Path) -> dict:
    """Everything Claude needs to check the news against the brain, per ticker."""
    run = _load(run_dir / "run.json") or {}
    news = _load(run_dir / "news.json") or {}
    moves = {m["ticker"]: m for m in news.get("moves", [])}
    cg = _load(run_dir / "congress.json")
    out = {"run_dir": str(run_dir), "started": run.get("started"), "mode": run.get("mode"),
           "news_checked": news.get("checked"), "news_notes": news.get("notes", []), "tickers": []}
    for t in run.get("tickers", []):
        sym = t["symbol"]
        tm = _load(run_dir / sym / "timemachine.json")
        plan = _load(run_dir / sym / "plan.json")
        items = [i for i in news.get("items", []) if sym in (i.get("touches") or [i.get("ticker")])]
        items.sort(key=lambda i: i.get("time", ""), reverse=True)
        rec = {
            "symbol": sym, "why_picked": t.get("why"), "scan_hit": t.get("hit"),
            "entry_status": t.get("entry_status"), "errors": t.get("errors", []),
            "move_today": moves.get(sym),
            "news": [{"time": i.get("time"), "kind": i.get("kind"), "source": i.get("source"),
                      "title": i.get("title"), "summary": (i.get("summary") or "")[:300],
                      "tags": i.get("tags", []), "important": i.get("important", False), "link": i.get("link")}
                     for i in items],
        }
        act = outcome.actual(plan, _load(run_dir / sym / "bars.json"))
        if act:
            rec["actual_so_far"] = {**act, "sentence": outcome.sentence(act)}
        daily = _load(run_dir / sym / "daily.json")
        st = stats.daily(daily, run.get("market_closes"))
        if st:
            rec["key_numbers"] = {r[0]: "%s (%s)" % (r[1], r[2]) if r[2] else r[1] for r in stats.rows(st)}
        if cg is not None:
            rec["congress_trades"] = {"window": "House PTRs filed %s to %s" % (cg["since"], cg["to"]),
                                      "unread_filings": len(cg["unread"]), "note": cg.get("note"),
                                      "trades": cg["trades"].get(sym, [])}
        sec = _load(run_dir / sym / "sec.json")
        if sec and (sec.get("result") or {}).get("rows"):
            res = sec["result"]
            rec["sec"] = {
                "entity": res.get("entity"), "cik": res.get("cik"), "ttm": res.get("ttm"),
                "quarters": [{k: r.get(k) for k in ("fiscal", "end", "revenue", "revenue_yoy", "gross_margin",
                                                     "operating_margin", "net_income", "eps_diluted", "form", "filed")}
                             for r in res["rows"]],
                "filings": sec.get("filings"), "changes": sec.get("changes"),
            }
        if plan:
            rec["plan"] = {k: plan.get(k) for k in ("entry", "entry_time", "stop", "target", "risk_per_share",
                                                    "target_r", "flat_by", "date")}
        if tm:
            mc, h = tm["mc"], tm["history"]
            rec["time_machine"] = {
                "verdict": tm.get("verdict"), "verdict_notes": tm.get("verdict_notes", []),
                "how_much_to_trust_it": strength_notes(tm),
                "avg_R_all_replays": mc.get("avg_R"),
                "p_target": mc["p_target"], "p_stop": mc["p_stop"], "p_neither": mc["p_neither"],
                "median_close": mc["median_close"], "p5_close": mc["p5_close"], "p95_close": mc["p95_close"],
                "pool": "%d full sessions, %s to %s" % (mc["pool_sessions"], mc["pool_from"], mc["pool_to"]),
                "history": "fired %d of %d sessions: %d target, %d stop, %d neither, avg R %s"
                           % (h["triggered"], h["sessions"], h["target"], h["stop"], h["close"],
                              "n/a" if h.get("avg_R") is None else "%+.2f" % h["avg_R"]),
            }
        out["tickers"].append(rec)
    return out


def load(run_dir: Path) -> tuple[dict | None, list[str]]:
    """analysis.json, normalized. Unknown or malformed fields are dropped and listed."""
    raw = _load(run_dir / "analysis.json")
    if raw is None:
        return None, []
    problems: list[str] = []
    out = {"written_by": str(raw.get("written_by") or "Claude"), "written_at": str(raw.get("written_at") or ""),
           "overview": str(raw.get("overview") or ""), "tickers": {}}
    for sym, a in (raw.get("tickers") or {}).items():
        if not isinstance(a, dict):
            problems.append("dropped %s: not an object" % sym)
            continue
        vs = a.get("vs_simulation")
        if vs not in VS_SIM:
            problems.append("dropped %s: vs_simulation %r is not one of %s" % (sym, vs, ", ".join(VS_SIM)))
            vs = None
        cats = []
        for c in a.get("catalysts") or []:
            if isinstance(c, dict) and c.get("what"):
                typ = c.get("type") if c.get("type") in CATALYST_TYPES else "other"
                cats.append({"type": typ, "what": str(c["what"]), "when": str(c.get("when") or ""),
                             "inside_trade": bool(c.get("inside_trade")), "source": str(c.get("source") or "")})
        srcs = [{"title": str(s.get("title") or s.get("url")), "url": str(s.get("url") or ""), "read": bool(s.get("read"))}
                for s in a.get("sources") or [] if isinstance(s, dict) and (s.get("url") or s.get("title"))]
        unverified = vs in NEEDS_A_READ_SOURCE and not any(s["read"] for s in srcs)
        effects = _effects(sym, a.get("news_effect"), srcs, problems)
        if unverified:
            problems.append("%s: %r rests on headlines only (no source read)" % (sym, vs))
        out["tickers"][sym.upper()] = {
            "summary": str(a.get("summary") or ""), "driver": str(a.get("driver") or ""),
            "vs_simulation": vs, "vs_simulation_why": str(a.get("vs_simulation_why") or ""),
            "unverified": unverified,
            "catalysts": cats, "risk_flags": [str(r) for r in a.get("risk_flags") or []],
            "counterpoints": [str(c) for c in a.get("counterpoints") or []], "sources": srcs,
            "news_effect": effects,
        }
    return out, problems


def _effects(sym: str, raw, srcs: list[dict], problems: list[str]) -> list[dict]:
    """news_effect, one row per known number, in NUMBERS order. A 'higher' or 'lower' needs a
    source that was read: without one it is kept but marked unverified. The three outcome shares
    add up to 100%, so all three pointing the same way is flagged."""
    read_urls = {s["url"] for s in srcs if s["read"] and s["url"]}
    rows: dict[str, dict] = {}
    for e in raw if isinstance(raw, list) else []:
        if not isinstance(e, dict):
            continue
        num, eff = e.get("number"), e.get("effect")
        if num not in NUMBERS or eff not in EFFECTS:
            problems.append("dropped a %s news effect: number %r, effect %r" % (sym, num, eff))
            continue
        if num in rows:
            problems.append("dropped a second %s news effect for %s" % (sym, num))
            continue
        src = str(e.get("source") or "")
        unverified = eff in ("higher", "lower") and src not in read_urls
        if unverified:
            problems.append("%s: %s %r has no source that was read" % (sym, num, eff))
        rows[num] = {"number": num, "effect": eff, "why": str(e.get("why") or ""), "source": src,
                     "unverified": unverified}
    shares = [rows[n]["effect"] for n in ("target_first", "stop_first", "neither") if n in rows]
    if len(shares) == 3 and len(set(shares)) == 1 and shares[0] in ("higher", "lower"):
        problems.append("%s: target first, stop first and neither all %s, but they add up to 100%%"
                        % (sym, shares[0]))
    return [rows[n] for n in NUMBERS if n in rows]
