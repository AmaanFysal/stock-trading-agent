from brain import outcome

PLAN = {"date": "2026-12-04", "entry": 100.0, "entry_time": "11:30 AM", "stop": 98.0, "target": 104.0,
        "risk_per_share": 2.0, "flat_by": "15:55"}


def _bars(*rows):
    return {"bars": [{"t": "2026-12-04 %s" % t, "o": o, "h": h, "l": lo, "c": c, "v": 1} for t, o, h, lo, c in rows]}


def test_bars_before_entry_are_ignored():
    b = _bars(("11:25", 100, 101, 90, 100), ("11:30", 100, 101, 99, 100.5))
    a = outcome.actual(PLAN, b)
    assert a["status"] == "open" and a["bars_seen"] == 1 and a["R"] == 0.25


def test_stop_then_back_above_is_still_a_stop():
    b = _bars(("11:30", 100, 101, 99, 100), ("15:00", 99, 99.5, 97.5, 98.5), ("15:05", 98.5, 101, 98.5, 100))
    a = outcome.actual(PLAN, b)
    assert (a["status"], a["bar"], a["price"], a["R"]) == ("stop", "15:00", 98.0, -1.0)
    assert "the stop was hit at 98.00 (-1.00R)" in outcome.sentence(a)
    assert outcome.short(a) == "stop 3:00 PM -1.00R"


def test_gap_through_the_stop_fills_at_the_open():
    a = outcome.actual(PLAN, _bars(("11:30", 97, 97.5, 96, 97)))
    assert a["price"] == 97 and a["R"] == -1.5


def test_target_and_both_in_one_bar():
    assert outcome.actual(PLAN, _bars(("12:00", 101, 104.5, 100.5, 104)))["R"] == 2.0
    a = outcome.actual(PLAN, _bars(("12:00", 101, 105, 97, 100)))
    assert a["status"] == "both" and a["R"] is None


def test_flat_by_marks_the_last_bar_and_ignores_later_bars():
    b = _bars(("11:30", 100, 101, 99, 100), ("15:50", 101, 102, 100, 101), ("15:55", 101, 110, 90, 101))
    a = outcome.actual(PLAN, b)
    assert a["status"] == "flat_by" and a["R"] == 0.5


def test_nothing_after_entry():
    assert outcome.actual(PLAN, _bars(("11:25", 100, 101, 99, 100))) is None
    assert outcome.actual(None, _bars(("11:30", 100, 101, 99, 100))) is None
