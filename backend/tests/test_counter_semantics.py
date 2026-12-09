"""Cumulative counters: one set of reset, rollover, missing-reading and irregular-interval rules for uploads and meters.

Every expected total is worked out by hand in the scenario table, not computed by the code under test. Rules (hardware contract
section 4.6): an increase is consumption, including across a gap or a blank reading; a decrease at a documented rollover limit
adds the distance across the limit; any other decrease is a reset, and the reading since the reset is counted as a lower bound.
What the counter did before a reset is never estimated.
"""
from datetime import datetime, timedelta, timezone

import pandas as pd
import pytest

from core.data_processor import validate_water_df
from tests.facility_fixtures import make_device, make_site, metric, staff
from tests.intel_fixtures import bulk_history, feed  # noqa: F401  (bulk_history is a fixture)

UTC = timezone.utc
LIMIT = 1000

# name: (readings as (minutes after the first reading, counter value, None when the reading is blank), rollover limit, hand total)
SCENARIOS = {
    # 10 + 10, reset to 5 (counted since the reset), 10 + 10
    "reset": ([(0, 100), (60, 110), (120, 120), (180, 5), (240, 15), (300, 25)], None, 45),
    # 15 up to 995, then across the limit: (1000 - 995) + 10 = 15, then 15
    "rollover": ([(0, 980), (60, 995), (120, 10), (180, 25)], LIMIT, 45),
    # a decrease far from the limit is a reset even when the limit is known: 10, 5, 10
    "reset_not_near_limit": ([(0, 500), (60, 510), (120, 5), (180, 15)], LIMIT, 25),
    # the blank reading hides the hour 3 value; the counter's rise from 30 to 50 is still measured: 10 + 10 + 20
    "blank_reading": ([(0, 10), (60, 20), (120, 30), (180, None), (240, 50)], None, 40),
    # uneven spacing: 5 + 25 + 1
    "irregular": ([(0, 100), (30, 105), (180, 130), (195, 131)], None, 31),
    # a reset after a five-hour silence: 10, then 5 since the reset, then 4
    "reset_after_gap": ([(0, 100), (60, 110), (420, 5), (480, 9)], None, 19),
    # two resets: 10, 3, 5, then 2 since the second reset, then 2
    "two_resets": ([(0, 50), (60, 60), (120, 3), (180, 8), (240, 2), (300, 4)], None, 22),
}


def start():
    return (datetime.now(UTC) - timedelta(days=3)).replace(hour=0, minute=0, second=0, microsecond=0)


def meter_total(token_for, tenant, readings, limit):
    client = staff(token_for, tenant)
    site = make_site(client, facility_type="custom", timezone="Asia/Kolkata")
    extra = dict(counter_max=limit) if limit else {}
    device, token = make_device(client, site, [metric("main", "water_volume", "counter", expected_interval_s=3600, **extra)])
    first = start()
    feed(device, token, "main", "L", [(first + timedelta(minutes=m), v) for m, v in readings if v is not None])
    buckets = client.get("/v1/devices/%s/aggregates" % device, params=dict(
        metric="main", resolution="day", start=(first - timedelta(days=1)).isoformat(), end=(first + timedelta(days=2)).isoformat())).json()["buckets"]
    return sum(b["total"] or 0 for b in buckets)


def upload_total(readings, limit):
    first = start()
    rows = pd.DataFrame(dict(timestamp=[(first + timedelta(minutes=m)).isoformat() for m, _ in readings], meter_id="M1", zone="Z",
                             cumulative_liters=[v for _, v in readings]))
    if limit:
        rows["rollover_value"], rows["rollover_reference"] = limit, "fixture meter manual"
    frame, info = validate_water_df(rows)
    assert info["valid"], info["errors"]
    return float(frame["usage_liters"].sum()), info, frame


@pytest.mark.parametrize("name", list(SCENARIOS))
def test_meter_and_file_totals_equal_the_hand_calculation(token_for, bulk_history, name):  # noqa: F811
    readings, limit, expected = SCENARIOS[name]
    uploaded, _, _ = upload_total(readings, limit)
    assert uploaded == pytest.approx(expected)
    assert meter_total(token_for, "counter-" + name.replace("_", "-"), readings, limit) == pytest.approx(expected)


def test_a_reset_is_counted_once_flagged_and_never_compared_with_an_hour():
    readings, limit, _ = SCENARIOS["two_resets"]
    total, info, frame = upload_total(readings, limit)
    assert info["counter_resets"] == 2 and info["reset_quantity"] == 3 + 2
    after_reset = frame[frame["usage_liters"].isin([3.0, 2.0]) & frame["estimated"]]
    assert len(after_reset) == 2, "reset intervals must be marked estimated so that detection skips them"


def test_a_documented_rollover_is_not_a_reset():
    _, info, _ = upload_total(*SCENARIOS["rollover"][:2])
    assert info["counter_rollovers"] == 1 and info["counter_resets"] == 0
    _, info, _ = upload_total(*SCENARIOS["reset_not_near_limit"][:2])
    assert info["counter_rollovers"] == 0 and info["counter_resets"] == 1
