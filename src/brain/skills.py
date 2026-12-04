"""Run the day-trader skill scripts as subprocesses.

The skills are never imported, copied or edited: updating the pack stays a
`git pull`. Their folder is ~/.claude/skills unless TRADER_SKILLS says otherwise.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

SCRIPTS = {
    "scanner": "trader-scanner/scan.py",
    "news": "trader-news/news.py",
    "entry": "trader-entry/entry.py",
    "exit": "trader-exit/exit.py",
    "timemachine": "trader-timemachine/timemachine.py",
    "alerts": "trader-alerts/alerts.py",
    "analyst": "trader-analyst/facts.py",
    "pelosi": "trader-pelosi/ptr.py",
}


class SkillError(Exception):
    """A skill could not run or returned nothing usable. The message is the tool's own line."""


@dataclass
class Result:
    code: int
    stdout: str
    stderr: str

    def last_line(self) -> str:
        for text in (self.stderr, self.stdout):
            lines = [ln.strip() for ln in text.strip().splitlines() if ln.strip()]
            if lines:
                return lines[-1]
        return "exit code %d with no output" % self.code


def skills_dir() -> Path:
    return Path(os.environ.get("TRADER_SKILLS", "~/.claude/skills")).expanduser()


def script(skill: str) -> Path:
    path = skills_dir() / SCRIPTS[skill]
    if not path.is_file():
        raise SkillError(
            "%s not found at %s. Install the day-trader skill pack or set TRADER_SKILLS." % (skill, path)
        )
    return path


def run(skill: str, args: list[str], cwd: Path, timeout: float = 900) -> Result:
    cmd = [sys.executable, str(script(skill)), *args]
    try:
        p = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        raise SkillError("%s took longer than %d seconds" % (skill, timeout)) from None
    return Result(p.returncode, p.stdout, p.stderr)


def run_json(skill: str, args: list[str], cwd: Path, timeout: float = 900) -> tuple[int, dict]:
    """Run with --json and parse stdout. Exit code 1 often means "nothing found", so
    the caller gets the code; a SkillError is raised only when there is no JSON."""
    res = run(skill, [*args, "--json"], cwd, timeout)
    try:
        doc = json.loads(res.stdout)
    except ValueError:
        raise SkillError("%s: %s" % (skill, res.last_line())) from None
    if not isinstance(doc, dict):
        raise SkillError("%s returned JSON that is not an object" % skill)
    return res.code, doc
