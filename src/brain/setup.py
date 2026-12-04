"""`brain setup`: check everything a run needs and say exactly what is missing.

Required: Python 3.13 (uv provides it) and the day-trader skill pack.
Optional: pdftotext (Congress trades) and an SEC User-Agent (SEC filings and numbers).
`--sec-user-agent "Name you@example.com"` writes the User-Agent into trader/config.json.
"""

from __future__ import annotations

import json
import os
import shutil
import sys
from pathlib import Path

from . import skills

PACK = "https://github.com/Jakeschincariol/day-trader-skill"
CONFIG = Path("trader/config.json")


def _config(root: Path) -> dict:
    try:
        doc = json.loads((root / CONFIG).read_text())
        return doc if isinstance(doc, dict) else {}
    except (OSError, ValueError):
        return {}


def write_user_agent(root: Path, ua: str) -> Path:
    """Set sec_user_agent in trader/config.json, keeping every other key."""
    path = root / CONFIG
    doc = _config(root)
    doc["sec_user_agent"] = ua.strip()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(doc, indent=2) + "\n")
    return path


def checks(root: Path) -> list[dict]:
    """One row per check: name, ok, required, detail, fix."""
    out = []
    py = sys.version_info
    out.append({"name": "Python", "ok": py >= (3, 13), "required": True,
                "detail": "%d.%d.%d" % py[:3], "fix": "install uv (https://docs.astral.sh/uv/) and run `uv sync`"})

    d = skills.skills_dir(cwd=root)
    missing = [name for name, rel in skills.SCRIPTS.items() if not (d / rel).is_file()]
    where = next((label for label, c in skills.candidates(cwd=root) if c == d), "not found")
    out.append({"name": "Day-trader skills", "ok": not missing, "required": True,
                "detail": ("%s (%s)" % (d, where)) if not missing else "missing in %s: %s" % (d, ", ".join(missing)),
                "fix": "paste `%s` into Claude Code and say \"install skill\", or: git clone %s.git && "
                       "cp -r day-trader-skill/trader-* ~/.claude/skills/" % (PACK, PACK)})

    pdf = shutil.which("pdftotext")
    out.append({"name": "pdftotext (Congress trades)", "ok": bool(pdf), "required": False,
                "detail": pdf or "not on PATH: Congress trades are skipped",
                "fix": "brew install poppler (macOS) or sudo apt install poppler-utils (Linux)"})

    ua = (os.environ.get("SEC_USER_AGENT") or _config(root).get("sec_user_agent") or "").strip()
    ok = "@" in ua and len(ua.split()) >= 2
    out.append({"name": "SEC User-Agent (SEC filings and numbers)", "ok": ok, "required": False,
                "detail": "set" if ok else "not set: SEC filings and reported numbers are skipped",
                "fix": 'uv run brain setup --sec-user-agent "Your Name you@example.com" '
                       "(the SEC asks every client for a name and email)"})
    return out


def main(root: Path, sec_user_agent: str | None = None) -> int:
    if sec_user_agent:
        if "@" not in sec_user_agent or len(sec_user_agent.split()) < 2:
            print('The SEC User-Agent needs a name and an email, e.g. "Jane Doe jane@example.com".')
            return 2
        print("Wrote sec_user_agent to %s" % write_user_agent(root, sec_user_agent))
    rows = checks(root)
    for r in rows:
        mark = "OK     " if r["ok"] else ("MISSING" if r["required"] else "OPTIONAL")
        print("%-8s %s: %s" % (mark, r["name"], r["detail"]))
        if not r["ok"]:
            print("         fix: %s" % r["fix"])
    bad = [r for r in rows if r["required"] and not r["ok"]]
    print()
    if bad:
        print("Not ready: fix the MISSING lines above, then run `uv run brain setup` again.")
        return 1
    print("Ready. Try `uv run brain run BE`, or `/brain-report BE` in Claude Code from this folder.")
    return 0
