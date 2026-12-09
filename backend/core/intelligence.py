"""Context-aware water and energy intelligence over the universal /v1 registry.

Everything numeric here is deterministic. A result is an *investigation signal* with its evidence, data quality
and timestamps; it is never proof of a physical fault. When the data cannot support a conclusion the section says
`insufficient_data` and lists what is missing. Language models may explain these results elsewhere, never change them.
"""
import os
import statistics
import threading
import time
from collections import OrderedDict, defaultdict
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from core.auth import Member, expensive_member
from core.database import engine
from core.detection import MIN_BASELINE_SAMPLES, context_key, episodes, off_hours, scan, usable
from core.facility import Site, current_config, is_open, owned_site, tariff_at
from core.hardware import (FUTURE_TOLERANCE, HwDevice, as_utc, assess, device_health, fold, latest_many, local_days, period_summary,
                           SeriesWindow, series_stats, utc_now)

router = APIRouter(prefix="/v1", tags=["Intelligence"])
NOTE = "Investigation signals are evidence for authorized staff review. They are not confirmed faults, savings or diagnoses."
MAX_DAYS = 90
DEFAULT_TANK = dict(low_pct=15.0, overflow_pct=95.0)
VOLUME_TO_L = {"L": 1.0, "kL": 1000.0, "m3": 1000.0}


def insufficient(*needs, **extra):
    return dict(status="insufficient_data", needs=list(needs), **extra)


# ---------------------------------------------------------------------------------------- shared services
def streams(db, site, quantities):
    """(device, metric definition) pairs for active devices at the site, by quantity."""
    devices = db.scalars(select(HwDevice).where(HwDevice.site_id == site.id, HwDevice.tenant == site.tenant, HwDevice.status == "active")
                         .order_by(HwDevice.created_at, HwDevice.id)).all()
    return [(d, m) for d in devices for m in d.metrics if m["quantity"] in quantities]


def origin(device):
    return "simulated" if device.simulated else "real"


def hourly(db, device, defn, start, end, zone, now, buckets=None):
    """Local-hour values keyed by local hour start: counters and intervals give consumption, instants the mean, states on-seconds.
    Hours without a measurement are absent, never zero. `lump` marks catch-up consumption accumulated across an unmeasured gap."""
    out, kind = {}, defn["kind"]
    if buckets is None:
        buckets = series_stats(db, device, defn, start, end, now)
    for key, cell in fold(buckets, "hour", zone).items():
        if not (cell["n"] or cell["obs_s"] and kind == "state"):
            continue
        value = cell["delta"] if kind in ("counter", "interval") else cell["sum"] / cell["n"] if kind == "instant" else cell["on_s"]
        status, coverage = assess(cell, 3600)
        out[key] = dict(value=value, n=cell["n"], flags=cell["flags"], resets=cell["resets"], peak=cell["max"] if kind == "instant" else None,
                        status=status, coverage=coverage, lump=bool(cell["gap_delta"]))
    return out


def trusted(hours):
    """Hours measured well enough to serve as baseline evidence."""
    return {h: c for h, c in hours.items() if usable(c)}


def combined_status(statuses):
    """Status of a sum: complete only when every part is; unavailable only when nothing was measured at all."""
    statuses = list(statuses)
    if not statuses or all(s == "unavailable" for s in statuses):
        return "unavailable"
    if any(s in ("partial", "unavailable") for s in statuses):
        return "partial"
    return "estimated" if "estimated" in statuses else "complete"


def complete_days(buckets, kind, zone, start, end_local):
    """{local day: total} only for days whose measurement coverage supports a daily total."""
    days = local_days(buckets, kind, zone, start.astimezone(zone).date(), end_local.date() - timedelta(days=1))
    return {d: s["total"] for d, s in days.items() if s["status"] in ("complete", "estimated")}


def operating_context(config):
    """The shared context of a local hour, taking the schedule state from the site configuration."""
    return lambda hour, cell=None: context_key(is_open(config, hour + timedelta(minutes=30)), hour)


def closed_hours(config):
    return lambda hour: not is_open(config, hour + timedelta(minutes=30))


def data_quality(cells):
    flags = sorted({f for c in cells for f in c["flags"]})
    return dict(hours=len(cells), flags=flags, resets=sum(c["resets"] for c in cells))


def signal(kind, severity, title, device, defn, evidence, at, **extra):
    return dict(id="%s:%s:%s" % (kind, device.id, defn["key"]), type=kind, severity=severity, title=title, device_id=device.id,
                metric=defn["key"], asset_id=device.asset_id, zone_id=device.zone_id, observed_at=at.isoformat() if at else None,
                data_origin=origin(device), evidence=evidence,
                interpretation="Unusual measurement: an investigation signal, not proof of a physical fault.", **extra)


def money(config, resource, day, quantity, unit):
    """Estimated monetary value of a quantity from the configured, dated tariff. Never invents a price."""
    tariff = tariff_at(config, resource, day)
    if tariff is None:
        return insufficient("A %s tariff valid on %s in the site configuration." % (resource, day.isoformat()))
    factor = {"L": VOLUME_TO_L.get(tariff["unit"]), "kWh": 1.0 if tariff["unit"] == "kWh" else None}[unit]
    if factor is None:
        return insufficient("A %s tariff expressed in a unit convertible from %s." % (resource, unit))
    per_unit = tariff["price_minor_per_unit"] / 100.0
    value = quantity / factor * per_unit if unit == "L" else quantity * per_unit
    return dict(status="estimate", amount=round(value, 2), currency=config["currency"], basis="%s x configured tariff (%s, source: %s)" % (
        unit, tariff["valid_from"], tariff["source"]), kind="projected_not_verified")


def forecast_daily(daily, config, target_day):
    """Forecast one local day from comparable past days (same open/closed pattern and weekday class), with a backtest."""
    def comparable(day):
        return (day.weekday() >= 5, is_open(config, datetime.combine(day, datetime.min.time().replace(hour=12), tzinfo=ZoneInfo(config["timezone"]))))
    target = comparable(target_day)
    history = sorted((d, v) for d, v in daily.items() if d < target_day and comparable(d) == target)
    if len(history) < 3:
        return insufficient("At least 3 complete comparable days of history (found %d)." % len(history))
    values = [v for _, v in history]
    errors = [abs(values[i] - statistics.mean(values[:i])) / values[i] for i in range(2, len(values)) if values[i] > 0]
    return dict(status="ok", day=target_day.isoformat(), expected=round(statistics.mean(values), 3), low=min(values), high=max(values),
                comparable_days=len(values), method="mean of comparable past days; range is observed min and max, not a probability interval",
                backtest_mean_abs_pct_error=round(100 * statistics.mean(errors), 1) if errors else None)


def window(as_of, zone, days):
    end = as_of.astimezone(zone).replace(minute=0, second=0, microsecond=0)
    return (end - timedelta(days=days)).astimezone(timezone.utc), end.astimezone(timezone.utc), end


def evaluate_hours(hours, config, days, recent_hours=24):
    """One pass of the shared baseline rule over the window. Returns the abnormal hours of the last day (the live signals),
    how many of those hours could be judged, and every abnormal hour above its baseline in the whole window."""
    if not hours:
        return [], 0, dict(status="insufficient_data", needs=["Readings in the window."])
    verdicts = scan(hours, operating_context(config), timedelta(days=days))
    cutoff = max(hours) - timedelta(hours=recent_hours - 1)
    recent = [h for h in sorted(verdicts) if h >= cutoff]
    found = [(h, hours[h], verdicts[h]) for h in recent if verdicts[h]["abnormal"]]
    if not verdicts:
        return found, 0, dict(status="insufficient_data", needs=["At least %d earlier hours in the same operating context." % MIN_BASELINE_SAMPLES])
    above = {h: v["deviation"] for h, v in verdicts.items() if v["abnormal"] and v["deviation"] > 0}
    excess = dict(status="ok", quantity=round(sum(above.values()), 3), hours_above=len(above), episodes=len(episodes(above)),
                  hours_judged=len(verdicts), first_judged=min(verdicts).isoformat(), last_judged=max(verdicts).isoformat(),
                  meaning="Use above the contextual baseline in the judged hours. Not confirmed loss and not a saving.")
    return found, len(recent), excess


def health_status(db, devices, now):
    return {d.id: device_health(db, d, now)["status"] for d in devices}


# ------------------------------------------------------------------------------------------------- water
def water_intelligence(db, site, config, as_of, days=14):
    zone = ZoneInfo(config["timezone"])
    start, end, end_local = window(as_of, zone, days)
    volume = streams(db, site, ("water_volume",))
    out = dict(resource="water", as_of=as_of.isoformat(), window_days=days, signals=[], meters=[], note=NOTE)
    tanks = streams(db, site, ("tank_level_pct", "tank_level"))
    pumps = [(d, m) for d, m in streams(db, site, ("equipment_state",)) if (m.get("role") or m["key"]).lower().find("pump") >= 0]
    flows = streams(db, site, ("water_flow",))
    if not (volume or tanks or pumps or flows):
        return dict(out, status="insufficient_data", needs=["At least one active water meter, flow, tank-level or pump-state metric registered for this site."])
    out["status"] = "ok"
    schedules = bool(config["schedules"])
    consumption, summaries = {}, {}
    load = SeriesWindow(db, site.tenant, volume + pumps + flows, start, end, as_of)
    for device, defn in volume:
        buckets = load[(device.id, defn["key"])]
        hours = hourly(db, device, defn, start, end, zone, as_of, buckets)
        consumption[(device.id, defn["key"])] = hours
        summary = summaries[(device.id, defn["key"])] = period_summary(buckets, defn["kind"], start, end)
        daily = complete_days(buckets, defn["kind"], zone, start, end_local)
        meter = dict(device_id=device.id, metric=defn["key"], source=defn.get("source"), role=defn.get("role"), unit="L", data_origin=origin(device),
                     hours_with_data=len(hours), coverage=summary["coverage"], total_status=summary["status"], complete_days=len(daily),
                     data_quality=data_quality(list(hours.values())))
        if len(hours) < MIN_BASELINE_SAMPLES:
            meter["analysis"] = insufficient("At least %d hours of history for this meter (found %d)." % (MIN_BASELINE_SAMPLES, len(hours)))
            out["meters"].append(meter)
            continue
        found, judged, excess = evaluate_hours(hours, config, days)
        meter.update(baseline_excess=excess, total_l=None if summary["total"] is None else round(summary["total"], 3), hours_judged_against_baseline=judged,
                     forecast=forecast_daily(daily, config, (end_local + timedelta(days=1)).date()) if daily else insufficient("Complete days of history"))
        out["meters"].append(meter)
        if judged == 0:
            meter["analysis"] = insufficient("At least %d earlier hours in the same operating context for a baseline." % MIN_BASELINE_SAMPLES)
        for hour, cell, verdict in found:
            excess = cell["value"] - verdict["median"]
            if excess > 0:
                out["signals"].append(signal("water_abnormal_consumption", "warning", "Water consumption above the contextual baseline",
                                             device, defn, dict(hour_start=hour.isoformat(), value_l=round(cell["value"], 3), baseline_l=round(verdict["median"], 3),
                                                                excess_l=round(excess, 3), baseline_samples=verdict["samples"],
                                                                context=dict(scheduled_open=operating_context(config)(hour)[0], weekend=operating_context(config)(hour)[1]),
                                                                data_quality=dict(flags=cell["flags"]),
                                                                financial=money(config, "water", hour.date(), excess, "L")), hour))
        # Potential leakage: continuous flow while the facility is scheduled closed.
        if schedules:
            sustained = off_hours(hours, closed_hours(config), end_local, resource="water", lookback=timedelta(days=days))
            if sustained:
                out["signals"].append(signal("water_continuous_off_hours_flow", "warning", "Continuous water use while scheduled closed", device, defn,
                                             dict(closed_hours=[h.isoformat() for h in sustained["hours"]], minimum_hourly_l=round(sustained["minimum"], 3),
                                                  prior_closed_median_l=sustained["reference"], financial=money(config, "water", end_local.date(), sustained["total"], "L"),
                                                  checks=["Inspect for leaks, running fixtures or overnight process use; confirm the schedule is correct."]),
                                             sustained["hours"][-1]))
        else:
            meter["leak_screen"] = insufficient("An operating schedule so off-hours flow can be separated from normal use.")
    # Tanks: configured limits take precedence over the stated defaults.
    limits = dict(DEFAULT_TANK, source="defaults (not configured)")
    for t in config["thresholds"]:
        if t["quantity"] == "tank_level_pct" and t["comparator"] in ("<", "<="):
            limits.update(low_pct=t["value"], source="site configuration")
        if t["quantity"] == "tank_level_pct" and t["comparator"] in (">", ">="):
            limits.update(overflow_pct=t["value"], source="site configuration")
    tank_state = {}
    newest = latest_many(db, site.tenant, tanks, as_of)
    for device, defn in tanks:
        row = newest.get((device.id, defn["key"]))
        interval = defn.get("expected_interval_s")
        if row is None or (interval and (as_of - as_utc(row[1])).total_seconds() > 2 * interval):
            tank_state[device.id] = None
            out["signals"].append(signal("tank_level_unavailable", "warning", "Tank level reading is missing or stale", device, defn,
                                         dict(last_observed_at=as_utc(row[1]).isoformat() if row else None), as_utc(row[1]) if row else None))
            continue
        value, at = row[0], as_utc(row[1])
        tank_state[device.id] = value if defn["quantity"] == "tank_level_pct" else None
        if defn["quantity"] != "tank_level_pct":
            continue
        if value >= limits["overflow_pct"]:
            out["signals"].append(signal("tank_overflow_risk", "critical", "Tank level at or above the overflow limit", device, defn,
                                         dict(level_pct=value, limit_pct=limits["overflow_pct"], limit_source=limits["source"]), at))
        elif value <= limits["low_pct"]:
            out["signals"].append(signal("tank_low_level", "warning", "Tank level at or below the low limit", device, defn,
                                         dict(level_pct=value, limit_pct=limits["low_pct"], limit_source=limits["source"]), at))
    # Pumps: runtime against context baseline, and running against a full tank.
    for device, defn in pumps:
        hours = hourly(db, device, defn, start, end, zone, as_of, load[(device.id, defn["key"])])
        if len(hours) < MIN_BASELINE_SAMPLES:
            out["meters"].append(dict(device_id=device.id, metric=defn["key"], role="pump", analysis=insufficient("At least %d hours of pump state history." % MIN_BASELINE_SAMPLES)))
            continue
        found, judged, _ = evaluate_hours(hours, config, days)
        out["meters"].append(dict(device_id=device.id, metric=defn["key"], role="pump", hours_judged_against_baseline=judged,
                                  runtime_hours_recent=round(sum(c["value"] for h, c in hours.items() if h >= end_local - timedelta(hours=24)) / 3600, 2),
                                  data_origin=origin(device), data_quality=data_quality(list(hours.values()))))
        for hour, cell, verdict in found:
            if cell["value"] > verdict["median"]:
                out["signals"].append(signal("pump_abnormal_runtime", "warning", "Pump runtime above the contextual baseline", device, defn,
                                             dict(hour_start=hour.isoformat(), on_seconds=round(cell["value"]), baseline_on_seconds=round(verdict["median"]),
                                                  baseline_samples=verdict["samples"]), hour))
        latest_on = hours[max(hours)]["value"] > 0
        full = [v for v in tank_state.values() if v is not None and v >= limits["overflow_pct"]]
        if latest_on and full:
            out["signals"].append(signal("pump_running_with_full_tank", "warning", "Supply inconsistency: pump active while a tank reports full", device, defn,
                                         dict(tank_levels_pct=full, limit_pct=limits["overflow_pct"], hour_start=max(hours).isoformat()), max(hours)))
    # Instantaneous flow against the configured flow thresholds is handled by site analysis; here report the contextual picture.
    for device, defn in flows:
        hours = hourly(db, device, defn, start, end, zone, as_of, load[(device.id, defn["key"])])
        if len(hours) >= MIN_BASELINE_SAMPLES:
            found, judged, _ = evaluate_hours(hours, config, days)
            for hour, cell, verdict in found:
                if cell["value"] > verdict["median"]:
                    out["signals"].append(signal("water_flow_anomaly", "warning", "Mean flow above the contextual baseline", device, defn,
                                                 dict(hour_start=hour.isoformat(), mean_l_per_min=round(cell["value"], 3), baseline_l_per_min=round(verdict["median"], 3)), hour))
    # Meter hierarchy and water balance over complete hours present on every meter involved.
    by_ref = {"%s:%s" % k: trusted(v) for k, v in consumption.items()}
    meta = {"%s:%s" % (d.id, m["key"]): m for d, m in volume}
    balances = []
    for ref, defn in meta.items():
        children = [c for c, m in meta.items() if m.get("parent") == ref]
        if not children:
            continue
        common = set(by_ref[ref]).intersection(*[set(by_ref[c]) for c in children]) if children else set()
        common = {h for h in common if h >= end_local - timedelta(days=min(days, 7))}
        window_hours = min(days, 7) * 24
        if len(common) < 24:
            balances.append(dict(parent=ref, **insufficient("At least 24 hours with readings on the parent and every child meter (found %d)." % len(common))))
            continue
        parent_total = sum(by_ref[ref][h]["value"] for h in common)
        child_total = sum(by_ref[c][h]["value"] for h in common for c in children)
        gap = parent_total - child_total
        balances.append(dict(parent=ref, children=children, hours=len(common), coverage=round(min(1.0, len(common) / window_hours), 4), parent_l=round(parent_total, 3), children_l=round(child_total, 3),
                             unaccounted_l=round(gap, 3), unaccounted_pct=round(100 * gap / parent_total, 2) if parent_total > 0 else None,
                             method="Parent minus the sum of child meters over identical complete hours; losses may be real leakage, unmetered use or meter error."))
        if parent_total > 0 and gap / parent_total > 0.10:
            device_id, key = ref.split(":")
            device = next(d for d, m in volume if d.id == device_id)
            out["signals"].append(signal("water_balance_gap", "warning", "Parent meter exceeds the sum of its child meters by more than 10 %", device,
                                         meta[ref], dict(balance=balances[-1], financial=money(config, "water", end_local.date(), gap, "L")), end_local))
    out["water_balance"] = balances or insufficient("Child meters declaring a parent meter (metric 'parent').")
    # Source-specific consumption.
    # Child meters re-measure water already counted by their parent, so they are not added again.
    sources, parts = defaultdict(float), defaultdict(list)
    for (device_id, key), summary in summaries.items():
        defn = meta["%s:%s" % (device_id, key)]
        if defn.get("parent"):
            continue
        name = defn.get("source") or "unassigned"
        parts[name].append(summary["status"])
        if summary["total"] is not None:
            sources[name] += summary["total"]
    out["by_source_l"] = {k: round(v, 3) for k, v in sorted(sources.items())} if sources else insufficient("A 'source' on each water meter metric.")
    out["by_source_status"] = {k: combined_status(v) for k, v in sorted(parts.items())}
    out["tank_limits"] = limits
    out["recommendations"] = recommend(out["signals"])
    return out


RECOMMENDATIONS = {
    "water_continuous_off_hours_flow": "Walk the affected zone while scheduled closed; isolate sections and watch the meter to locate the flow.",
    "water_abnormal_consumption": "Compare the hour with occupancy, events and process activity; check for running fixtures or a changed schedule.",
    "water_balance_gap": "Verify meter calibration on parent and children, then look for unmetered draw-off or leakage between them.",
    "tank_overflow_risk": "Check inlet valve, float and pump control on site before the next fill cycle.",
    "tank_low_level": "Confirm supply continuity and pump operation; arrange alternate supply if the level keeps falling.",
    "pump_abnormal_runtime": "Inspect the pump, foot valve and downstream demand for a cause of the extra runtime.",
    "pump_running_with_full_tank": "Confirm the level sensor reading against a manual dip and review the pump cut-off logic.",
    "water_flow_anomaly": "Check whether a process or fixture changed; compare with the meter total.",
    "energy_abnormal_load": "Compare the hour with equipment schedules and recent changes; inspect the highest-load equipment.",
    "energy_unscheduled_usage": "Review what was running while scheduled closed; consider the scheduling controls and base load.",
    "equipment_abnormal_runtime": "Inspect the equipment, its controls and setpoints for the extended runtime.",
    "energy_demand_peak": "Check what coincided with the peak and whether load staggering is practical.",
    "tank_level_unavailable": "Check the sensor power, connectivity and gateway buffer.",
}


def recommend(signals):
    seen, out = set(), []
    for s in signals:
        if s["type"] not in seen and s["type"] in RECOMMENDATIONS:
            seen.add(s["type"])
            out.append(dict(signal_type=s["type"], action=RECOMMENDATIONS[s["type"]], requires="staff investigation and approval before any corrective work"))
    return out


# ------------------------------------------------------------------------------------------------ energy
def energy_intelligence(db, site, config, as_of, days=14):
    zone = ZoneInfo(config["timezone"])
    start, end, end_local = window(as_of, zone, days)
    meters = streams(db, site, ("electricity_energy",))
    power = streams(db, site, ("electricity_power",))
    solar = streams(db, site, ("solar_energy", "solar_power"))
    equipment = streams(db, site, ("equipment_state",))
    out = dict(resource="energy", as_of=as_of.isoformat(), window_days=days, signals=[], meters=[], note=NOTE)
    if not (meters or power or equipment):
        return dict(out, status="insufficient_data", needs=["At least one active electricity energy or power metric registered for this site."])
    out["status"] = "ok"
    totals = {}
    generation = [(d, m) for d, m in solar if d and m["quantity"] == "solar_energy"]
    load = SeriesWindow(db, site.tenant, meters + power + equipment + generation, start, end, as_of)
    for device, defn in meters:
        buckets = load[(device.id, defn["key"])]
        hours = hourly(db, device, defn, start, end, zone, as_of, buckets)
        summary = totals[(device.id, defn["key"])] = period_summary(buckets, defn["kind"], start, end)
        daily = complete_days(buckets, defn["kind"], zone, start, end_local)
        meter = dict(device_id=device.id, metric=defn["key"], role=defn.get("role"), group=defn.get("group"), unit="kWh", data_origin=origin(device),
                     hours_with_data=len(hours), coverage=summary["coverage"], total_status=summary["status"], complete_days=len(daily),
                     data_quality=data_quality(list(hours.values())))
        if len(hours) < MIN_BASELINE_SAMPLES:
            meter["analysis"] = insufficient("At least %d hours of history for this meter (found %d)." % (MIN_BASELINE_SAMPLES, len(hours)))
            out["meters"].append(meter)
            continue
        scheduled = sum(c["value"] for h, c in hours.items() if is_open(config, h + timedelta(minutes=30))) if config["schedules"] else None
        total = sum(c["value"] for c in hours.values())
        meter.update(total_kwh=None if summary["total"] is None else round(summary["total"], 3), scheduled_kwh=round(scheduled, 3) if scheduled is not None else None,
                     unscheduled_kwh=round(total - scheduled, 3) if scheduled is not None else None,
                     forecast=forecast_daily(daily, config, (end_local + timedelta(days=1)).date()) if daily else insufficient("Complete days of history"))
        if scheduled is None:
            meter["scheduled_split"] = insufficient("An operating schedule to separate scheduled from unscheduled usage.")
        out["meters"].append(meter)
        found, judged, meter["baseline_excess"] = evaluate_hours(hours, config, days)
        meter["hours_judged_against_baseline"] = judged
        if judged == 0:
            meter["analysis"] = insufficient("At least %d earlier hours in the same operating context for a baseline." % MIN_BASELINE_SAMPLES)
        for hour, cell, verdict in found:
            excess = cell["value"] - verdict["median"]
            if excess > 0:
                out["signals"].append(signal("energy_abnormal_load", "warning", "Energy use above the contextual baseline", device, defn,
                                             dict(hour_start=hour.isoformat(), kwh=round(cell["value"], 3), baseline_kwh=round(verdict["median"], 3), excess_kwh=round(excess, 3),
                                                  baseline_samples=verdict["samples"], context=dict(scheduled_open=operating_context(config)(hour)[0], weekend=operating_context(config)(hour)[1]),
                                                  data_quality=dict(flags=cell["flags"]), financial=money(config, "electricity", hour.date(), excess, "kWh")), hour))
        if config["schedules"]:
            sustained = off_hours(hours, closed_hours(config), end_local, resource="energy", lookback=timedelta(days=days))
            if sustained:
                out["signals"].append(signal("energy_unscheduled_usage", "warning", "Base load while scheduled closed is above its history", device, defn,
                                             dict(closed_hours=[h.isoformat() for h in sustained["hours"]], minimum_kwh=round(sustained["minimum"], 3),
                                                  prior_closed_median_kwh=round(sustained["reference"], 3),
                                                  financial=money(config, "electricity", end_local.date(), sustained["total"] - 4 * sustained["reference"], "kWh")),
                                             sustained["hours"][-1]))
    # Demand.
    for device, defn in power:
        hours = hourly(db, device, defn, start, end, zone, as_of, load[(device.id, defn["key"])])
        if not hours:
            out["meters"].append(dict(device_id=device.id, metric=defn["key"], unit="kW", analysis=insufficient("Power observations in the window.")))
            continue
        peak_hour, peak_cell = max(hours.items(), key=lambda kv: kv[1]["peak"] if kv[1]["peak"] is not None else -1)
        entry = dict(device_id=device.id, metric=defn["key"], unit="kW", peak_kw=peak_cell["peak"], peak_hour=peak_hour.isoformat(),
                     mean_kw=round(statistics.mean(c["value"] for c in hours.values()), 3), data_origin=origin(device))
        configured = [t for t in config["thresholds"] if t["quantity"] == "electricity_power" and t["comparator"] in (">", ">=")]
        if configured and peak_cell["peak"] is not None and peak_cell["peak"] > min(t["value"] for t in configured):
            out["signals"].append(signal("energy_demand_peak", "warning", "Peak demand above the configured limit", device, defn,
                                         dict(peak_kw=peak_cell["peak"], limit_kw=min(t["value"] for t in configured), hour_start=peak_hour.isoformat()), peak_hour))
        elif not configured:
            entry["limit"] = insufficient("A demand limit (threshold on electricity_power) in the site configuration.")
        out["meters"].append(entry)
    # Equipment runtime, common areas and equipment-level groups.
    for device, defn in equipment:
        hours = hourly(db, device, defn, start, end, zone, as_of, load[(device.id, defn["key"])])
        if (defn.get("role") or "").lower().find("pump") >= 0:
            continue                                  # pump runtime is reported by the water analysis
        if len(hours) < MIN_BASELINE_SAMPLES:
            continue
        found, judged, _ = evaluate_hours(hours, config, days)
        out["meters"].append(dict(device_id=device.id, metric=defn["key"], role=defn.get("role") or "equipment", group=defn.get("group"), hours_judged_against_baseline=judged,
                                  runtime_hours_recent=round(sum(c["value"] for h, c in hours.items() if h >= end_local - timedelta(hours=24)) / 3600, 2), data_origin=origin(device)))
        for hour, cell, verdict in found:
            if cell["value"] > verdict["median"]:
                out["signals"].append(signal("equipment_abnormal_runtime", "warning", "Equipment runtime above the contextual baseline", device, defn,
                                             dict(hour_start=hour.isoformat(), on_seconds=round(cell["value"]), baseline_on_seconds=round(verdict["median"]),
                                                  context=dict(scheduled_open=operating_context(config)(hour)[0])), hour))
    definitions = {(d.id, m["key"]): m for d, m in meters}
    groups, parts, counted = defaultdict(float), defaultdict(list), []
    for key, summary in totals.items():
        defn = definitions[key]
        if defn.get("parent"):
            continue                                   # a sub-meter is part of its parent's total
        counted.append(summary)
        name = defn.get("group") or defn.get("role") or "site"
        parts[name].append(summary["status"])
        if summary["total"] is not None:
            groups[name] += summary["total"]
    out["by_group_kwh"] = {k: round(v, 3) for k, v in sorted(groups.items())}
    out["by_group_status"] = {k: combined_status(v) for k, v in sorted(parts.items())}
    # Solar contribution only where measured.
    if solar:
        produced = [period_summary(load[(d.id, m["key"])], m["kind"], start, end) for d, m in generation]
        generated = sum(s["total"] for s in produced if s["total"] is not None) if any(s["total"] is not None for s in produced) else None
        consumed = sum(s["total"] for s in counted if s["total"] is not None) if any(s["total"] is not None for s in counted) else None
        status = combined_status(s["status"] for s in produced + counted) if produced and counted else "unavailable"
        out["solar"] = dict(generated_kwh=None if generated is None else round(generated, 3),
                            consumed_kwh=None if consumed is None else round(consumed, 3), status=status,
                            share_of_consumption_pct=round(100 * generated / consumed, 2)
                            if generated is not None and consumed and status in ("complete", "estimated") else None,
                            note="Measured generation only; export and self-consumption are not separable without a dedicated meter.")
    else:
        out["solar"] = insufficient("A solar_energy metric to report measured solar contribution.")
    out["recommendations"] = recommend(out["signals"])
    return out


# --------------------------------------------------------------------------------------------- routes
_CACHE, _CACHE_LOCK, _FLIGHT, _REFRESHING, _CACHE_MAX, STALE_FACTOR = OrderedDict(), threading.Lock(), {}, set(), 32, 3


def _lifetime(ttl, cost):
    """How long a result stays fresh. A slow evaluation (a very large site) is kept ten times as long as it took to build, at
    most five minutes, so recomputing it can never take more than about a tenth of a worker's time."""
    return max(ttl, min(300.0, 10 * cost)) if cost >= 1.0 else ttl


def _store(key, value, cost=0.0):
    with _CACHE_LOCK:
        _CACHE[key] = (time.monotonic(), value, cost)
        _CACHE.move_to_end(key)
        while len(_CACHE) > _CACHE_MAX:
            _CACHE.popitem(last=False)


def _timed(compute):
    started = time.monotonic()
    value = compute()
    return value, time.monotonic() - started


def _refresh(key, compute):
    try:
        _store(key, *_timed(compute))
    except Exception:       # the stale entry simply expires; the next request computes synchronously and reports the real error
        pass
    finally:
        with _CACHE_LOCK:
            _REFRESHING.discard(key)


def _cached(key, compute):
    """Cache for live dashboard computations (REGEN_INTEL_CACHE_TTL_S seconds, 0 disables; a config change makes a new key).
    A fresh entry is returned as is (see _lifetime). An entry older than that but younger than STALE_FACTOR times it is returned while
    one background thread recomputes it, so a dashboard never waits for a recomputation it already has a recent answer for. Anything older, or absent,
    is computed once while concurrent identical requests wait (single flight). Every payload carries its own as_of timestamp."""
    ttl = float(os.getenv("REGEN_INTEL_CACHE_TTL_S", "30"))
    if ttl <= 0:
        return compute()
    with _CACHE_LOCK:
        hit = _CACHE.get(key)
        if hit:
            age, fresh = time.monotonic() - hit[0], _lifetime(ttl, hit[2])
            if age < fresh:
                _CACHE.move_to_end(key)
                return hit[1]
            if age < fresh * STALE_FACTOR:
                if key not in _REFRESHING:
                    _REFRESHING.add(key)
                    threading.Thread(target=_refresh, args=(key, compute), daemon=True).start()
                return hit[1]
        gate = _FLIGHT.setdefault(key, threading.Lock())
    with gate:
        with _CACHE_LOCK:
            hit = _CACHE.get(key)
            if hit and time.monotonic() - hit[0] < _lifetime(ttl, hit[2]):
                return hit[1]
        value, cost = _timed(compute)
        _store(key, value, cost)
        with _CACHE_LOCK:
            _FLIGHT.pop(key, None)
        return value


def _evaluate(db, site, config, moment, days, kinds):
    out = dict(site_id=site.id, data_origin=site.data_origin, config_version=config.version)
    for kind in kinds:
        out[kind] = (water_intelligence if kind == "water" else energy_intelligence)(db, site, config.config, moment, days)
    return out


def _fresh(site_id, tenant, days, kinds):
    """A self-contained live evaluation (own session), safe to run on a background thread."""
    with Session(engine) as db:
        site = db.scalar(select(Site).where(Site.id == site_id, Site.tenant == tenant))
        return _evaluate(db, site, current_config(db, site), utc_now(), days, kinds)


def bounded(result, meters, signals):
    """Cap list sizes in the HTTP payload; totals state what was left out. Critical signals come first."""
    out = dict(result)
    for kind in ("water", "energy"):
        section = out.get(kind)
        if not section:
            continue
        ranked = sorted(section["signals"], key=lambda s: {"critical": 0, "warning": 1}.get(s["severity"], 2))
        out[kind] = dict(section, signals=ranked[:signals], signals_total=len(ranked),
                         meters=section["meters"][:meters], meters_total=len(section["meters"]))
    return out


def _run(site_id, member, as_of, days, kinds):
    with Session(engine) as db:
        site = owned_site(db, site_id, member)     # authorization always precedes any cached result
        moment = as_utc(as_of) if as_of else utc_now()
        if moment > utc_now() + FUTURE_TOLERANCE:
            raise HTTPException(422, "as_of cannot be in the future.")
        config = current_config(db, site)
        if as_of is not None:                       # an explicit historical evaluation is never cached
            return _evaluate(db, site, config, moment, days, kinds)
        return _cached((site.tenant, site.id, config.version, days, kinds), lambda: _fresh(site.id, site.tenant, days, kinds))


@router.get("/sites/{site_id}/intelligence/water")
def water_route(site_id: str, member: Member = Depends(expensive_member), as_of: datetime | None = None, days: int = Query(14, ge=2, le=MAX_DAYS),
                meters: int = Query(100, ge=0, le=5000), signals: int = Query(100, ge=0, le=5000)):
    return bounded(_run(site_id, member, as_of, days, ("water",)), meters, signals)


@router.get("/sites/{site_id}/intelligence/energy")
def energy_route(site_id: str, member: Member = Depends(expensive_member), as_of: datetime | None = None, days: int = Query(14, ge=2, le=MAX_DAYS),
                 meters: int = Query(100, ge=0, le=5000), signals: int = Query(100, ge=0, le=5000)):
    return bounded(_run(site_id, member, as_of, days, ("energy",)), meters, signals)


@router.get("/sites/{site_id}/intelligence")
def overview_route(site_id: str, member: Member = Depends(expensive_member), as_of: datetime | None = None, days: int = Query(14, ge=2, le=MAX_DAYS),
                   meters: int = Query(100, ge=0, le=5000), signals: int = Query(100, ge=0, le=5000)):
    return bounded(_run(site_id, member, as_of, days, ("water", "energy")), meters, signals)
