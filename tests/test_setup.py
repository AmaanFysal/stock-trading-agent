import json
import os
import time

import pytest

from brain import congress, setup, skills


def _pack(d):
    for rel in skills.SCRIPTS.values():
        (d / rel).parent.mkdir(parents=True, exist_ok=True)
        (d / rel).write_text("")
    return d


@pytest.fixture(autouse=True)
def no_env(monkeypatch):
    monkeypatch.delenv("TRADER_SKILLS", raising=False)
    monkeypatch.delenv("SEC_USER_AGENT", raising=False)


def test_finds_skills_in_order(tmp_path, monkeypatch):
    home, proj = tmp_path / "home", tmp_path / "proj"
    proj.mkdir()
    assert skills.skills_dir(home, proj) == home / ".claude" / "skills"     # nothing installed: the usual place
    old = _pack(home / ".claude/plugins/cache/day-trader-skill/day-trader-skill/1.0.0")
    new = _pack(home / ".claude/plugins/cache/day-trader-skill/day-trader-skill/1.1.0/skills")
    os.utime(old / skills.MARKER, (time.time() - 100, time.time() - 100))
    assert skills.skills_dir(home, proj) == new                              # the newest plugin copy
    _pack(home / ".claude/skills")
    assert skills.skills_dir(home, proj) == home / ".claude/skills"          # copied in beats plugins
    _pack(proj / ".claude/skills")
    assert skills.skills_dir(home, proj) == proj / ".claude/skills"          # project beats home
    monkeypatch.setenv("TRADER_SKILLS", str(_pack(tmp_path / "custom")))
    assert skills.skills_dir(home, proj) == tmp_path / "custom"              # the env var beats all


def test_setup_reports_and_writes_the_user_agent(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("TRADER_SKILLS", str(tmp_path / "none"))
    monkeypatch.setattr(skills.Path, "home", lambda: tmp_path / "home")
    assert setup.main(tmp_path) == 1
    out = capsys.readouterr().out
    assert "MISSING  Day-trader skills" in out and "day-trader-skill" in out and "Not ready" in out
    (tmp_path / "trader").mkdir()
    (tmp_path / "trader/config.json").write_text(json.dumps({"paper": True}))
    assert setup.main(tmp_path, "nobody") == 2                               # no email: refused
    monkeypatch.setenv("TRADER_SKILLS", str(_pack(tmp_path / "pack")))
    assert setup.main(tmp_path, "Jane Doe jane@example.com") == 0
    cfg = json.loads((tmp_path / "trader/config.json").read_text())
    assert cfg == {"paper": True, "sec_user_agent": "Jane Doe jane@example.com"}
    assert "Ready." in capsys.readouterr().out


def test_congress_needs_pdftotext(tmp_path, monkeypatch):
    monkeypatch.setattr(congress, "has_pdftotext", lambda: False)
    with pytest.raises(skills.SkillError, match="pdftotext"):
        congress.scan(tmp_path, ["BE"], "2026-12-04", log=lambda *_: None)


def test_skills_are_found_from_the_project_folder(tmp_path, monkeypatch):
    monkeypatch.setattr(skills.Path, "home", lambda: tmp_path / "home")
    proj = tmp_path / "proj"
    _pack(proj / ".claude/skills")
    assert skills.script("scanner", proj) == proj / ".claude/skills" / skills.SCRIPTS["scanner"]
