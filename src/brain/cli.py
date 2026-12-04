"""`brain run` chains the skills and builds the PDF; `brain report RUN_DIR` rebuilds the PDF offline."""

from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path

from . import analysis, pipeline, skills


def _open(path: Path) -> None:
    if sys.platform == "darwin":
        subprocess.run(["open", str(path)], check=False)


def _report(run_dir: Path, open_pdf: bool) -> Path:
    from . import report  # heavy imports only when needed

    pdf = report.build(run_dir)
    print("Wrote %s" % pdf)
    if open_pdf:
        _open(pdf)
    return pdf


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="brain", description=__doc__)
    sub = ap.add_subparsers(dest="cmd", required=True)

    r = sub.add_parser("run", help="scan, research the top tickers, build the PDF")
    r.add_argument("names", nargs="*", help="tickers to research on their own, e.g. BE TSLA "
                   "(same as --symbols BE,TSLA --tickers BE,TSLA)")
    r.add_argument("--tickers", default="", help="always include these, comma separated (e.g. BE,TSLA)")
    r.add_argument("--top", type=int, default=5, help="scanner hits to research besides --tickers (default 5)")
    g = r.add_mutually_exclusive_group()
    g.add_argument("--symbols", help="scan only these tickers instead of the full universe (fast)")
    g.add_argument("--watchlist", help="scan only the tickers in this file")
    r.add_argument("--mode", choices=["orb", "daily"], help="override the mode picked from the clock")
    r.add_argument("--max-confirm", type=int, help="ORB stage-2 charts to confirm (scanner default 200; 0 = all)")
    r.add_argument("--no-open", action="store_true", help="do not open the PDF when done")
    r.add_argument("--root", default=".", help="project folder holding trader/ and runs/ (default .)")

    p = sub.add_parser("report", help="rebuild report.pdf from a saved run, no network")
    p.add_argument("run_dir", help="a runs/<stamp> folder, or 'latest'")
    p.add_argument("--no-open", action="store_true")

    s = sub.add_parser("setup", help="check the skills, pdftotext and SEC User-Agent; say what is missing")
    s.add_argument("--sec-user-agent", help='write "Your Name you@example.com" to trader/config.json')
    s.add_argument("--root", default=".", help="project folder (default .)")

    c = sub.add_parser("context", help="print a run's facts and news as JSON (for the news check)")
    c.add_argument("run_dir", nargs="?", default="latest", help="a runs/<stamp> folder, or 'latest' (default)")

    a = ap.parse_args(argv)
    try:
        if a.cmd == "setup":
            from . import setup
            return setup.main(Path(a.root).resolve(), a.sec_user_agent)
        if a.cmd == "run":
            tickers = [t for t in a.tickers.split(",") if t.strip()]
            names = [n.strip().upper() for arg in a.names for n in arg.split(",") if n.strip()]
            if names and (a.symbols or a.watchlist):
                ap.error("give tickers by name or with --symbols/--watchlist, not both")
            symbols = a.symbols or (",".join(names) if names else None)
            tickers = names + [t for t in tickers if t.strip().upper() not in names]
            run_dir = pipeline.run(Path(a.root), tickers=tickers, top=a.top, symbols=symbols,
                                   watchlist=a.watchlist, mode=a.mode, max_confirm=a.max_confirm)
            _report(run_dir, not a.no_open)
        elif a.cmd == "context":
            import json

            print(json.dumps(analysis.context(analysis.resolve(a.run_dir)), indent=2))
        else:
            _report(analysis.resolve(a.run_dir), not a.no_open)
    except (skills.SkillError, FileNotFoundError) as e:
        print("Stopped: %s" % e, file=sys.stderr)
        return 1
    return 0
