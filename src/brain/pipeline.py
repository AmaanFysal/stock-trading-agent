"""The brain: chain the skills for one run and keep everything in runs/<stamp>/.

ORB mode (session, 9:50 AM to 3:30 PM ET):
    scan orb -> pick -> news -> per ticker: entry check -> exit plan -> time machine, + 5m bars
    -> SEC earnings (trader-analyst); Congress trades for all picks (trader-pelosi)
Daily mode (any other time):
    scan daily -> pick -> news -> per ticker: daily bars -> the same entry check -> exit plan ->
    time machine on today's session when there was one (a replay: the actual outcome is in the
    bars) -> SEC earnings

Research only: nothing here sizes, risk-checks or places an order.
"""

from __future__ import annotations

import json
import time
from datetime import datetime
from pathlib import Path
from typing import Callable

from . import bars, clock, congress, skills

UNIVERSE = Path("trader/universe.txt")
UNIVERSE_MAX_AGE_DAYS = 7

Log = Callable[[str], None]


def _write(path: Path, doc: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(doc, indent=2) + "\n")


def _read(path: Path) -> dict | None:
    try:
        return json.loads(path.read_text())
    except (OSError, ValueError):
        return None


def pick(hits: list[dict], mode: str, named: list[str], top: int) -> list[dict]:
    """The tickers you named first, then the top N hits.
    ORB: freshest breakout first (latest bar, closest to the price now). Daily: scanner order
    (most traded first). A ranking by recency or liquidity, never a recommendation."""
    by_sym = {h["symbol"]: h for h in hits}
    out: list[dict] = []
    seen: set[str] = set()
    for s in named:
        s = s.strip().upper()
        if s and s not in seen:
            seen.add(s)
            out.append({"symbol": s, "why": "named by you", "hit": by_sym.get(s)})
    ranked = hits
    if mode == "orb":
        ranked = sorted(hits, key=lambda h: -(h.get("bar_index") or 0))  # stable: ties keep scanner order
    why = "freshest breakout" if mode == "orb" else "most traded hit"
    n = 0
    for h in ranked:
        if n >= top:
            break
        if h["symbol"] in seen:
            continue
        seen.add(h["symbol"])
        out.append({"symbol": h["symbol"], "why": why, "hit": h})
        n += 1
    return out


def refresh_universe(root: Path, log: Log) -> None:
    path = root / UNIVERSE
    if path.exists() and time.time() - path.stat().st_mtime < UNIVERSE_MAX_AGE_DAYS * 86400:
        return
    log("Refreshing the symbol universe (Nasdaq Trader)...")
    res = skills.run("scanner", ["universe"], root, timeout=120)
    if res.code != 0:
        raise skills.SkillError("scanner universe: %s" % res.last_line())


def scan(root: Path, run_dir: Path, mode: str, symbols: str | None, watchlist: str | None,
         max_confirm: int | None, log: Log) -> dict:
    out = run_dir / "watchlist.json"
    args = [mode, "--out", str(out), "--quiet"]
    if symbols:
        args += ["--symbols", symbols]
    elif watchlist:
        args += ["--watchlist", watchlist]
    if mode == "orb" and max_confirm is not None:
        args += ["--max-confirm", str(max_confirm)]
    log("Scanning (%s mode, %s)..." % (mode, "your symbols" if symbols or watchlist else "the full universe, a few minutes"))
    code, doc = skills.run_json("scanner", args, root, timeout=1200)
    doc.setdefault("hits", [])
    if not out.exists():           # nothing found: the scanner may not write
        _write(out, doc)
    return doc


NEWS_RETRY_WAIT = 5.0


def _news_call(root: Path, syms: list[str]) -> dict:
    _, doc = skills.run_json("news", ["--tickers", *syms, "--hours", "24", "--all", "--dry-run"], root, timeout=300)
    return doc


def fetch_news(root: Path, syms: list[str], log: Log) -> tuple[dict, list[str]]:
    """One call for every ticker. trader-news stops on a read timeout from any feed
    (it catches HTTP and connection errors, not a TimeoutError mid-read), so on failure
    wait and retry once, then go one ticker at a time: a slow feed loses only its own news."""
    try:
        return _news_call(root, syms), []
    except skills.SkillError as e:
        log("  news failed (%s), retrying..." % e)
    time.sleep(NEWS_RETRY_WAIT)
    try:
        return _news_call(root, syms), []
    except skills.SkillError:
        log("  retry failed, fetching news one ticker at a time")
    merged: dict = {"items": [], "moves": [], "notes": []}
    failed = []
    seen: set[str] = set()
    for s in syms:
        try:
            doc = _news_call(root, [s])
        except skills.SkillError as e:
            failed.append(s)
            log("  %s news failed: %s" % (s, e))
            continue
        merged["checked"] = doc.get("checked", merged.get("checked"))
        for it in doc.get("items", []):
            if it.get("id") not in seen:
                seen.add(it.get("id"))
                merged["items"].append(it)
        merged["moves"] += doc.get("moves", [])
        merged["notes"] += [n for n in doc.get("notes", []) if n not in merged["notes"]]
    return merged, failed


def plan_ticker(root: Path, tdir: Path, sym: str, day: str, log: Log) -> dict:
    """entry check -> exit plan -> time machine -> 5m bars. Each stage that fails is
    recorded and the rest of this ticker is skipped; other tickers are not affected."""
    rec: dict = {"stages": {}, "errors": []}

    def fail(stage: str, msg: str) -> dict:
        rec["stages"][stage] = "failed"
        rec["errors"].append("%s: %s" % (stage, msg))
        log("  %s %s failed: %s" % (sym, stage, msg))
        return rec

    try:
        bars_doc = bars.intraday(sym, day)
        _write(tdir / "bars.json", bars_doc)
        rec["stages"]["bars"] = "ok"
    except bars.BarsError as e:
        fail("bars", str(e))

    try:
        _, entry = skills.run_json("entry", ["check", sym, "--write", str(tdir / "entry.json")], root, timeout=120)
    except skills.SkillError as e:
        return fail("entry", str(e))
    if not (tdir / "entry.json").exists():
        _write(tdir / "entry.json", entry)
    rec["stages"]["entry"] = "ok"
    rec["entry_status"] = entry.get("status")
    rec["entry_reason"] = entry.get("reason")
    if entry.get("status") != "triggered":
        rec["stages"]["plan"] = rec["stages"]["timemachine"] = "skipped"
        log("  %s: entry %s (%s), no plan" % (sym, entry.get("status"), entry.get("reason", "")))
        return rec

    try:
        code, plan = skills.run_json("exit", ["plan", "--from", str(tdir / "entry.json"),
                                              "--write", str(tdir / "plan.json")], root, timeout=120)
    except skills.SkillError as e:
        return fail("plan", str(e))
    if not (tdir / "plan.json").exists():
        return fail("plan", plan.get("error") or plan.get("reason") or "the exit planner refused the plan")
    rec["stages"]["plan"] = "ok"

    flat_by = (plan.get("flat_by") or "15:55")
    try:
        _, tm = skills.run_json("timemachine", ["run", "--plan", str(tdir / "plan.json"), "--until", flat_by,
                                                "--write", str(tdir / "timemachine.json")], root, timeout=300)
    except skills.SkillError as e:
        return fail("timemachine", str(e))
    if not (tdir / "timemachine.json").exists():
        _write(tdir / "timemachine.json", tm)
    rec["stages"]["timemachine"] = "ok"
    rec["verdict"] = tm.get("verdict")
    log("  %s: %s" % (sym, tm.get("verdict", "")))
    return rec


def daily_ticker(root: Path, tdir: Path, sym: str, day: str, log: Log) -> dict:
    """Daily bars, then today's opening-range chain when today had a session: the entry check
    still reads a breakout that fired before the cutoff, so the plan, the time machine and the
    actual outcome are all there for the report."""
    rec: dict = {"stages": {}, "errors": []}
    try:
        _write(tdir / "daily.json", bars.daily(sym))
        rec["stages"]["daily"] = "ok"
    except bars.BarsError as e:
        rec["stages"]["daily"] = "failed"
        rec["errors"].append("daily bars: %s" % e)
        log("  %s daily bars failed: %s" % (sym, e))
    try:
        today = bars.intraday(sym, day)["bars"]
    except bars.BarsError:
        today = []
    if not today:
        rec["entry_reason"] = "no session bars for %s" % day
        return rec
    orb = plan_ticker(root, tdir, sym, day, log)
    return {"stages": {**rec["stages"], **orb["stages"]}, "errors": rec["errors"] + orb["errors"],
            **{k: v for k, v in orb.items() if k not in ("stages", "errors")}}


def sec_ticker(root: Path, tdir: Path, sym: str, log: Log) -> str:
    """Reported numbers from SEC EDGAR (trader-analyst): the last five quarters, the trailing
    twelve months, and links to the latest 10-Q/10-K and earnings 8-K. Needs sec_user_agent
    in trader/config.json; a failure is recorded and the run goes on."""
    try:
        res = skills.run("analyst", [sym, "--quarters", "5", "--json"], root, timeout=180)
    except skills.SkillError as e:
        log("  %s SEC facts failed: %s" % (sym, e))
        return "failed: %s" % e
    try:
        doc = json.loads(res.stdout)
        doc = doc[0] if isinstance(doc, list) else doc
        if not isinstance(doc, dict) or not (doc.get("result") or {}).get("rows"):
            raise ValueError
    except (ValueError, IndexError):
        log("  %s SEC facts failed: %s" % (sym, res.last_line()))
        return "failed: %s" % res.last_line()
    _write(tdir / "sec.json", doc)
    return "ok"


def run(root: Path, *, tickers: list[str], top: int = 5, symbols: str | None = None,
        watchlist: str | None = None, mode: str | None = None, max_confirm: int | None = None,
        log: Log = print) -> Path:
    root = root.resolve()
    ck = clock.read(root)
    mode = mode or ck.mode
    stamp = ck.now.replace(" ", "_").replace(":", "")
    run_dir = root / "runs" / stamp
    if run_dir.exists():
        stamp += datetime.now().strftime("%S")
        run_dir = root / "runs" / stamp
    run_dir.mkdir(parents=True)
    log("Run %s, %s ET: %s mode (%s)" % (stamp, ck.now, mode, ck.why))

    summary: dict = {
        "created_by": "stock-trading-agent", "started": ck.now, "date": ck.date, "mode": mode,
        "mode_reason": ck.why, "market_open": ck.open, "market_reason": ck.reason,
        "market_closes": ck.closes,
        "skills_dir": str(skills.skills_dir(cwd=root)), "scan": None, "tickers": [], "notes": [],
    }

    if not (symbols or watchlist):
        refresh_universe(root, log)
    scan_doc = scan(root, run_dir, mode, symbols, watchlist, max_confirm, log)
    summary["scan"] = {k: v for k, v in scan_doc.items() if k != "hits"}
    summary["scan"]["hit_count"] = len(scan_doc["hits"])
    log("  %d charts matched a rule" % len(scan_doc["hits"]))

    picks = pick(scan_doc["hits"], mode, tickers, top)
    if not picks:
        summary["notes"].append("The scan matched no charts and no tickers were named.")
    syms = [p["symbol"] for p in picks]

    if syms:
        log("News for %s..." % ", ".join(syms))
        news, failed = fetch_news(root, syms, log)
        _write(run_dir / "news.json", news)
        if failed:
            summary["notes"].append("News could not be fetched for %s (network timeouts)." % ", ".join(failed))
        log("Congress trades for %s..." % ", ".join(syms))
        try:
            _write(run_dir / "congress.json", congress.scan(root, syms, ck.date, log))
        except skills.SkillError as e:
            summary["notes"].append("Congress trades could not be read: %s" % e)
            log("  Congress trades failed: %s" % e)

    for p in picks:
        sym = p["symbol"]
        tdir = run_dir / sym
        tdir.mkdir(exist_ok=True)
        log("%s (%s)" % (sym, p["why"]))
        rec = plan_ticker(root, tdir, sym, ck.date, log) if mode == "orb" else daily_ticker(root, tdir, sym, ck.date, log)
        if mode == "orb":   # the key numbers on the page come from the daily bars
            try:
                _write(tdir / "daily.json", bars.daily(sym))
                rec["stages"]["daily"] = "ok"
            except bars.BarsError as e:
                rec["errors"].append("daily bars: %s" % e)
        rec["stages"]["sec"] = sec_ticker(root, tdir, sym, log)
        summary["tickers"].append({"symbol": sym, "why": p["why"], "hit": p["hit"], **rec})

    summary["finished"] = clock.read(root).now
    _write(run_dir / "run.json", summary)
    return run_dir
