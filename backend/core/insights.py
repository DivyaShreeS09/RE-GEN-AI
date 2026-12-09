"""Facility views of the shared intelligence: loss map, RE:GEN Score, projections, benchmark, waste, action plan, investigations.

Nothing here measures or judges again: signals and baselines come from core.intelligence, totals and benchmarks from core.reports,
outcomes and collections from core.workorders, and the score weights and waste rules from the modules the demo already uses. A view
that lacks evidence says insufficient_data and names what is missing; it never substitutes a default.
"""
import uuid
from datetime import datetime, timedelta, timezone
from typing import Literal
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from agents.waste_agent import analyze_waste, analyze_waste_batch
from core.auth import Member, expensive_member, require_member
from core.database import engine
from core.facility import Asset, Site, Zone, current_config, owned_site
from core.hardware import HwDevice, utc_now
from core.intelligence import RECOMMENDATIONS, VOLUME_TO_L, _cached, _run, insufficient, money
from core.monitoring import MonAlert
from core.recovery import Input, Mission, event, snapshot, visible
from core.reports import benchmark, totals
from core.scoring import (ENERGY_DIVISOR_KWH, REGEN_SCORE_WEIGHTS, WATER_DIVISOR_L, saving_potential, severity_label)
from core.workorders import Outcome, WasteRecovery, WorkOrder, outcome_view, recovery_view

router = APIRouter(prefix="/v1", tags=["Facility insights"])
DAYS = 14                       # the window of the live dashboard, so every view judges the same evidence
MIN_SPAN_DAYS = 7               # judged time needed before an excess is scaled to a week or a year
RESOURCES = (("water", "water", "water_volume", "L"), ("energy", "electricity", "electricity_energy", "kWh"))
LOSS_TYPES = ("water_abnormal_consumption", "water_continuous_off_hours_flow", "water_balance_gap",
              "energy_abnormal_load", "energy_unscheduled_usage")
SEVERITY = {"critical": 0, "warning": 1, "info": 2}
OPEN_ORDER = ("finding", "investigating", "assigned", "awaiting_approval", "approved", "in_progress", "awaiting_verification")


def disabled(module):
    return dict(status="disabled", needs=["Enable the %s module in the site configuration." % module])


def _open(site_id, member):
    """Authorize, then return the current shared evaluation with the site, its configuration and where each device sits."""
    data = _run(site_id, member, None, DAYS, ("water", "energy"))
    with Session(engine) as db:
        site = owned_site(db, site_id, member)
        config = current_config(db, site).config
        assets = dict(db.execute(select(Asset.id, Asset.zone_id).where(Asset.site_id == site.id, Asset.tenant == site.tenant)).all())
        devices = {d.id: dict(name=d.name, metrics={m["key"]: m for m in d.metrics}, zone_id=d.zone_id or assets.get(d.asset_id),
                              active=d.status == "active", origin="simulated" if d.simulated else "real")
                   for d in db.scalars(select(HwDevice).where(HwDevice.site_id == site.id, HwDevice.tenant == site.tenant))}
    return data, site, config, devices


def findings_of(signals):
    """One finding per kind, meter and measurement, as alerts are tracked: the latest occurrence and how many there were."""
    found = {}
    for s in signals:
        seen = found.get(s["id"])
        latest = s if seen is None or (s["observed_at"] or "") >= (seen["observed_at"] or "") else seen
        found[s["id"]] = dict(latest, occurrences=(seen["occurrences"] if seen else 0) + 1)
    return sorted(found.values(), key=lambda s: (SEVERITY.get(s["severity"], 3), s["id"]))


def signals_of(data):
    return findings_of([s for kind in ("water", "energy") for s in data[kind]["signals"]])


def meter_excess(data, devices):
    """The window's excess over the contextual baseline for every water and electricity meter, never apportioned or summed here."""
    rows = []
    for kind, resource, quantity, unit in RESOURCES:
        for meter in data[kind]["meters"]:
            device = devices.get(meter["device_id"])
            defn = device and device["metrics"].get(meter["metric"])
            if not defn or defn["quantity"] != quantity:
                continue
            excess = meter.get("baseline_excess") or insufficient("More hours of history for this meter.")
            row = dict(excess, resource=resource, unit=unit, device_id=meter["device_id"], device_name=device["name"], metric=meter["metric"],
                       zone_id=device["zone_id"], counted_in_site_total=not defn.get("parent"), data_origin=device["origin"])
            if row["status"] == "ok":
                span = datetime.fromisoformat(row["last_judged"]) - datetime.fromisoformat(row["first_judged"])
                row["span_days"] = round((span.total_seconds() + 3600) / 86400, 2)
            rows.append(row)
    return rows


def supported(rows, resource):
    """(meters counted in the site total, those with enough judged time to scale)."""
    counted = [r for r in rows if r["resource"] == resource and r["counted_in_site_total"]]
    return counted, [r for r in counted if r["status"] == "ok" and r["span_days"] >= MIN_SPAN_DAYS]


# ------------------------------------------------------------------------------------------------ loss map
@router.get("/sites/{site_id}/loss-map")
def loss_map(site_id: str, member: Member = Depends(expensive_member)):
    """Evidence per zone. A reading belongs to the zone its meter is in: nothing is rolled up, split between rooms or invented."""
    data, site, config, devices = _open(site_id, member)
    with Session(engine) as db:
        zones = db.scalars(select(Zone).where(Zone.site_id == site.id, Zone.tenant == site.tenant).order_by(Zone.depth, Zone.name)).all()
        alerts = db.scalars(select(MonAlert).where(MonAlert.tenant == site.tenant, MonAlert.site_id == site.id,
                                                   MonAlert.status.in_(["open", "acknowledged"]), MonAlert.type.in_(LOSS_TYPES))
                            .order_by(MonAlert.last_seen.desc()).limit(500)).all()
        orders = db.scalars(select(WorkOrder).where(WorkOrder.tenant == site.tenant, WorkOrder.site_id == site.id,
                                                    WorkOrder.status.in_(["verified", "closed"]))
                            .order_by(WorkOrder.updated_at.desc()).limit(500)).all()
    where = lambda device_id: (devices.get(device_id) or {}).get("zone_id")
    suspected = {s["id"]: dict(signal_id=s["id"], type=s["type"], title=s["title"], severity=s["severity"], zone_id=where(s["device_id"]),
                               observed_at=s["observed_at"], occurrences=s["occurrences"], source="current_evaluation", alert_id=None,
                               data_origin=s["data_origin"])
                 for s in signals_of(data) if s["type"] in LOSS_TYPES}
    for alert in alerts:
        key = alert.dedup_key.removeprefix("intel:")
        entry = suspected.setdefault(key, dict(signal_id=key, type=alert.type, title=alert.title, severity=alert.severity,
                                               zone_id=alert.zone_id or where(alert.device_id), observed_at=alert.last_seen.isoformat(),
                                               source="open_alert", data_origin=alert.data_origin))
        entry["alert_id"] = alert.id
    confirmed = []
    for order in orders:
        check = order.verification or {}
        if check.get("saved_per_day", 0) > 0:
            confirmed.append(dict(work_order_id=order.id, title=order.title, zone_id=order.zone_id or where(check["metric"]["device_id"]),
                                  saved_per_day=check["saved_per_day"], unit=check["unit"], before=check["before"], after=check["after"],
                                  meaning="Measured reduction after corrective work, not adjusted for weather or occupancy.",
                                  data_origin=order.data_origin))
    meters = meter_excess(data, devices)

    def place(zone_id):
        here = dict(suspected=[x for x in suspected.values() if x["zone_id"] == zone_id],
                    confirmed=[x for x in confirmed if x["zone_id"] == zone_id],
                    meters=[m for m in meters if m["zone_id"] == zone_id],
                    devices=sum(d["active"] and d["zone_id"] == zone_id for d in devices.values()))
        state = ("suspected_loss" if here["suspected"] else "confirmed_loss" if here["confirmed"] else
                 "no_supported_anomaly" if any(m["status"] == "ok" for m in here["meters"]) else
                 "insufficient_evidence" if here["devices"] else "unmonitored")
        return dict(here, state=state)

    known = {z.id for z in zones}
    placed = [dict(place(z.id), id=z.id, name=z.name, kind=z.kind, parent_id=z.parent_id) for z in zones]
    return dict(site_id=site.id, data_origin=site.data_origin, window_days=DAYS, as_of=data["water"]["as_of"], zones=placed,
                unassigned=place(None) if any(d["zone_id"] not in known for d in devices.values()) else None,
                states=dict(suspected_loss="A current signal or open alert; the cause and any loss are unconfirmed.",
                            confirmed_loss="A before/after measurement showed a reduction after corrective work.",
                            no_supported_anomaly="Meters were compared with their baseline and no current signal is raised.",
                            insufficient_evidence="Devices are present but no consumption meter could be compared with a baseline.",
                            unmonitored="No device is registered in this zone."),
                note="Each zone shows only meters registered directly in it. Parent zones do not include their sub-zones.")


# ------------------------------------------------------------------------------------------------ score
def facility_waste(db, site, member):
    """Recorded collections with the existing reference analysis. Quantities are receipts when verified, otherwise stated estimates."""
    rows = db.scalars(select(WasteRecovery).where(WasteRecovery.tenant == site.tenant, WasteRecovery.site_id == site.id,
                                                  WasteRecovery.status != "cancelled").order_by(WasteRecovery.created_at.desc()).limit(200)).all()
    records, usable = [], []
    keys = {row.id: str(uuid.uuid5(uuid.NAMESPACE_URL, "regen-waste-recovery:" + row.id)) for row in rows}
    missions = {m.request_id: m for m in db.scalars(select(Mission).where(Mission.tenant == site.tenant, Mission.request_id.in_(keys.values())))}
    for row in rows:
        kg = row.actual_kg if row.status == "verified" else row.estimated_kg
        found = analyze_waste(row.material, kg if kg and kg <= 100000 else 1, narrative=False)
        guidance = None if "error" in found else {k: found.get(k) for k in (
            "status", "category", "recommended_pathway", "hazard_warning", "hidden_value_score")}
        request_id = keys[row.id]
        mission = missions.get(request_id)
        records.append(dict(recovery_view(row), quantity_kg=kg, quantity_basis="receipt" if row.status == "verified" else "stated_estimate",
                            guidance=guidance, mission_request_id=request_id,
                            mission=None if mission is None else dict(id=mission.id, state=mission.state) if visible(member, mission)
                            else dict(restricted=True)))
        if kg and kg <= 100000 and guidance:
            usable.append({"type": row.material, "quantity_kg": kg})
    return records, analyze_waste_batch(usable) if usable else None


@router.get("/sites/{site_id}/waste-recovery-view")
def waste_view(site_id: str, member: Member = Depends(expensive_member)):
    with Session(engine) as db:
        site = owned_site(db, site_id, member)
        config = current_config(db, site).config
        if "waste_to_wealth" not in config["modules"]:
            return disabled("waste_to_wealth")
        records, batch = facility_waste(db, site, member)
    revenue = {}
    for r in records:
        if r["actual"]:
            revenue[r["actual"]["currency"]] = revenue.get(r["actual"]["currency"], 0) + r["actual"]["revenue_minor"]
    verified = sum(r["actual"]["kg"] for r in records if r["actual"])
    return dict(status="ok" if records else "insufficient_data", needs=[] if records else ["A recorded collection for this site."],
                site_id=site.id, service_pin=config.get("pin"), records=records,
                totals=dict(verified_kg=round(verified, 3), verified_revenue_minor=revenue,
                            unverified_kg=round(sum(r["quantity_kg"] or 0 for r in records if not r["actual"]), 3),
                            without_quantity=sum(r["quantity_kg"] is None for r in records)),
                analysis=batch and {k: batch.get(k) for k in ("status", "total_kg", "circularity_score", "composition", "compliance_warnings",
                                                              "total_recovery_min_inr", "total_recovery_max_inr", "priced_mass_kg",
                                                              "valuation_basis", "kb_last_verified", "disclaimer")},
                note="Reference guidance and values are not buyer offers. Only a recorded receipt is revenue or a recovered quantity.")


@router.get("/sites/{site_id}/score")
def score(site_id: str, member: Member = Depends(expensive_member)):
    """The demo's heuristic weights applied to facility evidence only. Components without evidence are left out, never defaulted."""
    data, site, config, devices = _open(site_id, member)
    if "regen_score" not in config["modules"]:
        return disabled("regen_score")
    meters, components, missing = meter_excess(data, devices), [], {}
    for key, resource, divisor, unit, module in (("water", "water", WATER_DIVISOR_L, "L", "water"),
                                                 ("energy", "electricity", ENERGY_DIVISOR_KWH, "kWh", "energy")):
        counted, enough = supported(meters, resource)
        if module not in config["modules"]:
            missing[key] = "The %s module is not enabled." % module
        elif not enough:
            missing[key] = ("At least %d days of hours compared with a baseline on a %s meter, or disable the %s module "
                            "if this site does not monitor it." % (MIN_SPAN_DAYS, resource, module))
        else:
            weekly = sum(m["quantity"] * 7 / m["span_days"] for m in enough)
            components.append(dict(key=key, weight=REGEN_SCORE_WEIGHTS[key], value=round(saving_potential(weekly, 7, divisor), 1),
                                   basis="100 - weekly-equivalent excess (%.1f %s) / %d, from %d of %d meters." % (
                                       weekly, unit, divisor, len(enough), len(counted))))
    with Session(engine) as db:
        _, batch = facility_waste(db, site, member) if "waste_to_wealth" in config["modules"] else ([], None)
    if batch and batch.get("circularity_score") is not None:
        components.append(dict(key="waste", weight=REGEN_SCORE_WEIGHTS["waste"], value=batch["circularity_score"],
                               basis="Mass-weighted reference recovery potential of %.1f kg recorded in collections." % batch["total_kg"]))
    else:
        missing["waste"] = "A recorded collection with a quantity and a recognised material."
    for key in ("co2", "urgency", "feasibility"):
        missing[key] = "No facility evidence supports this component; the demo derives it from its illustrative action list."
    required = [m for m in ("water", "energy") if m in config["modules"]]
    note = ("A heuristic indicator with fixed absolute divisors, so larger facilities score lower for the same proportional excess. "
            "It is not a certification or a comparison between sites, and past scores are not stored.")
    if not required or any(m in missing for m in required):
        return dict(status="insufficient_data", needs=[missing[m] for m in required if m in missing] or ["Enable the water or energy module."],
                    components=components, unavailable=missing, note=note)
    covered = sum(c["weight"] for c in components)
    value = round(sum(c["weight"] * c["value"] for c in components) / covered, 1)
    return dict(status="partial", score=value, rating=severity_label(value), weighting_covered_pct=round(100 * covered), components=components,
                unavailable=missing, data_origin=site.data_origin, window_days=DAYS, as_of=data["water"]["as_of"], note=note)


# ------------------------------------------------------------------------------------------------ projections
def emissions(config, resource, day, quantity, unit):
    """CO2e from a dated, sourced factor in the site configuration. No default factor is assumed."""
    factors = [f for f in config.get("emission_factors", []) if f["resource"] == resource and f["valid_from"] <= day.isoformat()]
    if not factors:
        return insufficient("A sourced %s emission factor in the site configuration." % resource)
    factor = max(factors, key=lambda f: f["valid_from"])
    converted = quantity / VOLUME_TO_L[factor["unit"]] if unit == "L" else quantity
    return dict(status="estimate", kg_co2e=round(converted * factor["kg_co2e_per_unit"], 2),
                basis="%s kg CO2e per %s, valid from %s (source: %s)" % (factor["kg_co2e_per_unit"], factor["unit"], factor["valid_from"], factor["source"]))


def valued(config, resource, day, quantity, unit):
    return dict(status="estimate", quantity_per_year=round(quantity, 1), unit=unit, financial=money(config, resource, day, quantity, unit),
                emissions=emissions(config, resource, day, quantity, unit))


@router.get("/sites/{site_id}/projections")
def projections(site_id: str, member: Member = Depends(expensive_member), reduction_pct: float | None = Query(None, gt=0, le=100)):
    """Potential (baseline excess scaled to a year), estimated (potential x an assumed share) and verified (measured) stay separate."""
    data, site, config, devices = _open(site_id, member)
    meters = meter_excess(data, devices)
    today = utc_now().astimezone(ZoneInfo(config["timezone"])).date()
    out = []
    for _, resource, _, unit in RESOURCES:
        counted, enough = supported(meters, resource)
        if not counted:
            continue
        if not enough:
            potential = insufficient("At least %d days of hours compared with a baseline on a %s meter." % (MIN_SPAN_DAYS, resource))
            estimated = insufficient("A supported potential figure.")
        else:
            annual = sum(m["quantity"] * 365 / m["span_days"] for m in enough)
            potential = dict(valued(config, resource, today, annual, unit), meters_used=len(enough), meters_total=len(counted),
                             window_excess=round(sum(m["quantity"] for m in enough), 3), judged_days=min(m["span_days"] for m in enough),
                             basis="Use above the contextual baseline in the judged days, scaled to 365 days. Assumes those days are typical; "
                                   "it is not a measured loss.")
            estimated = (dict(valued(config, resource, today, annual * reduction_pct / 100, unit), assumed_reduction_pct=reduction_pct,
                              basis="Potential x the share you assumed an intervention removes.")
                         if reduction_pct else insufficient("The share of the excess you assume an intervention removes."))
        out.append(dict(resource=resource, potential=potential, estimated=estimated))
    with Session(engine) as db:
        verified = db.scalars(select(Outcome).where(Outcome.tenant == site.tenant, Outcome.site_id == site.id,
                                                    Outcome.category == "verified_saving").order_by(Outcome.created_at.desc()).limit(200)).all()
        verified = [outcome_view(o) for o in verified]
    return dict(status="ok" if out else "insufficient_data", needs=[] if out else ["A registered water or electricity meter."],
                site_id=site.id, data_origin=site.data_origin, currency=config["currency"], resources=out, verified=verified,
                note="Potential and estimated figures are conditional projections. Only verified entries were measured, each for its own period.")


# ------------------------------------------------------------------------------------------------ benchmark
@router.get("/sites/{site_id}/benchmark")
def facility_benchmark(site_id: str, member: Member = Depends(expensive_member), days: int = Query(7, ge=1, le=92)):
    with Session(engine) as db:
        site = owned_site(db, site_id, member)
        config = current_config(db, site).config
        if "benchmarking" not in config["modules"]:
            return disabled("benchmarking")
        version = current_config(db, site).version
    zone = ZoneInfo(config["timezone"])
    end = utc_now().astimezone(zone).replace(hour=0, minute=0, second=0, microsecond=0)
    start = datetime.combine(end.date() - timedelta(days=days), datetime.min.time(), tzinfo=zone)

    def compute():                                      # own session: it may run on the cache's refresh thread
        with Session(engine) as db:
            owner = db.get(Site, site_id)
            _, site_totals = totals(db, owner, zone, start.astimezone(timezone.utc), end.astimezone(timezone.utc), utc_now(), detail=False)
        return dict(site_id=site.id, data_origin=site.data_origin, period=dict(start=start.date().isoformat(),
                    end=(end.date() - timedelta(days=1)).isoformat(), days=days), site_totals=site_totals,
                    **benchmark(config, site_totals, days))

    # Authorized above; whole past days, so repeated requests reuse one result on the same terms as the live analysis.
    return _cached((site.tenant, site.id, version, "benchmark", days, end.date()), compute)


# ------------------------------------------------------------------------------------------------ action plan
@router.get("/sites/{site_id}/action-plan")
def action_plan(site_id: str, member: Member = Depends(expensive_member)):
    """Current signals with their fixed recommendation, joined to the alert and work order that already track them."""
    data, site, config, devices = _open(site_id, member)
    signals = signals_of(data)[:100]
    with Session(engine) as db:
        alerts = {a.dedup_key: a for a in db.scalars(select(MonAlert).where(
            MonAlert.tenant == site.tenant, MonAlert.site_id == site.id, MonAlert.dedup_key.in_(["intel:" + s["id"] for s in signals])))}
        orders = db.scalars(select(WorkOrder).where(WorkOrder.tenant == site.tenant, WorkOrder.site_id == site.id)
                            .order_by(WorkOrder.updated_at.desc()).limit(200)).all()
    brief = lambda o: dict(id=o.id, title=o.title, status=o.status, priority=o.priority, assigned_to=o.assigned_to, approved_by=o.approved_by,
                           verified=bool(o.verification), zone_id=o.zone_id)
    by_id, linked, items = {o.id: o for o in orders}, set(), []
    for s in signals:
        alert = alerts.get("intel:" + s["id"])
        order = alert and by_id.get(alert.work_order_id) or next((          # or one raised by hand for this same finding
            o for o in orders if o.status in OPEN_ORDER and not o.alert_id and o.device_id == s["device_id"] and o.title == s["title"]), None)
        if order:
            linked.add(order.id)
        defn = devices.get(s["device_id"], {}).get("metrics", {}).get(s["metric"], {})
        items.append(dict(signal_id=s["id"], type=s["type"], title=s["title"], severity=s["severity"], zone_id=devices.get(s["device_id"], {}).get("zone_id"),
                          device_id=s["device_id"], device_name=devices.get(s["device_id"], {}).get("name"), metric=s["metric"], observed_at=s["observed_at"],
                          occurrences=s["occurrences"], evidence=s["evidence"],
                          action=RECOMMENDATIONS.get(s["type"], "Staff inspection."),
                          verifiable=defn.get("quantity") in ("water_volume", "electricity_energy") and defn.get("kind") in ("counter", "interval"),
                          alert=dict(id=alert.id, status=alert.status) if alert else None, work_order=brief(order) if order else None))
    return dict(site_id=site.id, data_origin=site.data_origin, as_of=data["water"]["as_of"], items=items,
                sections={k: dict(status=data[k]["status"], needs=data[k].get("needs", [])) for k in ("water", "energy")},
                other_open_work_orders=[brief(o) for o in orders if o.id not in linked and o.status in OPEN_ORDER][:50],
                note="Recommendations are fixed inspection steps per signal type. Work needs a person to raise, approve and verify it.")


# ------------------------------------------------------------------------------------------------ investigations
class InvestigationInput(Input):
    request_id: uuid.UUID
    goal: Literal["water", "energy", "resource_review"]


FROZEN = ("id", "type", "severity", "title", "device_id", "metric", "zone_id", "observed_at", "occurrences", "data_origin", "evidence")


@router.post("/sites/{site_id}/investigations")
def investigate(site_id: str, body: InvestigationInput, member: Member = Depends(expensive_member)):
    """Open a persistent mission over a frozen copy of the current evidence. Steps, approval and verification reuse /analysis-missions."""
    data, site, config, _ = _open(site_id, member)
    inputs = dict(kind="analysis", site_id=site.id, goal=body.goal, request_id=str(body.request_id))
    plan = [k for k in ("water", "energy") if body.goal in (k, "resource_review") and k in config["modules"]]
    if not plan:
        raise HTTPException(422, "Enable the requested module in the site configuration.")
    plan.sort(key=lambda k: not data[k]["signals"])
    found = {k: findings_of(data[k]["signals"]) for k in plan}
    evidence = {k: dict(status=data[k]["status"], needs=data[k].get("needs", []), as_of=data[k]["as_of"],
                        meters_judged=sum(bool(m.get("hours_judged_against_baseline")) for m in data[k]["meters"]),
                        signals_total=len(found[k]), signals=[{f: s.get(f) for f in FROZEN} for s in found[k][:20]]) for k in plan}
    with Session(engine) as db:
        query = select(Mission).where(Mission.tenant == member.tenant, Mission.request_id == str(body.request_id))
        row = db.scalar(query)
        if row is None:
            row = Mission(id=str(uuid.uuid4()), tenant=member.tenant, inputs=inputs, request_id=str(body.request_id), state="planned",
                          result=dict(pending=plan, findings=[], attempts={}, options=[], evidence=evidence, data_origin=site.data_origin),
                          events=[event("Decision Engine Agent", "planned", tools=plan, by=member.subject,
                                        reason="Froze the current deterministic evaluation. No language model is used.")])
            db.add(row)
            try:
                db.commit()
            except IntegrityError:
                db.rollback()
                row = db.scalar(query)
        if row is None or row.inputs != inputs:
            raise HTTPException(409, "Request identifier already used for different inputs.")
        return snapshot(row)


@router.get("/sites/{site_id}/investigations")
def investigations(site_id: str, member: Member = Depends(require_member)):
    with Session(engine) as db:
        site = owned_site(db, site_id, member)
        rows = db.scalars(select(Mission).where(Mission.tenant == member.tenant, Mission.inputs["site_id"].as_string() == site.id,
                                               Mission.inputs["kind"].as_string() == "analysis").limit(500)).all()
        rows.sort(key=lambda r: r.events[0]["at"], reverse=True)
        return dict(investigations=[snapshot(r) for r in rows[:20]])


def investigation_step(result, evidence):
    """One deterministic step over the frozen evidence; mutates the new result and returns (agent, reason, state)."""
    pending = list(result["pending"])
    key = pending.pop(0)
    section = result["evidence"][key]
    agent = "Water Leakage Agent" if key == "water" else "Energy Optimization Agent"
    evidence.update(domain=key, as_of=section["as_of"], meters_judged=section["meters_judged"], signals=[s["id"] for s in section["signals"]])
    if section["signals"]:
        result["findings"] = [*result["findings"], *[
            dict(signal_id=s["id"], title=s["title"], severity=s["severity"], zone_id=s["zone_id"], device_id=s["device_id"], metric=s["metric"],
                 occurrences=s["occurrences"], evidence=s["evidence"], action=RECOMMENDATIONS.get(s["type"], "Staff inspection."),
                 evidence_type="measurement_signal")
            for s in section["signals"]]]
        reason = "%d current signal(s) with their measured evidence. The cause requires inspection." % len(section["signals"])
    elif section["status"] != "ok" or not section["meters_judged"]:
        reason = "Insufficient evidence: no meter could be compared with a baseline, so nothing is concluded."
    else:
        reason = "%d meter(s) compared with their baseline; no current signal is raised." % section["meters_judged"]
    result["attempts"] = {**result["attempts"], key: 1}
    result["pending"] = pending
    return agent, reason, "in_progress" if pending else "awaiting_approval" if result["findings"] else "no_feasible_action"
