"""Hand-calculated checks of measurement coverage and derived figures. Expected numbers are worked out in the comments from
first principles, not by calling the formula under test."""
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

import core.hardware as hw
from core.database import engine
from agents.impact_agent import analyze_impact
from agents.regen_score_agent import compute_regen_score
from agents.waste_agent import analyze_waste_batch
from core.market_valuation import enrich_pathways, value_pathway
from core.reports import intensity
from core.units import normalize
from tests.facility_fixtures import calibrate, make_device, make_site, metric, obs, push, staff
from tests.intel_fixtures import bulk_history  # noqa: F401  (raises the per-device observation limit)

UTC = timezone.utc
DAY = datetime(2026, 4, 14, tzinfo=UTC)
COUNTER = dict(key="m", quantity="water_volume", kind="counter", expected_interval_s=900)
INTERVAL = dict(key="m", quantity="water_volume", kind="interval", expected_interval_s=900)


def summarise(defn, rows, start=DAY, end=DAY + timedelta(days=1)):
    rows = [(value, at, []) if len(r) == 2 else r for r in rows for value, at in [(r[0], r[1])]]
    previous = [r for r in rows if r[1] < start]
    current = [r for r in rows if r[1] >= start]
    buckets = hw.compute_buckets(defn, (previous[-1][0], previous[-1][1]) if previous else None, current, start, end, end + timedelta(days=1))
    return hw.period_summary(buckets, defn["kind"], start, end)


def cumulative(start, quarters, step=1.0, base=500.0):
    """A meter that advances `step` every 15 minutes: readings at start + 0, 15, ... 15*quarters minutes."""
    return [(base + step * i, start + timedelta(minutes=15 * i)) for i in range(quarters + 1)]


def test_a_fully_measured_day_is_complete():
    result = summarise(COUNTER, cumulative(DAY, 96))                       # 96 quarter hours x 1 L
    assert (result["total"], result["status"], result["coverage"]) == (96.0, "complete", 1.0)


def test_a_counter_outage_is_partial_even_though_the_register_kept_counting():
    rows = [r for r in cumulative(DAY, 96) if not DAY + timedelta(hours=10) < r[1] < DAY + timedelta(hours=14)]
    result = summarise(COUNTER, rows)                                       # 10:00 -> 14:00 unmeasured: 20 of 24 hours evidenced
    assert result["status"] == "partial" and result["coverage"] == pytest.approx(20 / 24, abs=1e-4)
    assert result["total"] == 96.0                                          # the register difference is still what it is


def test_missing_interval_amounts_are_not_treated_as_zero_consumption():
    rows = [(1.0, DAY + timedelta(minutes=15 * i)) for i in range(1, 97) if not 40 < i < 56]   # 15 of 96 amounts lost
    result = summarise(INTERVAL, rows)
    assert (result["total"], result["status"]) == (81.0, "partial")
    assert result["coverage"] == pytest.approx(81 / 96, abs=1e-4)


def test_no_readings_means_no_total_not_zero():
    assert summarise(COUNTER, []) | {} == dict(total=None, status="unavailable", coverage=0.0, resets=0, flags=[], observations=0)


@pytest.mark.parametrize("day,hours", [(date(2026, 11, 1), 25), (date(2026, 3, 8), 23), (date(2026, 4, 14), 24)])
def test_local_day_length_follows_daylight_saving(day, hours):
    zone = ZoneInfo("America/New_York")
    start, end = hw.day_bounds(day, zone)
    assert (end - start) == timedelta(hours=hours)
    full = summarise(COUNTER, cumulative(start, hours * 4), start, end)
    assert (full["total"], full["status"]) == (hours * 4.0, "complete")
    short = summarise(COUNTER, cumulative(start, (hours - 1) * 4), start, end)      # the last hour never arrived
    assert short["status"] == "partial" and short["coverage"] == pytest.approx((hours - 1) / hours, abs=1e-4)


def test_irregular_but_continuous_sampling_is_complete():
    minutes = [0, 7, 29, 31, 60, 75, 104, 120]                              # never more than 30 min (the hold) apart
    rows = [(float(m), DAY + timedelta(minutes=m)) for m in minutes]
    result = summarise(COUNTER, rows, DAY, DAY + timedelta(hours=2))
    assert (result["total"], result["status"]) == (120.0, "complete")


def test_a_reset_is_partial_and_a_rollover_is_estimated():
    rows = cumulative(DAY, 96)
    rows[50:] = [(v - 540.0, at) for v, at in rows[50:]]                    # register falls back at 12:30
    reset = summarise(COUNTER, rows)
    assert reset["status"] == "partial" and reset["resets"] == 1 and reset["total"] >= 0
    rolling = [((990.0 + i) % 1000, DAY + timedelta(minutes=15 * i)) for i in range(97)]
    wrapped = summarise(dict(COUNTER, counter_max=1000), rolling)
    assert (wrapped["total"], wrapped["status"]) == (96.0, "estimated")


def test_a_stale_stored_reset_flag_does_not_change_the_aggregate():
    # a late reading can make the stored flag on its successor out of date; totals come from the values themselves
    rows = [(v, at, ["counter_reset"] if i == 10 else []) for i, (v, at) in enumerate(cumulative(DAY, 96))]
    day = summarise(COUNTER, rows)
    assert (day["total"], day["status"], day["resets"]) == (96.0, "complete", 0)


def test_conflicting_observations_make_the_total_an_estimate():
    rows = [(v, at, ["conflicting_resend"] if i == 30 else []) for i, (v, at) in enumerate(cumulative(DAY, 96))]
    previous_and_rows = hw.compute_buckets(COUNTER, None, rows, DAY, DAY + timedelta(days=1), DAY + timedelta(days=2))
    assert hw.period_summary(previous_and_rows, "counter", DAY, DAY + timedelta(days=1))["status"] == "estimated"


@pytest.mark.parametrize("quantity,unit,value,expected", [
    ("water_volume", "gal", 1000, 3785.411784),       # US liquid gallon = 231 cubic inches x (2.54 cm)^3
    ("water_volume", "m3", 2.5, 2500),
    ("water_flow", "m3/h", 6, 100),                   # 6000 L / 60 min
    ("water_flow", "L/s", 2, 120),
    ("electricity_energy", "MWh", 1.5, 1500),
    ("electricity_power", "W", 2500, 2.5),
    ("temperature", "degF", 212, 100),
    ("temperature", "K", 273.15, 0),
    ("waste_weight", "t", 0.75, 750),
    ("runtime", "h", 1.5, 5400),
])
def test_unit_conversions(quantity, unit, value, expected):
    assert normalize(quantity, unit, value) == pytest.approx(expected, abs=1e-9)


def test_incompatible_units_are_refused():
    for quantity, unit in (("water_volume", "kWh"), ("electricity_energy", "kW"), ("tank_level_pct", "L")):
        with pytest.raises(ValueError):
            normalize(quantity, unit, 1)


def test_intensity_needs_a_positive_sourced_denominator_and_a_complete_total():
    totals = [dict(resource="electricity", unit="kWh", total=700.0, status="complete"),
              dict(resource="water", unit="L", total=900.0, status="partial")]
    ok = intensity(dict(operating_context=dict(denominator="room", value=50, source="register")), totals, 7)
    assert ok["items"][0]["value"] == 2.0                                   # 700 kWh / 50 rooms / 7 days
    assert ok["items"][1]["value"] is None and ok["items"][1]["status"] == "unavailable"
    for context in (dict(denominator="room", value=0, source="x"), {}):
        assert intensity(dict(operating_context=context), totals, 7)["status"] == "unavailable"


def score_inputs(litres, kwh):
    return (dict(total_wasted_liters=litres), dict(total_wasted_kwh=kwh), dict(sustainability_score=62),
            dict(ranked_actions=[dict(urgency=6, feasibility=8)]), dict(status="analyzed", circularity_score=80))


def test_regen_score_arithmetic():
    # sub-scores: waste 80; water 100-500/10=50; energy 100-200/5=60; co2 62; urgency 100-6*10=40; feasibility 8*10=80
    # potential = .20*80 + .20*50 + .20*60 + .15*62 + .15*40 + .10*80 = 16+10+12+9.3+6+8 = 61.3
    # current   = .20*55 + .20*30 + .20*40 + .15*47 + .15*25 + .10*70 = 11+6+8+7.05+3.75+7 = 42.8
    result = compute_regen_score(*score_inputs(500, 200))
    assert (result["after_score"], result["before_score"], result["improvement"]) == (61.3, 42.8, 18.5)
    assert sum(result["methodology"]["weights"].values()) == pytest.approx(1.0)


def test_regen_sub_scores_stay_within_0_to_100_for_large_losses():
    result = compute_regen_score(*score_inputs(50_000, 9_000))
    assert result["score_breakdown"]["water_saving_potential"] == 0 and result["score_breakdown"]["energy_saving_potential"] == 0
    # potential = 16 + 0 + 0 + 9.3 + 6 + 8 = 39.3
    assert result["after_score"] == 39.3 and 0 <= result["before_score"] <= result["after_score"]


def test_impact_arithmetic():
    result = analyze_impact(1000, 100, 0, weekly_demo=True, water_rate=0.05, energy_rate=9)
    assert (result["water_co2_saved_kg"], result["energy_co2_saved_kg"], result["total_co2_saved_kg"]) == (1.0, 82.0, 83.0)
    assert result["total_financial_benefit_inr"] == 950.0                   # 1000 L x 0.05 + 100 kWh x 9
    assert result["trees_equivalent"] == 3.7                                # 83 kg / 100 x 4.5
    assert result["annual_projections"]["trees_equivalent"] == 194          # 83 x 52 / 100 x 4.5 = 194.22
    assert result["annual_projections"]["energy_kwh"] == 5200
    assert "Rs. 900 " in next(g for g in result["sdg_alignment"] if g["goal"] == "7")["contribution"]


# ------------------------------------------------------------------------------ through the API
def midnight(days_ago):
    return datetime.now(UTC).replace(hour=0, minute=0, second=0, microsecond=0) - timedelta(days=days_ago)


def post(device, token, key, unit, rows):
    for i in range(0, len(rows), 400):
        response = push(device, token, [obs(key, at, value, unit) for value, at in rows[i:i + 400]])
        assert response.status_code == 200 and response.json()["rejected"] == 0, response.text


def test_water_balance_report_status_and_outage_backlog(token_for, bulk_history):  # noqa: F811
    client = staff(token_for, "derive")
    site = make_site(client, facility_type="custom", timezone="UTC", operating_context=dict(denominator="resident", value=10, source="roll"))
    main, main_token = make_device(client, site, [metric("water", "water_volume", "counter", expected_interval_s=900)], name="Main")
    reference = "%s:water" % main
    kids = [make_device(client, site, [metric("water", "water_volume", "counter", expected_interval_s=900, parent=reference)], name="Child %d" % i)
            for i in range(2)]
    for device, _ in [(main, main_token)] + kids:
        calibrate(client, device)
    start = midnight(3)
    post(main, main_token, "water", "L", cumulative(start, 192, step=3.0))      # 3 L per quarter hour for two days = 576 L
    for device, token in kids:
        post(device, token, "water", "L", cumulative(start, 192, step=1.0))     # 192 L each
    as_of = (start + timedelta(days=2)).isoformat()
    water = client.get("/v1/sites/%s/intelligence/water" % site, params=dict(as_of=as_of, days=3)).json()["water"]
    balance = water["water_balance"][0]
    # main - children = 1 L per quarter hour; 1/3 of what entered is unaccounted
    assert balance["unaccounted_pct"] == pytest.approx(33.33, abs=0.01) and balance["unaccounted_l"] == pytest.approx(balance["hours"] * 4.0)
    assert water["by_source_l"] == {"unassigned": 576.0}                         # child meters are not added again
    params = dict(start=start.date().isoformat(), end=(start + timedelta(days=1)).date().isoformat())
    report = client.get("/v1/sites/%s/report" % site, params=params).json()
    total = report["consumption"]["site_totals"][0]
    assert (total["total"], total["status"], total["coverage"]) == (576.0, "complete", 1.0)
    assert report["intensity"]["items"][0]["value"] == 28.8                      # 576 L / 10 residents / 2 days
    wider = client.get("/v1/sites/%s/report" % site, params=dict(start=(start - timedelta(days=1)).date().isoformat(),
                                                                   end=params["end"])).json()
    assert wider["consumption"]["site_totals"][0]["status"] == "partial" and wider["intensity"]["items"][0]["value"] is None


def test_backlog_behind_the_rollup_watermark_is_counted_once(token_for, bulk_history):  # noqa: F811
    client = staff(token_for, "backlog")
    site = make_site(client, facility_type="custom", timezone="UTC")
    device, token = make_device(client, site, [metric("water", "water_volume", "counter", expected_interval_s=900)])
    start = midnight(2)
    series = cumulative(start, 96)
    post(device, token, "water", "L", series[:21])                              # up to 05:00, then the link drops
    hw.run_maintenance("backlog")                                               # watermark advances far past the last reading
    post(device, token, "water", "L", series[21:])                              # the buffered rest arrives, in order
    params = dict(metric="water", resolution="day", start=start.isoformat(), end=(start + timedelta(days=1)).isoformat())

    def day():
        bucket = client.get("/v1/devices/%s/aggregates" % device, params=params).json()["buckets"][0]
        return bucket["total"], bucket["status"]

    assert day() == (96.0, "complete")
    hw.run_maintenance("backlog")
    hw.run_maintenance("backlog")                                               # repeating is harmless
    assert day() == (96.0, "complete")


def test_savings_use_each_days_tariff_and_need_complete_days(token_for, bulk_history, monkeypatch):  # noqa: F811
    from core import workorders
    start = midnight(20)
    action_day = start + timedelta(days=8)
    change = (action_day + timedelta(days=4)).date()                            # after-days 1-3 old price, 4-7 new price
    tariffs = [dict(resource="electricity", unit="kWh", price_minor_per_unit=800, valid_from="2020-01-01",
                    valid_to=(change - timedelta(days=1)).isoformat(), source="old bill"),
               dict(resource="electricity", unit="kWh", price_minor_per_unit=900, valid_from=change.isoformat(), source="new bill")]
    client = staff(token_for, "savings-hand")
    site = make_site(client, facility_type="custom", timezone="UTC", tariffs=tariffs)
    device, token = make_device(client, site, [metric("energy", "electricity_energy", "counter", expected_interval_s=900)])
    calibrate(client, device)
    series, register = [], 0.0
    for i in range(18 * 96 + 1):
        at = start + timedelta(minutes=15 * i)
        series.append((register, at))
        register += 0.25 if at < action_day + timedelta(days=1) else 0.125      # 24 kWh/day, then 12 kWh/day
    post(device, token, "energy", "kWh", series)
    order = client.post("/v1/work-orders", json=dict(site_id=site, title="Switch off idle plant", priority="medium",
                                                     measure_device_id=device, measure_metric="energy"))
    assert order.status_code == 201, order.text
    order = order.json()
    from sqlalchemy.orm import Session
    from core.database import engine
    with Session(engine) as db:                                                # drive the record to the verification step
        row = db.get(workorders.WorkOrder, order["id"])
        row.status = "awaiting_verification"
        row.completion = dict(completed_at=(action_day + timedelta(hours=12)).isoformat())
        db.commit()
        version = row.version
    done = client.post("/v1/work-orders/%s/verify" % order["id"], json=dict(expected_version=version, days=7))
    assert done.status_code == 200, done.text
    check = done.json()["verification"]
    assert (check["before"]["mean_per_day"], check["after"]["mean_per_day"], check["saved_total"]) == (24.0, 12.0, 84.0)
    assert check["financial"]["amount_minor"] == 72000                          # 12x3x800 + 12x4x900


def test_loading_a_site_in_windows_gives_the_same_series_as_loading_it_at_once(token_for, bulk_history):  # noqa: F811
    client = staff(token_for, "window")
    site = make_site(client, facility_type="custom", timezone="UTC")
    start = midnight(3)
    # different sampling holds, so the grouped look-back of a whole-site load differs from that of a single window
    for index, interval in enumerate((900, 3600, 900)):
        device, token = make_device(client, site, [metric("water", "water_volume", "counter", expected_interval_s=interval),
                                                   metric("tank", "tank_level_pct", "instant", expected_interval_s=interval)], name="W%d" % index)
        post(device, token, "water", "L", cumulative(start, 150, step=1.0 + index))
        post(device, token, "tank", "%", [(40.0 + index + i % 5, start + timedelta(minutes=15 * i)) for i in range(150)])
    hw.run_maintenance("window", start + timedelta(hours=20))                    # part rollup, part raw
    with Session(engine) as db:
        devices = db.scalars(select(hw.HwDevice).where(hw.HwDevice.tenant == "window").order_by(hw.HwDevice.name)).all()
        pairs = [(d, m) for d in devices for m in d.metrics]
        span = (start + timedelta(hours=2), start + timedelta(days=1), start + timedelta(days=2))
        whole = hw.series_many(db, "window", pairs, *span)
        window = hw.SeriesWindow(db, "window", pairs, *span, size=1)
        for device, defn in pairs + pairs[:1]:                                    # reading an earlier series again still works
            key = (device.id, defn["key"])
            assert window[key] == whole[key] and whole[key] and len(window.held) == 1


def test_waste_inventory_valuation_arithmetic():
    # knowledge-base rates (INR/kg): coconut shell 2-8, cardboard 4-12, food waste 0.5-3; circularity scores 72, 70, 60
    batch = analyze_waste_batch([dict(type="coconut shell", quantity_kg=500, unit="g"), dict(type="cardboard", quantity_kg=0.002, unit="t"),
                                 dict(type="food waste", quantity_kg=4)])
    assert batch["total_kg"] == 6.5 and batch["priced_mass_kg"] == 6.5
    # 0.5 kg x 2..8 + 2 kg x 4..12 + 4 kg x 0.5..3 = (1 + 8 + 2) .. (4 + 24 + 12)
    assert (batch["total_recovery_min_inr"], batch["total_recovery_max_inr"]) == (11.0, 40.0)
    assert batch["circularity_score"] == 64.0                 # (72x0.5 + 70x2 + 60x4) / 6.5 = 416 / 6.5
    assert (batch["top_opportunity"], batch["top_opportunity_value_max_inr"]) == ("cardboard", 24.0)


def test_market_valuation_arithmetic():
    item = dict(material="fixture shell", condition="dry", quantity=40, unit="pcs")
    evidence = dict(material="fixture shell", condition="dry", category="sell", unit="kg", reviewed=True, source_url="https://example.org/fixture",
                    observed_on=date.today().isoformat(), rate_min_inr=10, rate_max_inr=20, costs_inr=5,
                    unit_mass_source_url="https://example.org/mass", unit_mass_min_g=20, unit_mass_max_g=30)
    value = value_pathway(item, dict(category="sell"), evidence)        # 40 x 20..30 g = 0.8..1.2 kg; x 10..20 = 8..24; less 5
    assert [value[k] for k in ("minimum_inr", "maximum_inr", "net_minimum_inr", "net_maximum_inr")] == [8.0, 24.0, 3.0, 19.0]
    assert value["quantity"] is None and value["quantity_estimated"] is True
    cost = value_pathway(dict(item, quantity=2, unit="kg"), dict(category="sell"), dict(evidence, rate_min_inr=3, rate_max_inr=4, value_type="treatment_cost"))
    assert [cost[k] for k in ("net_minimum_inr", "net_maximum_inr", "financial_basis")] == [-8.0, -6.0, "cost"]
    half = value_pathway(dict(item, quantity="1.005", unit="kg"), dict(category="sell"), dict(evidence, rate_min_inr=1, rate_max_inr=1))
    assert half["minimum_inr"] == 1.01                                   # money rounds half up, in decimal arithmetic
    quoted = enrich_pathways(dict(item, quantity=2500, unit="g"), dict(pathways=[dict(category="recycle")]),
                             [dict(pathway="recycling", quote_paise_per_kg=1200, net_paise=-500), dict(pathway="recycle", quote_paise_per_kg=1600)])
    found = quoted["pathways"][0]["valuation"]                           # 2.5 kg x 12..16 INR/kg; one quoted net of -5 INR
    assert [found[k] for k in ("minimum_inr", "maximum_inr", "net_minimum_inr", "net_maximum_inr")] == [30.0, 40.0, -5.0, -5.0]
