"""Congress trades: House Periodic Transaction Reports (STOCK Act) that touch the run's tickers.

trader-pelosi lists the House Clerk's PTRs and reads each PDF into rows. The index has
no tickers, so finding "who traded BE" means reading every PTR in the window. A PTR
never changes once filed, so each one is read once and its rows are kept in
trader/state/ptr-rows/<doc_id>.json; later runs read only the new filings.

Facts only: a PTR is filed up to 45 days after the trade (sometimes later), amounts are
ranges, and the owner is often a spouse. Senate reports are not covered (the Senate site
needs a person to accept its terms first).
"""

from __future__ import annotations

import json
import shutil
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
from pathlib import Path
from typing import Callable

from . import skills

WINDOW_DAYS = 180          # filings in this window; trades in them can be up to ~45 days older
WORKERS = 4                # polite to the Clerk's server
CACHE = Path("trader/state/ptr-rows")
PDFS = Path("trader/state/ptr-pdfs")

Log = Callable[[str], None]


def _index(root: Path, since: str, years: list[int]) -> list[dict]:
    out: list[dict] = []
    for y in years:
        res = skills.run("pelosi", ["index", "--year", str(y), "--since", since, "--limit", "5000", "--json"],
                         root, timeout=120)
        try:
            rows = json.loads(res.stdout)
        except ValueError:
            raise skills.SkillError("pelosi index %d: %s" % (y, res.last_line())) from None
        out += rows if isinstance(rows, list) else []
    return out


def _read(root: Path, f: dict) -> dict:
    """One PTR's rows, from the cache or read now. Unreadable reports (scanned paper filings,
    a failed download) are cached as such, so they are not retried every run."""
    path = root / CACHE / ("%s.json" % f["doc_id"])
    try:
        return json.loads(path.read_text())
    except (OSError, ValueError):
        pass
    res = skills.run("pelosi", ["fetch", f["doc_id"], "--year", str(f["year"]), "--filed", f["filed"],
                                "--pdf-dir", str(root / PDFS), "--json"], root, timeout=90)
    try:
        doc = json.loads(res.stdout)
        rows = doc.get("rows") or []
        note = None if rows else "no rows read (a scanned paper filing, or an empty report)"
    except (ValueError, AttributeError):
        rows, note = [], "could not be read: %s" % res.last_line()
    rec = {"doc_id": f["doc_id"], "name": f.get("name"), "district": f.get("district"), "filed": f["filed"],
           "url": f.get("url"), "rows": rows, "note": note}
    if not note or not note.startswith("could not"):   # a network failure is retried next run
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(rec, indent=1) + "\n")
    return rec


def has_pdftotext() -> bool:
    return shutil.which("pdftotext") is not None


def scan(root: Path, tickers: list[str], today: str, log: Log = print, days: int = WINDOW_DAYS) -> dict:
    """Every House PTR filed in the last `days` days, read (cached), filtered to `tickers`."""
    if not has_pdftotext():   # without it every PTR reads as empty, and would be cached so
        raise skills.SkillError("pdftotext is not installed (brew install poppler); Congress trades skipped")
    since = (date.fromisoformat(today) - timedelta(days=days)).isoformat()
    years = sorted({int(since[:4]), int(today[:4])})
    filings = _index(root, since, years)
    new = [f for f in filings if not (root / CACHE / ("%s.json" % f["doc_id"])).exists()]
    if new:
        log("  reading %d new Congress filings (House PTRs; cached after the first read)..." % len(new))
    with ThreadPoolExecutor(WORKERS) as pool:
        reports = list(pool.map(lambda f: _read(root, f), filings))
    want = {t.upper() for t in tickers}
    trades: dict[str, list] = {t: [] for t in sorted(want)}
    for r in reports:
        for row in r["rows"]:
            t = (row.get("ticker") or "").upper()
            if t in want:
                trades[t].append({
                    "member": r["name"], "district": r["district"], "doc_id": r["doc_id"], "url": r["url"],
                    "filed": r["filed"], "owner": row.get("owner_name") or row.get("owner") or "member",
                    "type": row.get("type_name") or row.get("type"), "date": row.get("date"),
                    "amount": row.get("amount"), "asset": row.get("asset"),
                    "description": row.get("description"), "days_to_disclose": row.get("days_to_disclose"),
                    "late": bool(row.get("late")),
                })
    for t in trades:
        trades[t].sort(key=lambda x: (x["date"] or "", x["filed"]), reverse=True)
    unread = [{"doc_id": r["doc_id"], "member": r["name"], "filed": r["filed"], "url": r["url"], "note": r["note"]}
              for r in reports if r["note"]]
    return {"source": "House Clerk Periodic Transaction Reports (trader-pelosi)", "since": since, "to": today,
            "filings": len(reports), "unread": unread, "trades": trades,
            "note": ("Filed up to 45 days after the trade, amounts are ranges, and the owner is often a spouse. "
                     "Senate reports are not included.")}
