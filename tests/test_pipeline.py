import json
from pathlib import Path

import pytest

from brain import clock, pipeline, skills


def _info(now, open_=True, closes="16:00", reason="regular session"):
    return {"now_new_york": now, "date": now[:10], "open": open_, "reason": reason, "closes": closes}


@pytest.mark.parametrize("now,open_,closes,mode", [
    ("2026-12-04 09:40", True, "16:00", "daily"),   # range not complete
    ("2026-12-04 09:50", True, "16:00", "orb"),
    ("2026-12-04 15:29", True, "16:00", "orb"),
    ("2026-12-04 15:30", True, "16:00", "daily"),   # no new entries
    ("2026-11-27 12:59", True, "13:00", "orb"),
    ("2026-11-27 13:00", False, "13:00", "daily"),  # early close
    ("2026-12-05 11:00", False, None, "daily"),     # weekend
])
def test_clock_mode(now, open_, closes, mode):
    assert clock.decide(_info(now, open_, closes)).mode == mode


HITS = [
    {"symbol": "AAA", "bar_index": 3}, {"symbol": "BBB", "bar_index": 20},
    {"symbol": "CCC", "bar_index": 20}, {"symbol": "DDD", "bar_index": 10},
]


def test_pick_orb_freshest_first_named_first():
    picks = pipeline.pick(HITS, "orb", ["ddd", "zzz"], top=2)
    assert [p["symbol"] for p in picks] == ["DDD", "ZZZ", "BBB", "CCC"]
    assert picks[0]["hit"]["symbol"] == "DDD" and picks[1]["hit"] is None


def test_pick_daily_keeps_scanner_order():
    assert [p["symbol"] for p in pipeline.pick(HITS, "daily", [], top=3)] == ["AAA", "BBB", "CCC"]


def _fake_skills(monkeypatch, fail_symbol=None):
    """Fake every skill: write what the real tools write, fail one ticker's time machine."""
    def run_json(skill, args, cwd, timeout=900):
        def write(flag, doc):
            Path(args[args.index(flag) + 1]).write_text(json.dumps(doc))
        if skill == "alerts":
            return 0, _info("2026-12-04 12:00")
        if skill == "scanner":
            doc = {"as_of": "2026-12-04 12:00 ET", "counts": {"hits": 2},
                   "hits": [{"symbol": "AAA", "bar_index": 5}, {"symbol": "BBB", "bar_index": 9}]}
            write("--out", doc)
            return 0, doc
        if skill == "news":
            return 0, {"items": [], "moves": [], "notes": []}
        if skill == "entry":
            doc = {"symbol": args[1], "status": "triggered", "reason": "closed above"}
            write("--write", doc)
            return 0, doc
        if skill == "exit":
            write("--write", {"flat_by": "15:55"})
            return 0, {"flat_by": "15:55"}
        if skill == "timemachine":
            if fail_symbol and fail_symbol in args[args.index("--plan") + 1]:
                raise skills.SkillError("timemachine: fewer than 20 full sessions")
            write("--write", {"verdict": "Close to break-even"})
            return 0, {"verdict": "Close to break-even"}
        raise AssertionError(skill)

    monkeypatch.setattr(skills, "run_json", run_json)
    monkeypatch.setattr(pipeline.bars, "intraday", lambda sym, day: {"symbol": sym, "bars": []})


def test_news_falls_back_to_one_ticker_at_a_time(tmp_path, monkeypatch):
    calls = []

    def run_json(skill, args, cwd, timeout=900):
        syms = args[args.index("--tickers") + 1:args.index("--hours")]
        calls.append(syms)
        if len(syms) > 1 or syms == ["BBB"]:
            raise skills.SkillError("news: TimeoutError: The read operation timed out")
        return 0, {"checked": "now", "items": [{"id": "x-" + syms[0], "ticker": syms[0]}],
                   "moves": [{"ticker": syms[0]}], "notes": ["SEC note"]}

    monkeypatch.setattr(skills, "run_json", run_json)
    monkeypatch.setattr(pipeline, "NEWS_RETRY_WAIT", 0)
    news, failed = pipeline.fetch_news(tmp_path, ["AAA", "BBB", "CCC"], log=lambda m: None)
    assert calls[:2] == [["AAA", "BBB", "CCC"]] * 2        # one try, one retry
    assert failed == ["BBB"]
    assert [i["ticker"] for i in news["items"]] == ["AAA", "CCC"]
    assert news["notes"] == ["SEC note"]


def test_run_continues_when_one_ticker_fails(tmp_path, monkeypatch):
    _fake_skills(monkeypatch, fail_symbol="AAA")
    run_dir = pipeline.run(tmp_path, tickers=[], top=5, symbols="AAA,BBB", log=lambda m: None)
    run = json.loads((run_dir / "run.json").read_text())
    by = {t["symbol"]: t for t in run["tickers"]}
    assert run["mode"] == "orb"
    assert by["AAA"]["stages"]["timemachine"] == "failed"
    assert "fewer than 20" in by["AAA"]["errors"][0]
    assert by["BBB"]["stages"]["timemachine"] == "ok"
    assert (run_dir / "BBB" / "timemachine.json").exists()
    assert (run_dir / "watchlist.json").exists() and (run_dir / "news.json").exists()
