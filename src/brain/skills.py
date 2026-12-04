"""Run the day-trader skill scripts as subprocesses.

The skills are never imported, copied or edited: updating the pack stays a
`git pull` or a plugin update. `skills_dir()` finds them, first match wins:

    1. TRADER_SKILLS (a folder that holds trader-scanner/ and the rest)
    2. .claude/skills in the current folder (installed into the project)
    3. ~/.claude/skills (copied in, or installed by pasting the repo link into Claude)
    4. ~/.claude/plugins (installed with /plugin install), the newest copy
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


MARKER = Path("trader-scanner") / "scan.py"
PLUGIN_DEPTH = 5      # plugins/cache/<marketplace>/<plugin>/<version>/[skills/]trader-scanner


def candidates(home: Path | None = None, cwd: Path | None = None) -> list[tuple[str, Path]]:
    """Every place the skill pack could be, in the order `skills_dir` tries them."""
    home = home or Path.home()
    cwd = cwd or Path.cwd()
    out: list[tuple[str, Path]] = []
    if os.environ.get("TRADER_SKILLS"):
        out.append(("TRADER_SKILLS", Path(os.environ["TRADER_SKILLS"]).expanduser()))
    out.append(("project .claude/skills", cwd / ".claude" / "skills"))
    out.append(("~/.claude/skills", home / ".claude" / "skills"))
    plugins = home / ".claude" / "plugins"
    found = []
    for base in (plugins / "cache", plugins / "marketplaces"):
        if not base.is_dir():
            continue
        for dirpath, dirnames, _ in os.walk(base):
            depth = len(Path(dirpath).relative_to(base).parts)
            if (Path(dirpath) / MARKER).is_file():
                found.append(Path(dirpath))
                dirnames[:] = []
            elif depth >= PLUGIN_DEPTH:
                dirnames[:] = []
    found.sort(key=lambda d: (d / MARKER).stat().st_mtime, reverse=True)
    out += [("plugin", d) for d in found]
    return out


def skills_dir(home: Path | None = None, cwd: Path | None = None) -> Path:
    """The first candidate that holds the skill pack; ~/.claude/skills when none does, so the
    error names the usual place."""
    for _, d in candidates(home, cwd):
        if (d / MARKER).is_file():
            return d
    return (home or Path.home()) / ".claude" / "skills"


def script(skill: str, cwd: Path | None = None) -> Path:
    """The skill's script, looked up from `cwd` (the project folder, like `brain setup`)."""
    path = skills_dir(cwd=cwd) / SCRIPTS[skill]
    if not path.is_file():
        raise SkillError(
            "%s not found at %s. Install the day-trader skill pack "
            "(https://github.com/Jakeschincariol/day-trader-skill) or set TRADER_SKILLS; "
            "`uv run brain setup` checks everything." % (skill, path)
        )
    return path


def run(skill: str, args: list[str], cwd: Path, timeout: float = 900) -> Result:
    cmd = [sys.executable, str(script(skill, cwd)), *args]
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
