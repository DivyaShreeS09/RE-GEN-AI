"""Shared synthetic-data builders for intelligence, monitoring and work-order tests. Every value is invented."""
from datetime import datetime, timedelta, timezone

import pytest

from tests.facility_fixtures import calibrate, make_device, make_site, metric, obs, push

UTC = timezone.utc
SCHEDULE = [dict(name="Operating", days=["mon", "tue", "wed", "thu", "fri", "sat", "sun"], start="08:00", end="20:00")]
TARIFFS = [dict(resource="water", unit="kL", price_minor_per_unit=5000, valid_from="2020-01-01", source="fixture tariff"),
           dict(resource="electricity", unit="kWh", price_minor_per_unit=800, valid_from="2020-01-01", source="fixture tariff")]


def as_of_time():
    return (datetime.now(UTC) - timedelta(days=1)).replace(hour=5, minute=0, second=0, microsecond=0)


def feed(device, token, key, unit, series):
    """series: [(datetime, value)] posted in batches of 400."""
    for i in range(0, len(series), 400):
        response = push(device, token, [obs(key, at, value, unit) for at, value in series[i:i + 400]])
        assert response.status_code == 200 and not [r for r in response.json()["results"] if r["status"] == "rejected"], response.text


def quarter_hours(as_of, days):
    t = as_of - timedelta(days=days)
    while t <= as_of:
        yield t
        t += timedelta(minutes=15)


def is_open(t):
    return 8 <= t.hour < 20


def counter(as_of, days, rate):
    """Cumulative counter; rate(t) is the per-hour increment for the quarter hour starting at t."""
    total, out = 1000.0, []
    for t in quarter_hours(as_of, days):
        total += rate(t) / 4
        out.append((t, round(total, 4)))
    return out


def site_with(client, metrics, **cfg):
    site = make_site(client, facility_type="custom", timezone="UTC", schedules=SCHEDULE, tariffs=TARIFFS, **cfg)
    device, token = make_device(client, site, metrics)
    calibrate(client, device)
    return site, device, token




@pytest.fixture
def bulk_history(monkeypatch):
    monkeypatch.setenv("REGEN_DEVICE_OBSERVATIONS_PER_MIN", "1000000")
