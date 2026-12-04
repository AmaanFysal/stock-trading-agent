import json
import math
import shutil
from pathlib import Path

from pypdf import PdfReader

from brain import charts, report

FIXTURE = Path(__file__).parent / "fixtures" / "run-orb"


def _text(pdf: Path) -> str:
    return "\n".join(p.extract_text() for p in PdfReader(str(pdf)).pages)


def _norm(s: str) -> str:
    return " ".join(s.split())


def test_orb_report(tmp_path):
    run_dir = tmp_path / "runs" / "run-orb"
    shutil.copytree(FIXTURE, run_dir)
    pdf = report.build(run_dir)
    reader = PdfReader(str(pdf))
    run = json.loads((run_dir / "run.json").read_text())
    # a summary page, then at least one page per ticker
    assert len(reader.pages) >= 1 + len(run["tickers"])
    text = _norm(_text(pdf))
    tm = json.loads((run_dir / "BE" / "timemachine.json").read_text())
    assert _norm(tm["verdict"]) in text            # verdict quoted verbatim
    assert "seed 19" in text
    assert "Nothing was sized or placed" in text  # disclaimer footer
    assert "matched a rule" in text
    for word in ("profit", "P&L", "buy now"):
        assert word not in text
    for t in run["tickers"]:
        assert (run_dir / "charts" / t["symbol"] / "fan.png").exists()


def test_report_rebuild_is_offline(tmp_path, monkeypatch):
    run_dir = tmp_path / "run"
    shutil.copytree(FIXTURE, run_dir)

    def no_network(*a, **k):
        raise AssertionError("report must not touch the network")

    monkeypatch.setattr("urllib.request.urlopen", no_network)
    assert report.build(run_dir).exists()


def test_ticker_without_plan(tmp_path):
    run_dir = tmp_path / "run"
    shutil.copytree(FIXTURE, run_dir)
    run = json.loads((run_dir / "run.json").read_text())
    t = run["tickers"][0]
    for f in ("plan.json", "timemachine.json"):
        (run_dir / t["symbol"] / f).unlink()
    t.update(entry_status="waiting", entry_reason="no bar has closed above the range high yet")
    (run_dir / "run.json").write_text(json.dumps(run))
    text = _norm(_text(report.build(run_dir)))
    assert "No plan" in text and "waiting" in text


def _daily_bars(n=126):
    bars = []
    for i in range(n):
        c = 100 + 10 * math.sin(i / 9) + i * 0.1
        bars.append({"t": "2026-%02d-%02d" % (6 + i // 28, 1 + i % 28), "o": c, "h": c + 1, "l": c - 1, "c": c, "v": 1000})
    return {"symbol": "TEST", "interval": "1d", "source": "yahoo", "prev_close": None, "fetched_at": "x", "bars": bars}


def test_daily_report(tmp_path):
    run_dir = tmp_path / "run"
    (run_dir / "TEST").mkdir(parents=True)
    (run_dir / "TEST" / "bars.json").write_text(json.dumps(_daily_bars()))
    run = {"started": "2026-12-05 08:00", "mode": "daily", "mode_reason": "market closed", "notes": [],
           "scan": {"as_of": "2026-12-04 close", "counts": {"requested": 10, "fetched": 10, "scanned": 9, "hits": 1},
                    "hit_count": 1},
           "tickers": [{"symbol": "TEST", "why": "most traded hit", "stages": {"bars": "ok"}, "errors": [],
                        "hit": {"symbol": "TEST", "setups": ["breakout_20d"], "price": 112.3}}]}
    (run_dir / "run.json").write_text(json.dumps(run))
    text = _norm(_text(report.build(run_dir)))
    assert "breakout_20d" in text and "Daily mode" in text
    assert "Key numbers" in text and "Change, 5 days" in text and "6-month high" in text
    assert (run_dir / "charts" / "TEST" / "daily.png").exists()


def test_rsi_bounds():
    vals = [v for v in charts._rsi([c["c"] for c in _daily_bars()["bars"]]) if v is not None]
    assert vals and all(0 <= v <= 100 for v in vals)


def test_news_check_section(tmp_path):
    from brain import analysis
    run_dir = tmp_path / "run"
    shutil.copytree(FIXTURE, run_dir)
    (run_dir / "analysis.json").write_text(json.dumps({
        "written_by": "Claude (test)", "overview": "AI stocks fell on an OpenAI revenue report.",
        "tickers": {
            "BE": {"summary": "BE fell with AI names.", "driver": "AI selloff", "vs_simulation": "aligned",
                   "vs_simulation_why": "Sector selling fits a lean toward the stop.",
                   "catalysts": [{"type": "earnings", "what": "Q4 results", "when": "early 2027", "inside_trade": False}],
                   "risk_flags": ["short interest 8% of float"],
                   "sources": [{"title": "TIKR", "url": "https://example.com", "read": True}]},
            "AXON": {"vs_simulation": "bullish"},          # not an allowed value: dropped and noted
        }}))
    an, problems = analysis.load(run_dir)
    assert an["tickers"]["AXON"]["vs_simulation"] is None and "AXON" in problems[0]
    text = _norm(_text(report.build(run_dir)))
    assert "News check (read by Claude (test))" in text
    assert "News agrees with the simulation" in text
    assert "short interest 8% of float" in text
    assert "dropped AXON" in text
    ctx = analysis.context(run_dir)
    assert {t["symbol"] for t in ctx["tickers"]} == {"BE", "AXON", "KLAC", "ADI"}
    assert ctx["tickers"][0]["time_machine"]["verdict"]


def test_late_entry_verdict_is_flagged_as_tilted(tmp_path):
    """IOT, 2026-12-04: 99% of replays hit neither, yet the verdict says 'Strongly toward the stop'."""
    from brain import analysis
    tm = {"mc": {"p_target": 0.0, "p_stop": 0.0085, "p_neither": 0.9915, "avg_R": -0.034, "until": "15:55"},
          "history": {"avg_R": -0.1, "trades": [{"R": -1.0}, {"R": 2.0}, {"R": 0.3}, {"R": -1.0}]}}
    st = analysis.strength(tm)
    assert st["verdict_tilted"] and st["hist_n"] == 4 and st["hist_within_noise"]
    notes = analysis.strength_notes(tm)
    assert "1% of the replays" in notes[0] and "-0.034" in notes[0]
    assert "within noise of zero" in notes[1]


def test_no_edge_verdict_is_not_flagged():
    from brain import analysis
    tm = {"mc": {"p_target": 0.0, "p_stop": 0.05, "p_neither": 0.95, "avg_R": -0.03,
                 "no_edge": {"share": 0.04, "decided": 600}},
          "history": {"avg_R": None, "trades": []}}
    st = analysis.strength(tm)
    assert not st["verdict_tilted"] and st["no_edge_share"] == 0.04


def test_well_decided_verdict_is_not_flagged():
    from brain import analysis
    tm = {"mc": {"p_target": 0.3, "p_stop": 0.6, "p_neither": 0.1, "avg_R": -0.1},
          "history": {"avg_R": None, "trades": []}}
    st = analysis.strength(tm)
    assert not st["verdict_tilted"]
    assert analysis.strength_notes(tm) == ["History: the rule never fired in the pool."]


def test_summary_leads_with_average_r(tmp_path):
    run_dir = tmp_path / "run"
    shutil.copytree(FIXTURE, run_dir)
    text = _norm(_text(report.build(run_dir)))
    assert "Avg R" in text and "History R" in text
    assert "break-even for the plan's R" not in text   # the old one-sided summary chart is gone
    assert "standard error" in text


def test_aligned_without_a_read_source_is_flagged(tmp_path):
    from brain import analysis
    run_dir = tmp_path / "run"
    shutil.copytree(FIXTURE, run_dir)
    (run_dir / "analysis.json").write_text(json.dumps({"tickers": {
        "BE": {"vs_simulation": "aligned", "sources": [{"title": "headline", "url": "", "read": False}],
               "counterpoints": ["analyst upgrade"]},
        "KLAC": {"vs_simulation": "unclear"}}}))
    an, problems = analysis.load(run_dir)
    assert an["tickers"]["BE"]["unverified"] and not an["tickers"]["KLAC"]["unverified"]
    assert any("headlines only" in p for p in problems)
    text = _norm(_text(report.build(run_dir)))
    assert "headlines only, no source read" in text
    assert "News is mixed or could not be read" in text
    assert "Points the other way: analyst upgrade" in text


def test_daily_footer_names_daily_bars(tmp_path):
    test_daily_report(tmp_path)
    text = _norm(_text(tmp_path / "run" / "report.pdf"))
    assert "daily bars" in text and "5-minute bars, never" not in text


def test_summary_keeps_a_verdict_with_a_clock_time(tmp_path):
    run_dir = tmp_path / "run"
    shutil.copytree(FIXTURE, run_dir)
    tm_path = run_dir / "BE" / "timemachine.json"
    tm = json.loads(tm_path.read_text())
    tm["verdict"] = ("Too few replays reached the target or the stop by 3:55 PM to call a lean (85 of 10,000). "
                     "The price at 3:55 PM decides the rest: average R -0.034.")
    tm_path.write_text(json.dumps(tm))
    text = _norm(_text(report.build(run_dir)))
    assert "by 3:55 PM to call a lean (85 of 10,000)" in text


def test_report_shows_actual_outcome(tmp_path):
    run_dir = tmp_path / "run"
    shutil.copytree(FIXTURE, run_dir)
    bars_path = run_dir / "BE" / "bars.json"
    bars = json.loads(bars_path.read_text())
    bars["bars"][-1]["l"] = 200.0                     # the last bar trades through BE's stop
    bars_path.write_text(json.dumps(bars))
    text = _norm(_text(report.build(run_dir)))
    assert "Actual so far" in text and "the stop was hit at" in text
    assert "already in the bars" in text
    from brain import analysis
    assert analysis.context(run_dir)["tickers"][0]["actual_so_far"]["status"] == "stop"


def test_news_effect_table(tmp_path):
    from brain import analysis
    run_dir = tmp_path / "run"
    shutil.copytree(FIXTURE, run_dir)
    src = "https://example.com/read"
    (run_dir / "analysis.json").write_text(json.dumps({"tickers": {
        "BE": {"vs_simulation": "unclear", "sources": [{"title": "story", "url": src, "read": True}],
               "news_effect": [
                   {"number": "stop_first", "effect": "higher", "why": "sector selling into the close", "source": src},
                   {"number": "target_first", "effect": "lower", "why": "no positive story", "source": "https://x"},
                   {"number": "neither", "effect": "bigger", "why": "?"},
                   {"number": "avg_R", "effect": "lower", "why": "follows", "source": src}]},
        "KLAC": {"vs_simulation": "no_news", "news_effect": [
            {"number": n, "effect": "higher", "why": "x"} for n in ("target_first", "stop_first", "neither")]}}}))
    an, problems = analysis.load(run_dir)
    be = an["tickers"]["BE"]["news_effect"]
    assert [e["number"] for e in be] == ["target_first", "stop_first", "avg_R"]   # NUMBERS order, bad row dropped
    assert be[0]["unverified"] and not be[1]["unverified"]                       # target's source was not read
    assert any("dropped a BE news effect" in p for p in problems)
    assert any("add up to 100%" in p and "KLAC" in p for p in problems)
    text = _norm(_text(report.build(run_dir)))
    assert "How the news could move each number" in text
    assert "higher than shown" in text and "sector selling into the close" in text
    assert "Never a new number" in text
    assert "News points: target first lower, stop first higher, Average R lower" in text


def test_daily_stats_mark_an_open_session():
    from brain import stats
    b = _daily_bars()
    b["fetched_at"] = b["bars"][-1]["t"] + " 15:39 ET"
    st = stats.daily(b)
    assert st["partial"]
    labels = [r[0] for r in stats.rows(st)]
    assert "Last price" in labels and "Volume today so far" in labels
    b["fetched_at"] = b["bars"][-1]["t"] + " 16:05 ET"
    assert [r[0] for r in stats.rows(stats.daily(b))][0] == "Close"
    assert stats.daily({"bars": b["bars"][:10]}) is None


def test_sec_section_and_context(tmp_path):
    from brain import analysis
    run_dir = tmp_path / "run"
    shutil.copytree(FIXTURE, run_dir)
    (run_dir / "BE" / "sec.json").write_text(json.dumps({
        "ticker": "BE", "result": {"entity": "Bloom Energy Corp", "cik": "0001664703", "rows": [
            {"fiscal": "Q3 2026", "end": "2026-09-30", "revenue": 1231028000, "revenue_yoy": 139.8,
             "gross_margin": 33.9, "operating_margin": 18.3, "net_income": 248976000, "eps_diluted": 0.78,
             "form": "10-Q", "filed": "2026-10-22"}],
            "ttm": {"revenue": 3810940000, "net_income": 522949000, "eps_diluted": 1.64}},
        "filings": {"earnings_8k": {"form": "8-K", "filed": "2026-10-22", "url": "https://www.sec.gov/x",
                                    "exhibit": "https://www.sec.gov/ex991"}}}))
    text = _norm(_text(report.build(run_dir)))
    assert "SEC filings: reported numbers (Bloom Energy Corp" in text
    assert "$1.23B" in text and "+140%" in text and "33.9%" in text
    assert "Trailing twelve months: revenue $3.81B" in text and "press release" in text
    ctx = analysis.context(run_dir)["tickers"][0]
    assert ctx["sec"]["quarters"][0]["fiscal"] == "Q3 2026"
    assert "SEC numbers were not fetched" in text   # the other tickers have no sec.json


def test_daily_stats_early_close_and_last_session():
    from brain import stats
    b = _daily_bars()
    b["fetched_at"] = b["bars"][-1]["t"] + " 14:30 ET"
    assert stats.daily(b)["partial"]                      # a normal day: still open at 2:30 PM
    assert not stats.daily(b, "13:00")["partial"]         # a 1 PM early close: the session is over
    b["fetched_at"] = "2099-01-03 10:00 ET"               # a weekend or pre-market run
    labels = [r[0] for r in stats.rows(stats.daily(b))]
    assert "Range last session" in labels and "Volume last session" in labels


def test_resolve_latest_without_a_runs_folder(tmp_path):
    import pytest

    from brain import analysis
    with pytest.raises(FileNotFoundError, match="no runs yet"):
        analysis.resolve("latest", tmp_path)
