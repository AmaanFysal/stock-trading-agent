"""Build report.pdf from a saved run folder. Offline: reads only the run's JSON.

Keeps the skills' rules: "matched a rule", never "buy"; no P&L or profit figures;
verdicts quoted exactly as the time machine printed them; the seed and the data
source and time are always shown.
"""

from __future__ import annotations

import json
import re
from datetime import datetime
from pathlib import Path
from xml.sax.saxutils import escape
from zoneinfo import ZoneInfo

from reportlab.lib import colors
from reportlab.lib.enums import TA_LEFT
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import inch
from reportlab.lib.utils import ImageReader
from reportlab.platypus import (Image, KeepTogether, PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table,
                                TableStyle)

from . import analysis as news_check
from . import charts, outcome, stats

NY = ZoneInfo("America/New_York")
DISCLAIMER = ("Simulated odds, not predictions. Not financial advice. Nothing was sized or placed. "
              "Data: Yahoo Finance (free, unofficial, can lag), %s, never real time.")
BARS = {"orb": "5-minute bars", "daily": "daily bars"}
CONTENT_W = 7.5 * inch
INK, INK2, GRID = colors.HexColor("#191919"), colors.HexColor("#666666"), colors.HexColor("#e7e7e7")
GOOD, CRIT = colors.HexColor("#006c10"), colors.HexColor("#dc3c3d")

S = {
    "h1": ParagraphStyle("h1", fontName="Helvetica-Bold", fontSize=18, leading=22, textColor=INK, spaceAfter=4),
    "h2": ParagraphStyle("h2", fontName="Helvetica-Bold", fontSize=14, leading=18, textColor=INK, spaceAfter=2),
    "h3": ParagraphStyle("h3", fontName="Helvetica-Bold", fontSize=10, leading=13, textColor=INK,
                         spaceBefore=8, spaceAfter=3, keepWithNext=1),
    "body": ParagraphStyle("body", fontName="Helvetica", fontSize=8.5, leading=11.5, textColor=INK, alignment=TA_LEFT),
    "small": ParagraphStyle("small", fontName="Helvetica", fontSize=7.5, leading=10, textColor=INK2),
    "cell": ParagraphStyle("cell", fontName="Helvetica", fontSize=7.5, leading=9.5, textColor=INK),
    "verdict": ParagraphStyle("verdict", fontName="Helvetica-Bold", fontSize=9.5, leading=13, textColor=INK,
                              backColor=colors.HexColor("#f4f4f4"), borderPadding=6, spaceBefore=6, spaceAfter=8),
}


def _load(path: Path) -> dict | None:
    try:
        return json.loads(path.read_text())
    except (OSError, ValueError):
        return None


def _p(text: str, style: str = "body") -> Paragraph:
    return Paragraph(text, S[style])


def _img(path: Path, width: float = CONTENT_W) -> Image:
    w, h = ImageReader(str(path)).getSize()
    return Image(str(path), width=width, height=width * h / w)


def _pct(x: float | None) -> str:
    return "" if x is None else "%.1f%%" % (x * 100)


def _et(iso: str) -> str:
    try:
        return datetime.fromisoformat(iso).astimezone(NY).strftime("%b %d %I:%M %p").replace(" 0", " ")
    except ValueError:
        return iso


def _names(root: Path) -> dict[str, str]:
    out = {}
    try:
        for line in (root / "trader" / "universe.txt").read_text().splitlines():
            if "|" in line:
                sym, name = line.split("|", 1)
                out[sym.strip()] = name.strip()
    except OSError:
        pass
    return out


def _table(rows: list[list], widths: list[float], header: bool = True) -> Table:
    t = Table(rows, colWidths=widths, repeatRows=1 if header else 0)
    style = [
        ("FONT", (0, 0), (-1, -1), "Helvetica", 7.5),
        ("TEXTCOLOR", (0, 0), (-1, -1), INK),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LINEBELOW", (0, 0), (-1, -1), 0.4, GRID),
        ("TOPPADDING", (0, 0), (-1, -1), 3), ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
        ("LEFTPADDING", (0, 0), (-1, -1), 3), ("RIGHTPADDING", (0, 0), (-1, -1), 3),
    ]
    if header:
        style += [("FONT", (0, 0), (-1, 0), "Helvetica-Bold", 7.5), ("TEXTCOLOR", (0, 0), (-1, 0), INK2),
                  ("LINEBELOW", (0, 0), (-1, 0), 0.8, INK2)]
    t.setStyle(TableStyle(style))
    return t


def _footer(mode: str):
    text = DISCLAIMER % BARS.get(mode, "5-minute bars")

    def draw(canvas, doc) -> None:
        canvas.saveState()
        canvas.setFont("Helvetica", 6.5)
        canvas.setFillColor(INK2)
        canvas.drawString(0.5 * inch, 0.35 * inch, text)
        canvas.drawRightString(8.0 * inch, 0.35 * inch, "page %d" % doc.page)
        canvas.restoreState()
    return draw


def _r(x: float | None, digits: int = 2) -> str:
    return "" if x is None else "%+.*f" % (digits, x)


# ---------------------------------------------------------------- sections

def _scan_lines(run: dict) -> list:
    sc = run.get("scan") or {}
    c = sc.get("counts") or {}
    out = []
    if c:
        parts = ["%s symbols requested" % "{:,}".format(c.get("requested", sc.get("universe", 0))),
                 "%s fetched" % "{:,}".format(c.get("fetched", 0)),
                 "%s usable" % "{:,}".format(c.get("scanned", sc.get("scanned", 0)))]
        if "candidates" in c:
            parts.append("%s candidates, %s confirmed" % ("{:,}".format(c["candidates"]), "{:,}".format(c.get("confirmed", 0))))
        parts.append("<b>%s matched a rule</b>" % "{:,}".format(sc.get("hit_count", c.get("hits", 0))))
        out.append(_p("Scan as of %s: %s." % (escape(sc.get("as_of", "")), ", ".join(parts))))
    if sc.get("unconfirmed"):
        out.append(_p("<b>PARTIAL:</b> %s candidates were not confirmed (only the most traded are checked)."
                      % "{:,}".format(sc["unconfirmed"])))
    return out


def _summary(run: dict, run_dir: Path, names: dict, news: dict | None, an: dict | None = None,
             problems: list[str] | None = None) -> list:
    flow: list = [
        _p("Stock research report", "h1"),
        _p("%s ET &nbsp;|&nbsp; %s mode: %s" % (escape(run["started"]), run["mode"].upper(), escape(run["mode_reason"])), "small"),
        Spacer(1, 8),
        *_scan_lines(run),
        _p("Tickers below: the ones you named, then the top scanner hits ranked by %s. A ranking, not a recommendation."
           % ("freshest breakout" if run["mode"] == "orb" else "liquidity (most traded first)"), "small"),
    ]
    moves = {m["ticker"]: m for m in (news or {}).get("moves", [])}
    counts: dict[str, int] = {}
    for it in (news or {}).get("items", []):
        for t in it.get("touches") or [it.get("ticker")]:
            counts[t] = counts.get(t, 0) + 1

    if run["mode"] == "orb":
        head = ["Ticker", "Breakout", "Today", "News", "Target first", "Stop first", "Neither", "Avg R",
                "History R", "Actual so far", "Verdict (time machine)"]
        widths = [0.5, 0.6, 0.55, 0.4, 0.55, 0.5, 0.5, 0.45, 0.75, 0.75, 1.95]
    else:
        head = ["Ticker", "Name", "Matched", "Last", "Today", "News", "Breakout today", "Verdict (time machine)"]
        widths = [0.5, 1.5, 0.9, 0.55, 0.55, 0.4, 1.0, 2.1]
    rows = [head]
    r_rows = []
    for t in run["tickers"]:
        sym, hit = t["symbol"], t.get("hit") or {}
        mv = moves.get(sym)
        move = "%+.2f%%" % mv["pct"] if mv and mv.get("pct") is not None else ""
        if run["mode"] == "orb":
            tm = _load(run_dir / sym / "timemachine.json")
            act = outcome.actual(_load(run_dir / sym / "plan.json"), _load(run_dir / sym / "bars.json"))
            so_far = _p(escape(outcome.short(act)), "cell")
            if tm:
                mc = tm["mc"]
                st = news_check.strength(tm)
                text = escape(re.split(r": |\. ", tm.get("verdict", ""), maxsplit=1)[0])  # the verdict's head
                if st["verdict_tilted"]:
                    text += " <font color='#666666'>(only %.0f%% decided: tilted toward the stop)</font>" % (100 * st["decided"])
                verdict = _p(text, "cell")
                hist = "" if st["hist_avg_R"] is None else "%s &plusmn;%.2f" % (_r(st["hist_avg_R"]), st["hist_se"] or 0)
                odds = [_pct(mc["p_target"]), _pct(mc["p_stop"]), _pct(mc["p_neither"]), _r(mc.get("avg_R")),
                        _p(hist, "cell")]
                r_rows.append({"symbol": sym, "avg_R": mc.get("avg_R"), "hist_avg_R": st["hist_avg_R"],
                               "hist_se": st["hist_se"], "hist_n": st["hist_n"]})
            else:
                why = t.get("entry_reason") or "; ".join(t.get("errors") or []) or "no plan"
                verdict = _p("No plan: %s" % escape("%s (%s)" % (t.get("entry_status") or "not run", why)), "cell")
                odds = ["", "", "", "", ""]
            rows.append([sym, hit.get("at", ""), move, str(counts.get(sym, 0)), *odds, so_far, verdict])
        else:
            last = hit.get("price") or (mv or {}).get("price")
            rows.append([sym, _p(escape(names.get(sym, "")), "cell"),
                         _p(escape(", ".join(hit.get("setups", [])) or "no daily setup"), "cell"),
                         ("%.2f" % last) if last else "", move, str(counts.get(sym, 0)),
                         _p(escape(_today_cell(t, run_dir)), "cell"),
                         _p(escape(_verdict_head(_load(run_dir / sym / "timemachine.json"))), "cell")])
    flow += [Spacer(1, 8), _table(rows, [w * inch for w in widths])]

    if run["mode"] == "orb" and run["tickers"]:
        flow.append(_p("Avg R: average result of all replays in units of the plan's risk (target = +R, stop = -1, "
                       "the rest marked at flat-by). History R: the same rule on the real sessions, "
                       "&plusmn; one standard error. The verdict is the time machine's own words, shortened: "
                       "the target's share of the replays that reached a side, against what a stock with no edge "
                       "gets on the same plan. Verdicts marked tilted come from an older time machine that judged "
                       "against 1 in 1+R, which leans toward the stop when few replays reach a side. "
                       "Actual so far: what today's bars after the entry show, up to the run's start: "
                       "stop or target with the bar's time, or open with the R at the last bar. "
                       "The odds were replayed from the entry, so a stop or target here has already settled "
                       "what they describe.", "small"))
    if r_rows:
        png = charts.summary_r(r_rows, run_dir / "charts" / "summary.png")
        flow += [Spacer(1, 10), _img(png),
                 _p("Dots: average R of all replays. Bars: average R of the real past trades of the same rule, "
                    "with a 2 standard error range. A range that crosses zero cannot be told apart from no edge.",
                    "small")]
    cg = _load(run_dir / "congress.json")
    if cg is not None and run["tickers"]:
        found = ["%s %d" % (t["symbol"], len(cg["trades"].get(t["symbol"], []))) for t in run["tickers"]]
        flow.append(_p("Congress trades disclosed in House filings %s to %s: %s (rows on each ticker's page)."
                       % (cg["since"], cg["to"], ", ".join(found)), "small"))
    flow += _check_summary(run, an)
    notes = list(run.get("notes") or []) + list((news or {}).get("notes") or [])
    notes += ["News check: %s" % p for p in problems or []]
    if notes:
        flow += [Spacer(1, 8), _p("Notes", "h3")] + [_p("&bull; " + escape(n), "small") for n in notes]
    return flow


def _today_cell(t: dict, run_dir: Path) -> str:
    sym = t["symbol"]
    plan = _load(run_dir / sym / "plan.json")
    b = _load(run_dir / sym / "bars.json")
    act = outcome.actual(plan, b if b and b.get("interval") == "5m" else None)
    if act:
        return "%s at %s, %s" % (plan.get("entry_time", ""), "%.2f" % plan["entry"], outcome.short(act))
    return t.get("entry_status") or ""


def _verdict_head(tm: dict | None) -> str:
    return "" if not tm else re.split(r": |\. ", tm.get("verdict", ""), maxsplit=1)[0]


def _check_summary(run: dict, an: dict | None) -> list:
    if not an:
        return [Spacer(1, 6), _p("No news check for this run. Run /brain-report in Claude Code to add one.", "small")]
    flow: list = [Spacer(1, 8), _p("News check (read by %s)" % escape(an["written_by"]), "h3")]
    if an["overview"]:
        flow.append(_p(escape(an["overview"])))
    rows = [["Ticker", "News vs simulation", "What is moving it"]]
    for t in run["tickers"]:
        a = an["tickers"].get(t["symbol"])
        if not a:
            rows.append([t["symbol"], "not checked", ""])
            continue
        label = "<b>%s</b>" % escape(news_check.VS_SIM.get(a["vs_simulation"], "not given"))
        if a.get("unverified"):
            label += " (headlines only, no source read)"
        moved = ["%s %s" % (news_check.NUMBERS[e["number"]].replace("Target", "target")
                                     .replace("Stop", "stop").replace("Neither", "neither"), e["effect"])
                 for e in a.get("news_effect") or [] if e["effect"] in ("higher", "lower")]
        if moved:
            label += "<br/>News points: %s" % escape(", ".join(moved))
        rows.append([t["symbol"], _p(label, "cell"), _p(escape(a["driver"]), "cell")])
    flow += [Spacer(1, 4), _table(rows, [0.6 * inch, 1.9 * inch, 5.0 * inch])]
    return [KeepTogether(flow)]


def _check(sym: str, an: dict | None, tm: dict | None = None, act: dict | None = None) -> list:
    a = (an or {}).get("tickers", {}).get(sym)
    if not a:
        return []
    flow: list = [_p("News check (read by %s)" % escape(an["written_by"]), "h3")]
    if a["vs_simulation"]:
        flow.append(_p("%s%s. %s" % (escape(news_check.VS_SIM[a["vs_simulation"]]),
                                     " (headlines only, no source read)" if a.get("unverified") else "",
                                     escape(a["vs_simulation_why"])), "verdict"))
    flow += _effects(a, tm, act)
    if a["summary"]:
        flow.append(_p(escape(a["summary"])))
    if a["risk_flags"]:
        flow.append(_p("<b>Flags:</b> " + escape("; ".join(a["risk_flags"]))))
    if a.get("counterpoints"):
        flow.append(_p("<b>Points the other way:</b> " + escape("; ".join(a["counterpoints"]))))
    if a["catalysts"]:
        rows = [["Catalyst", "Type", "When", "Inside this trade"]]
        for c in a["catalysts"]:
            what = escape(c["what"])
            if c["source"]:
                what = '<link href="%s" color="#1757ac">%s</link>' % (escape(c["source"], {'"': "&quot;"}), what)
            rows.append([_p(what, "cell"), c["type"], _p(escape(c["when"]), "cell"), "yes" if c["inside_trade"] else "no"])
        flow += [Spacer(1, 3), _table(rows, [4.3 * inch, 0.9 * inch, 1.4 * inch, 0.9 * inch])]
    if a["sources"]:
        parts = []
        for src in a["sources"]:
            label = escape(src["title"]) + ("" if src["read"] else " (headline only, not read)")
            parts.append('<link href="%s" color="#1757ac">%s</link>' % (escape(src["url"], {'"': "&quot;"}), label)
                         if src["url"] else label)
        flow.append(_p("Sources: " + "; ".join(parts), "small"))
    return flow


def _effects(a: dict, tm: dict | None, act: dict | None) -> list:
    """The news effect table: each simulated number, and which way the news points against it."""
    if not a.get("news_effect"):
        return []
    mc = (tm or {}).get("mc") or {}
    shown = {"target_first": _pct(mc.get("p_target")), "stop_first": _pct(mc.get("p_stop")),
             "neither": _pct(mc.get("p_neither")), "avg_R": _r(mc.get("avg_R"), 3)}
    rows = [["Number", "Simulation", "News points", "Why"]]
    for e in a["news_effect"]:
        eff = news_check.EFFECTS[e["effect"]]
        if e["effect"] in ("higher", "lower"):
            eff = "<b>%s</b>" % eff
        if e["unverified"]:
            eff += " <font color='#666666'>(no source read)</font>"
        why = escape(e["why"])
        if e["source"]:
            why += ' <link href="%s" color="#1757ac">[source]</link>' % escape(e["source"], {'"': "&quot;"})
        rows.append([news_check.NUMBERS[e["number"]], shown.get(e["number"], ""), _p(eff, "cell"), _p(why, "cell")])
    flow: list = [_p("How the news could move each number", "h3"),
                  _table(rows, [1.1 * inch, 0.75 * inch, 1.25 * inch, 4.4 * inch]),
                  _p("A direction against the simulation, read from the news by Claude. Never a new number: "
                     "there is no data to compute one. The simulation's numbers above are unchanged.", "small")]
    if act and act["status"] in ("stop", "target", "both", "flat_by"):
        flow.append(_p("This trade has already settled (%s). These directions describe the replay, "
                       "not what is still to come." % escape(outcome.short(act)), "small"))
    return [KeepTogether(flow), Spacer(1, 6)]


def _news(sym: str, news: dict | None, limit: int = 12) -> list:
    if news is None:
        return [_p("News", "h3"), _p("News was not fetched for this run.", "small")]
    mv = next((m for m in news.get("moves", []) if m["ticker"] == sym), None)
    items = [i for i in news.get("items", []) if sym in (i.get("touches") or [i.get("ticker")])]
    items.sort(key=lambda i: i.get("time", ""), reverse=True)
    items.sort(key=lambda i: i.get("kind") != "filing")  # SEC filings first, then headlines, newest first
    flow: list = [_p("News, last 24 hours", "h3")]
    if mv and mv.get("price") is not None:
        flow.append(_p("%s %.2f, %+.2f%% vs yesterday's close %.2f at %s%s" % (
            sym, mv["price"], mv["pct"], mv["prev_close"], _et(mv["time"]),
            " &nbsp;<b>MOVING</b>" if mv.get("moving") else ""), "small"))
    if not items:
        flow.append(_p("No headlines or filings in the last 24 hours.", "small"))
        return flow
    rows = [["Time (ET)", "Headline", "Source", "Tags"]]
    for it in items[:limit]:
        title = escape(it.get("title", ""))
        link = it.get("link")
        mark = "<b>!</b> " if it.get("important") else ""
        head = '%s<link href="%s" color="#1757ac">%s</link>' % (mark, escape(link, {'"': "&quot;"}), title) if link else mark + title
        rows.append([_et(it.get("time", "")), _p(head, "cell"), _p(escape(it.get("source", "")), "cell"),
                     _p(escape(", ".join(it.get("tags") or [])), "cell")])
    flow.append(_table(rows, [1.0 * inch, 4.6 * inch, 1.0 * inch, 0.9 * inch]))
    if len(items) > limit:
        flow.append(_p("%d more in news.json." % (len(items) - limit), "small"))
    flow.append(_p("Headlines are leads, not facts: open the story before acting on it.", "small"))
    return flow


def _actual(plan: dict, bars: dict | None) -> list:
    a = outcome.actual(plan, bars)
    if not a:
        return []
    text = escape(outcome.sentence(a))
    if a["status"] in ("stop", "target", "both", "flat_by"):
        text += (" The time machine below replays the trade from the %s entry, so this outcome was already "
                 "in the bars when it ran." % outcome.ampm(a["from"]))
        style = "verdict"
    else:
        text += (" The time machine below replays from the %s entry, not from now; these %d bars are already "
                 "known." % (outcome.ampm(a["from"]), a["bars_seen"]))
        style = "body"
    return [_p("Actual so far (today's bars, up to %s)" % escape((bars or {}).get("fetched_at", "the run")), "h3"),
            _p(text, style)]


def _ticker_orb(t: dict, run_dir: Path, names: dict, news: dict | None, an: dict | None = None,
                extra: list | None = None) -> list:
    """Today's chart, the plan, the actual outcome and the time machine; then `extra` (key numbers,
    SEC), the news check and the headlines."""
    extra = extra if extra is not None else _context_sections(t["symbol"], run_dir)
    sym = t["symbol"]
    d = run_dir / sym
    out_dir = run_dir / "charts" / sym
    bars, entry, plan, tm = (_load(d / f) for f in ("bars.json", "entry.json", "plan.json", "timemachine.json"))
    flow: list = [_p("%s &nbsp;<font size=10 color='#666666'>%s</font>" % (sym, escape(names.get(sym, ""))), "h2"),
                  _p("Picked: %s." % escape(t["why"]), "small")]
    if bars and bars.get("bars"):
        flow += [Spacer(1, 4), _img(charts.intraday(bars, entry, plan, out_dir / "intraday.png"))]
    if not (plan and tm):
        status = t.get("entry_status") or "not run"
        flow.append(_p("<b>No plan:</b> the entry check says %s%s." % (
            escape(status), (" (%s)" % escape(t["entry_reason"])) if t.get("entry_reason") else "")))
        for e in t.get("errors") or []:
            flow.append(_p("Error: " + escape(e), "small"))
        return flow + extra + _check(sym, an) + _news(sym, news)

    mc, hist = tm["mc"], tm["history"]
    flow += [
        _p("Plan (trader-exit)", "h3"),
        _table([
            ["Entry", "Stop", "Target", "Risk a share", "Reward:risk", "Flat by", "Rule"],
            ["%.2f at %s" % (plan["entry"], plan.get("entry_time", "")), "%.2f" % plan["stop"], "%.2f" % plan["target"],
             "%.2f" % plan["risk_per_share"], "%.1f" % plan.get("target_r", 0), plan.get("flat_by", ""),
             "%s-min opening range, stop %s" % (plan.get("opening_range", {}).get("minutes", 15),
                                                plan.get("stop_rule", "").replace("_", " "))],
        ], [w * inch for w in (1.15, 0.7, 0.7, 0.85, 0.85, 0.7, 2.55)]),
        *_actual(plan, bars),
        _p("Time machine (seed %s)" % mc["seed"], "h3"),
        _p(escape(tm.get("verdict", "")), "verdict"),
    ]
    for line in tm.get("verdict_notes") or []:
        flow.append(_p(escape(line)))
    tilted = news_check.strength(tm)["verdict_tilted"]
    for i, line in enumerate(news_check.strength_notes(tm)):
        flow.append(_p(("<b>Read with care:</b> " if i == 0 and tilted else "") + escape(line)))
    flow += [
        _img(charts.outcomes(tm, out_dir / "outcomes.png")),
        _p("Price at %s ET: median %.2f, 90%% of replays between %.2f and %.2f. Average R: %+.3f. "
           "Pool: %d full sessions, %s to %s." % (charts._ampm(mc.get("until") or "16:00"), mc["median_close"],
                                                  mc["p5_close"], mc["p95_close"], mc["avg_R"], mc["pool_sessions"],
                                                  mc["pool_from"], mc["pool_to"]), "small"),
        Spacer(1, 6),
        _img(charts.fan(tm, out_dir / "fan.png")),
        Spacer(1, 6),
        Table([[_img(charts.histogram(tm, out_dir / "histogram.png"), CONTENT_W / 2 - 6),
                _img(charts.history(tm, out_dir / "history.png"), CONTENT_W / 2 - 6)]],
              colWidths=[CONTENT_W / 2] * 2, style=[("LEFTPADDING", (0, 0), (-1, -1), 0), ("VALIGN", (0, 0), (-1, -1), "TOP")]),
        _p("History: the same rule on each of the %d real sessions fired %d times: %d target, %d stop, %d neither. "
           "Average R %s. That is what happened, not a simulation." % (
               hist["sessions"], hist["triggered"], hist["target"], hist["stop"], hist["close"],
               _r(hist.get("avg_R"), 3) or "n/a"), "small"),
    ]
    for w in tm.get("warnings") or []:
        flow.append(_p("Warning: " + escape(str(w)), "small"))
    flow.append(_p(escape(tm.get("note", "")), "small"))
    return flow + extra + _check(sym, an, tm, outcome.actual(plan, bars)) + _news(sym, news)


def _daily_doc(run_dir: Path, sym: str) -> dict | None:
    """daily.json; older daily-mode runs kept the daily bars in bars.json."""
    doc = _load(run_dir / sym / "daily.json")
    if doc is None:
        doc = _load(run_dir / sym / "bars.json")
        if doc and doc.get("interval") != "1d":
            doc = None
    return doc


def _key_numbers(daily: dict | None, closes: str | None = None) -> list:
    st = stats.daily(daily, closes)
    if not st:
        return []
    return [_p("Key numbers (daily bars, %s)" % escape(daily.get("fetched_at", "")), "h3"),
            _table([["", "Value", "Compared with"]] + [[a, b, _p(escape(c), "cell")] for a, b, c in stats.rows(st)],
                   [1.4 * inch, 0.8 * inch, 5.3 * inch])]


def _money(x: float | None) -> str:
    if x is None:
        return ""
    return ("-" if x < 0 else "") + ("$%.2fB" % (abs(x) / 1e9) if abs(x) >= 1e9 else "$%.0fM" % (abs(x) / 1e6))


def _sec(sym: str, run_dir: Path) -> list:
    """Reported numbers from SEC EDGAR (trader-analyst), newest quarter first, with the filings."""
    doc = _load(run_dir / sym / "sec.json")
    res = (doc or {}).get("result") or {}
    if not res.get("rows"):
        return [_p("SEC filings", "h3"), _p("SEC numbers were not fetched for this run (trader-analyst needs "
                                            "sec_user_agent in trader/config.json).", "small")]
    def pc(x):
        return "" if x is None else "%+.0f%%" % x
    def m(x):
        return "" if x is None else "%.1f%%" % x
    rows = [["Quarter", "Revenue", "vs year ago", "Gross margin", "Op. margin", "Net income", "EPS (diluted)", "Filed"]]
    for r in res["rows"]:
        rows.append([r.get("fiscal", r.get("end", "")) + (" *" if r.get("derived") else ""), _money(r.get("revenue")),
                     pc(r.get("revenue_yoy")), m(r.get("gross_margin")), m(r.get("operating_margin")),
                     _money(r.get("net_income")), "" if r.get("eps_diluted") is None else "%.2f" % r["eps_diluted"],
                     "%s %s" % (r.get("form", ""), r.get("filed", ""))])
    flow: list = [_p("SEC filings: reported numbers (%s, CIK %s)" % (escape(res.get("entity", sym)), res.get("cik", "")), "h3"),
                  _table(rows, [w * inch for w in (0.85, 0.8, 0.8, 0.85, 0.8, 0.85, 0.85, 1.7)])]
    ttm = res.get("ttm") or {}
    notes = []
    if ttm:
        notes.append("Trailing twelve months: revenue %s, net income %s, diluted EPS %s." % (
            _money(ttm.get("revenue")), _money(ttm.get("net_income")),
            "" if ttm.get("eps_diluted") is None else "%.2f" % ttm["eps_diluted"]))
    if any(r.get("derived") for r in res["rows"]):
        notes.append("* derived: the full year from the 10-K minus the first three quarters.")
    links = []
    for key, label in (("report", "latest report"), ("earnings_8k", "earnings release")):
        f = ((doc or {}).get("filings") or {}).get(key)
        if f and f.get("url"):
            links.append('<link href="%s" color="#1757ac">%s %s, filed %s</link>' % (
                escape(f["url"], {'"': "&quot;"}), label, f.get("form", ""), f.get("filed", "")))
            if f.get("exhibit"):
                links.append('<link href="%s" color="#1757ac">press release (exhibit 99.1)</link>'
                             % escape(f["exhibit"], {'"': "&quot;"}))
    if links:
        notes.append("Filings: " + "; ".join(links) + ".")
    notes.append("Source: SEC EDGAR XBRL company facts, as filed. 8-Ks from the last 24 hours are in the news list below.")
    flow += [_p(n, "small") for n in notes]
    return [KeepTogether(flow)]


def _congress(sym: str, run_dir: Path) -> list:
    """House PTRs filed in the run's window that name this ticker (trader-pelosi)."""
    doc = _load(run_dir / "congress.json")
    if doc is None:
        return [_p("Congress trades", "h3"), _p("Congress trades were not read for this run.", "small")]
    trades = (doc.get("trades") or {}).get(sym, [])
    head = _p("Congress trades (House filings %s to %s)" % (doc["since"], doc["to"]), "h3")
    tail = _p("%s %d House PTRs filed in the window were read; %d could not be (mostly scanned paper filings) "
              "and may hold trades not shown." % (escape(doc.get("note", "")), doc["filings"] - len(doc["unread"]),
                                                  len(doc["unread"])), "small")
    if not trades:
        return [KeepTogether([head, _p("No House member disclosed a %s trade in filings from this window." % sym), tail])]
    rows = [["Member", "Owner", "Trade", "What", "Traded", "Filed (days later)", "Amount (range)"]]
    for t in trades:
        member = '<link href="%s" color="#1757ac">%s</link>' % (escape(t["url"] or "", {'"': "&quot;"}), escape(
            (t["member"] or "").replace("Hon. ", ""))) if t.get("url") else escape(t["member"] or "")
        if t.get("district"):
            member += " (%s)" % escape(t["district"])
        late = " <b>late</b>" if t.get("late") else ""
        rows.append([_p(member, "cell"), t["owner"] or "", t["type"] or "", _p(escape(t.get("description") or t.get("asset") or ""), "cell"),
                     t["date"] or "", _p("%s (%s)%s" % (t["filed"], t.get("days_to_disclose", ""), late), "cell"),
                     _p(escape(t["amount"] or ""), "cell")])
    return [KeepTogether([head, _table(rows, [w * inch for w in (1.25, 0.55, 0.65, 2.35, 0.75, 0.95, 1.0)]), tail])]


def _context_sections(sym: str, run_dir: Path) -> list:
    closes = (_load(run_dir / "run.json") or {}).get("market_closes")   # 13:00 on an early close
    return _key_numbers(_daily_doc(run_dir, sym), closes) + _sec(sym, run_dir) + _congress(sym, run_dir)


def _ticker_daily(t: dict, run_dir: Path, names: dict, news: dict | None, an: dict | None = None) -> list:
    """Daily mode. When today's opening-range chain ran (a named ticker, a session today), the page
    leads with it, like an ORB page, and adds the daily chart."""
    sym = t["symbol"]
    daily = _daily_doc(run_dir, sym)
    setups = (t.get("hit") or {}).get("setups") or []
    daily_chart: list = []
    if daily and daily.get("bars"):
        daily_chart = [Spacer(1, 6), _img(charts.daily(daily, setups, run_dir / "charts" / sym / "daily.png")),
                       _p("Daily setups: %s." % (", ".join(setups) if setups else "none matched"), "small")]
    if _load(run_dir / sym / "plan.json") and _load(run_dir / sym / "timemachine.json"):
        flow = _ticker_orb(t, run_dir, names, news, an, extra=daily_chart + _context_sections(sym, run_dir))
        flow.insert(2, _p("Daily-mode run: this replays today's opening-range breakout from its entry. "
                          "What the bars after the entry show is under Actual so far.", "small"))
        return flow
    flow: list = [_p("%s &nbsp;<font size=10 color='#666666'>%s</font>" % (sym, escape(names.get(sym, ""))), "h2"),
                  _p("Picked: %s. %s" % (escape(t["why"]), ("Matched: %s." % ", ".join(setups)) if setups
                                         else "No daily setup matched."), "small")]
    flow += daily_chart
    intra = _load(run_dir / sym / "bars.json")
    if not (intra and intra.get("interval") == "5m"):
        intra = _load(run_dir / sym / "intraday.json")
    if intra and intra.get("bars"):
        flow += [Spacer(1, 8), _img(charts.intraday(intra, _load(run_dir / sym / "entry.json"), None,
                                                    run_dir / "charts" / sym / "intraday.png"))]
    if t.get("entry_status") or t.get("entry_reason"):
        flow.append(_p("Today's opening-range check: %s%s." % (
            escape(t.get("entry_status") or "not run"),
            (" (%s)" % escape(t["entry_reason"])) if t.get("entry_reason") else ""), "small"))
    for e in t.get("errors") or []:
        flow.append(_p("Error: " + escape(e), "small"))
    flow.append(_p("Daily mode: no opening-range breakout to replay today, so no plan or time machine. Run during "
                   "the session (9:50 AM to 3:30 PM ET) for the 10,000-replay simulation.", "small"))
    flow += _context_sections(sym, run_dir)
    return flow + _check(sym, an) + _news(sym, news)


def build(run_dir: Path) -> Path:
    run_dir = Path(run_dir).resolve()
    run = _load(run_dir / "run.json")
    if not run:
        raise FileNotFoundError("no run.json in %s" % run_dir)
    news = _load(run_dir / "news.json")
    names = _names(run_dir.parent.parent)
    an, problems = news_check.load(run_dir)
    flow = _summary(run, run_dir, names, news, an, problems)
    for t in run["tickers"]:
        flow.append(PageBreak())
        if run["mode"] == "orb":
            flow += _ticker_orb(t, run_dir, names, news, an)
        else:
            flow += _ticker_daily(t, run_dir, names, news, an)
    out = run_dir / "report.pdf"
    doc = SimpleDocTemplate(str(out), pagesize=letter, leftMargin=0.5 * inch, rightMargin=0.5 * inch,
                            topMargin=0.5 * inch, bottomMargin=0.6 * inch,
                            title="Stock research report %s" % run["started"], author="stock-trading-agent")
    footer = _footer(run["mode"])
    doc.build(flow, onFirstPage=footer, onLaterPages=footer)
    return out
