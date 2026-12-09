"""Behaviour of the shared baseline rule: confirmation, release, gaps, thin weekend history and daily totals."""
from datetime import datetime, timedelta

from core.detection import context_key, scan

MONDAY = datetime(2026, 10, 5)
TEST_DAY = MONDAY + timedelta(days=14)


def context(start, cell):
    return context_key(None, start)


def history(days=14, value=100.0, keep=lambda at: True):
    stamps = (MONDAY + timedelta(hours=h) for h in range(24 * days))
    return {at: dict(value=value) for at in stamps if keep(at)}


def flagged(extra, cells=None):
    cells = history() if cells is None else cells
    cells.update({TEST_DAY + timedelta(hours=hour): dict(value=value) for hour, value in extra.items()})
    verdicts = scan(cells, context)
    return {int((at - TEST_DAY).total_seconds() // 3600): v for at, v in verdicts.items() if at >= TEST_DAY and v["abnormal"]}


def test_one_moderately_high_hour_is_not_reported_but_two_are():
    assert flagged({9: 150, 10: 100}) == {}
    found = flagged({9: 150, 10: 150})
    assert sorted(found) == [9, 10]
    assert {v["confirmed_at"] for v in found.values()} == {TEST_DAY + timedelta(hours=10)}


def test_double_the_usual_level_is_reported_at_once():
    assert sorted(flagged({9: 200, 10: 100})) == [9]


def test_a_reported_run_continues_until_it_falls_below_half_the_threshold():
    # Usual 100, threshold +35, release +17.5.
    assert sorted(flagged({9: 150, 10: 150, 11: 120, 12: 110, 13: 120})) == [9, 10, 11]


def test_unmeasured_time_neither_confirms_nor_continues_a_run():
    assert flagged({9: 150, 11: 150}) == {}
    assert sorted(flagged({9: 150, 10: 150, 12: 120})) == [9, 10]


def test_consumption_accumulated_across_a_gap_is_not_judged():
    cells = history()
    cells[TEST_DAY] = dict(value=900.0, lump=True)
    assert TEST_DAY not in scan(cells, context)


def test_a_weekend_without_its_own_history_borrows_the_same_hour_of_other_days():
    saturday = MONDAY + timedelta(days=12, hours=9)            # only one earlier weekend: two samples for this hour
    cells = history(days=12)
    cells[saturday] = dict(value=250.0)
    verdict = scan(cells, context)[saturday]
    assert verdict["abnormal"] and verdict["median"] == 100 and verdict["samples"] >= 4


def test_too_little_history_judges_nothing():
    assert scan(history(days=3), context) == {}


def test_daily_totals_are_judged_one_by_one():
    cells = {MONDAY + timedelta(days=d): dict(value=100.0) for d in range(28)}
    cells[MONDAY + timedelta(days=28)] = dict(value=130.0)
    verdicts = scan(cells, lambda start, cell: context_key(None, start, hourly=False), lookback=timedelta(days=28), hourly=False)
    assert verdicts[MONDAY + timedelta(days=28)]["abnormal"]
    assert not any(v["abnormal"] for at, v in verdicts.items() if at < MONDAY + timedelta(days=28))
