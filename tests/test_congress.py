import json
import shutil
from pathlib import Path

from brain import congress, report, skills

FIXTURE = Path(__file__).parent / "fixtures" / "run-orb"

INDEX = [
    {"doc_id": "20035143", "year": 2026, "filed": "2026-08-21", "name": "Hon. Nancy Pelosi", "district": "CA11",
     "url": "https://disclosures-clerk.house.gov/public_disc/ptr-pdfs/2026/20035143.pdf"},
    {"doc_id": "9116403", "year": 2026, "filed": "2026-11-10", "name": "Hon. Paper Filer", "district": "TN03",
     "url": "https://x/9116403.pdf"},
]
PTR = {"rows": [
    {"ticker": "BE", "owner": "SP", "owner_name": "spouse", "type_name": "purchase", "date": "2026-07-24",
     "amount": "$1,000,001 - $5,000,000", "asset": "Bloom Energy", "description": "Purchased 10,000 shares.",
     "days_to_disclose": 28, "late": False},
    {"ticker": "INTC", "owner": "SP", "owner_name": "spouse", "type_name": "purchase", "date": "2026-07-24",
     "amount": "$500,001 - $1,000,000", "asset": "Intel", "description": "Purchased 10,000 shares.",
     "days_to_disclose": 28, "late": False}]}


def _fake(calls):
    def run(skill, args, cwd, timeout=0):
        calls.append(args[:2])
        if args[0] == "index":
            return skills.Result(0, json.dumps(INDEX if args[2] == "2026" else []), "")
        doc = PTR if args[1] == "20035143" else {"rows": []}
        return skills.Result(0, json.dumps(doc), "")
    return run


def test_scan_filters_by_ticker_and_caches(tmp_path, monkeypatch):
    calls = []
    monkeypatch.setattr(skills, "run", _fake(calls))
    monkeypatch.setattr(congress, "has_pdftotext", lambda: True)
    d = congress.scan(tmp_path, ["be", "TSLA"], "2026-12-04", log=lambda *_: None)
    assert d["filings"] == 2 and len(d["unread"]) == 1                    # the paper filing
    assert [t["description"] for t in d["trades"]["BE"]] == ["Purchased 10,000 shares."]
    assert d["trades"]["TSLA"] == [] and "INTC" not in d["trades"]
    fetches = sum(1 for c in calls if c[0] == "fetch")
    congress.scan(tmp_path, ["BE"], "2026-12-04", log=lambda *_: None)
    assert sum(1 for c in calls if c[0] == "fetch") == fetches            # second run reads the cache


def test_report_shows_congress_trades(tmp_path, monkeypatch):
    monkeypatch.setattr(skills, "run", _fake([]))
    monkeypatch.setattr(congress, "has_pdftotext", lambda: True)
    run_dir = tmp_path / "runs" / "run"
    shutil.copytree(FIXTURE, run_dir)
    (run_dir / "congress.json").write_text(json.dumps(congress.scan(tmp_path, ["BE", "KLAC"], "2026-12-04",
                                                                    log=lambda *_: None)))
    text = " ".join(" ".join(p.extract_text() for p in __import__("pypdf").PdfReader(
        str(report.build(run_dir))).pages).split())
    assert "Congress trades (House filings 2026-06-07 to 2026-12-04)" in text
    assert "Nancy Pelosi (CA11)" in text and "Purchased 10,000 shares." in text
    assert "No House member disclosed a KLAC trade" in text
    assert "BE 1, AXON 0, KLAC 0" in text
    from brain import analysis
    ctx = analysis.context(run_dir)["tickers"][0]
    assert ctx["congress_trades"]["trades"][0]["member"] == "Hon. Nancy Pelosi"
