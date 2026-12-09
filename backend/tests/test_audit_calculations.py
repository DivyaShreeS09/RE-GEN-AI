"""Independent audit checks of calculations, written from first principles (not from the implementation's own helpers)."""
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import pytest

import core.hardware as hw
from core.intelligence import money

UTC = timezone.utc


def quarter_hours(start, count):
    cells = {}
    for i in range(count):
        cell = hw._empty()
        cell.update(n=1, delta=1.0, sum=1.0, min=1.0, max=1.0)
        cells[start + timedelta(minutes=15 * i)] = cell
    return cells


def test_hourly_buckets_keep_both_hours_of_a_dst_fall_back():
    zone = ZoneInfo("America/New_York")           # 2026-11-01 has 25 local hours
    folded = hw.fold(quarter_hours(datetime(2026, 11, 1, 4, 0, tzinfo=UTC), 25 * 4), "hour", zone)
    assert len(folded) == 25
    assert all(cell["delta"] == 4.0 for cell in folded.values())          # was 8.0 for the repeated 01:00 hour
    assert sum(cell["delta"] for cell in folded.values()) == 100.0


def test_hourly_buckets_skip_the_missing_hour_of_a_dst_spring_forward():
    zone = ZoneInfo("America/New_York")           # 2026-03-08 has 23 local hours
    folded = hw.fold(quarter_hours(datetime(2026, 3, 8, 5, 0, tzinfo=UTC), 23 * 4), "hour", zone)
    assert len(folded) == 23 and sum(cell["delta"] for cell in folded.values()) == 92.0


def test_daily_totals_on_a_dst_day_cover_25_hours_once():
    zone = ZoneInfo("America/New_York")
    folded = hw.fold(quarter_hours(datetime(2026, 11, 1, 4, 0, tzinfo=UTC), 25 * 4), "day", zone)
    assert [c["delta"] for c in folded.values()] == [100.0]


def test_half_hour_offset_zone_buckets_align_to_local_hours():
    zone = ZoneInfo("Asia/Kolkata")               # UTC+5:30, no DST
    folded = hw.fold(quarter_hours(datetime(2026, 1, 1, 0, 0, tzinfo=UTC), 8), "hour", zone)
    assert [(k.strftime("%H:%M"), c["delta"]) for k, c in folded.items()] == [("05:00", 2.0), ("06:00", 4.0), ("07:00", 2.0)]


@pytest.mark.parametrize("previous,current,maximum,step,flag", [
    (100, 130, None, 30, None),
    (100, 100, None, 0, None),
    (950, 20, 1000, 70, "rollover"),          # wrapped: (1000-950)+20
    (500, 20, 1000, 20, "counter_reset"),     # not near the maximum: a reset, restart assumed at zero
    (500, 20, None, 20, "counter_reset"),
])
def test_counter_differences_resets_and_rollover(previous, current, maximum, step, flag):
    assert hw.counter_step(previous, current, maximum) == (step, flag)


def test_a_reset_is_never_reported_as_negative_consumption():
    assert hw.counter_step(1000.0, 3.0)[0] >= 0


CONFIG = dict(currency="INR", tariffs=[
    dict(resource="electricity", unit="kWh", price_minor_per_unit=700, valid_from="2026-01-01", valid_to="2026-06-30", source="bill A"),
    dict(resource="electricity", unit="kWh", price_minor_per_unit=800, valid_from="2026-07-01", valid_to=None, source="bill B"),
    dict(resource="water", unit="kL", price_minor_per_unit=5000, valid_from="2026-01-01", valid_to=None, source="bill W"),
])


def test_tariff_validity_boundaries_are_inclusive_and_dated():
    assert money(CONFIG, "electricity", date(2026, 6, 30), 10, "kWh")["amount"] == 70.0
    assert money(CONFIG, "electricity", date(2026, 7, 1), 10, "kWh")["amount"] == 80.0
    assert money(CONFIG, "electricity", date(2025, 12, 31), 10, "kWh")["status"] == "insufficient_data"


def test_water_money_converts_litres_to_the_tariff_unit():
    assert money(CONFIG, "water", date(2026, 3, 1), 2000, "L")["amount"] == 100.0      # 2 kL x 50.00


def test_money_never_claims_verification():
    assert money(CONFIG, "electricity", date(2026, 3, 1), 1, "kWh")["kind"] == "projected_not_verified"
    assert money(dict(CONFIG, tariffs=[]), "electricity", date(2026, 3, 1), 1, "kWh")["status"] == "insufficient_data"


# ---------------------------------------------------------------- live intelligence cache (performance, audit 5)
def test_live_intelligence_cache_is_single_flight_expiring_and_keyed(monkeypatch):
    import threading
    import time
    from core import intelligence
    monkeypatch.setenv("REGEN_INTEL_CACHE_TTL_S", "0.4")
    intelligence._CACHE.clear()
    calls, gate = [], threading.Event()

    def compute():
        calls.append(1)
        gate.wait(2)
        return {"n": len(calls)}
    results = []
    threads = [threading.Thread(target=lambda: results.append(intelligence._cached(("t", "s", 1, 14, ("water",)), compute))) for _ in range(8)]
    [t.start() for t in threads]
    time.sleep(0.1)
    gate.set()
    [t.join() for t in threads]
    assert len(calls) == 1 and all(r == {"n": 1} for r in results)        # eight concurrent requests, one computation
    assert intelligence._cached(("t", "s", 1, 14, ("water",)), compute) == {"n": 1}
    assert intelligence._cached(("t", "s", 2, 14, ("water",)), compute) == {"n": 2}    # new config version, new key
    assert intelligence._cached(("other", "s", 1, 14, ("water",)), compute) == {"n": 3}  # tenants never share entries
    intelligence._CACHE.clear()


def test_stale_entry_is_served_while_one_background_refresh_runs(monkeypatch):
    import threading
    import time
    from core import intelligence
    monkeypatch.setenv("REGEN_INTEL_CACHE_TTL_S", "0.2")
    intelligence._CACHE.clear()
    release, calls = threading.Event(), []

    def compute():
        calls.append(1)
        if len(calls) > 1:
            release.wait(3)
        return {"n": len(calls)}
    key = ("t", "swr", 1, 14, ("water",))
    assert intelligence._cached(key, compute) == {"n": 1}
    time.sleep(0.3)                                                   # past the TTL, within STALE_FACTOR x TTL
    started = time.perf_counter()
    answers = [intelligence._cached(key, compute) for _ in range(5)]
    assert time.perf_counter() - started < 0.5 and all(a == {"n": 1} for a in answers)    # nobody waited
    time.sleep(0.1)
    assert len(calls) == 2                                            # exactly one background refresh
    release.set()
    time.sleep(0.1)                                                   # refreshed entry is younger than the TTL again
    assert intelligence._cached(key, compute) == {"n": 2}             # the refreshed value replaced the stale one
    time.sleep(0.2 * intelligence.STALE_FACTOR + 0.2)                 # beyond the stale bound: computed synchronously again
    assert intelligence._cached(key, compute)["n"] == 3
    intelligence._CACHE.clear()


def test_cache_disabled_and_historical_requests_are_never_cached(monkeypatch):
    from core import intelligence
    monkeypatch.setenv("REGEN_INTEL_CACHE_TTL_S", "0")
    calls = []
    assert intelligence._cached("k", lambda: calls.append(1) or len(calls)) == 1
    assert intelligence._cached("k", lambda: calls.append(1) or len(calls)) == 2


def test_cached_route_still_enforces_site_authorization(token_for, monkeypatch):
    from fastapi.testclient import TestClient
    from main import app
    from tests.facility_fixtures import make_site
    monkeypatch.setenv("REGEN_INTEL_CACHE_TTL_S", "60")
    owner = TestClient(app, headers={"Authorization": token_for("cache-a", "admin")})
    site = make_site(owner, name="Cache auth")
    assert owner.get("/v1/sites/%s/intelligence" % site).status_code == 200           # warms the cache
    stranger = TestClient(app, headers={"Authorization": token_for("cache-b", "admin")})
    assert stranger.get("/v1/sites/%s/intelligence" % site).status_code == 404          # another tenant cannot read it
    scoped = TestClient(app, headers={"Authorization": token_for("cache-a", "staff", sites=["othersite"])})
    assert scoped.get("/v1/sites/%s/intelligence" % site).status_code == 404            # out-of-scope member cannot read it


def test_a_reading_accepted_with_a_slightly_fast_clock_is_visible_in_the_default_query(token_for):
    """Readings up to the accepted clock tolerance ahead of the server are stored, so the default 'latest' query must show them."""
    from tests.facility_fixtures import UTC, make_device, make_site, metric, obs, push
    from fastapi.testclient import TestClient
    from main import app
    client = TestClient(app, headers={"Authorization": token_for("tolerance", "admin")})
    site = make_site(client, "Tolerance")
    device, token = make_device(client, site, [metric("water", "water_volume", "counter")])
    ahead = datetime.now(UTC) + timedelta(seconds=90)
    assert push(device, token, [obs("water", ahead, 5, "L")]).json()["accepted"] == 1
    rows = client.get("/v1/devices/%s/observations" % device, params=dict(metric="water")).json()["observations"]
    assert len(rows) == 1


def test_slow_evaluations_stay_fresh_in_proportion_to_their_cost():
    from core import intelligence
    assert intelligence._lifetime(30, 0.4) == 30          # quick results follow the configured TTL
    assert intelligence._lifetime(30, 2.0) == 30
    assert intelligence._lifetime(30, 18.0) == 180        # ten times the build time
    assert intelligence._lifetime(30, 90.0) == 300        # never beyond five minutes
    assert intelligence._lifetime(0.2, 0.5) == 0.2
