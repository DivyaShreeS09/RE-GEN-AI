"""Synthetic fixtures for facility and hardware tests. Every value is invented test data."""
from datetime import datetime, timedelta, timezone

from fastapi.testclient import TestClient
from main import app

UTC = timezone.utc


def staff(token_for, tenant, role="admin"):
    return TestClient(app, headers={"Authorization": token_for(tenant, role)})


def config(**over):
    base = dict(facility_type="hotel", timezone="Asia/Kolkata", currency="INR", pin="600001")
    base.update(over)
    return base


def make_site(client, name="Fixture site", origin="real", template=None, zones=False, **cfg):
    body = dict(name=name, data_origin=origin, config=config(**cfg))
    if template:
        body.update(template=template, apply_template_zones=zones)
    response = client.post("/v1/sites", json=body)
    assert response.status_code == 201, response.text
    return response.json()["id"]


def metric(key, quantity, kind, **extra):
    return dict(key=key, quantity=quantity, kind=kind, **extra)


def make_device(client, site_id, metrics, simulated=False, name="Fixture device", **extra):
    response = client.post("/v1/devices", json=dict(name=name, site_id=site_id, metrics=metrics, simulated=simulated, **extra))
    assert response.status_code == 201, response.text
    created = response.json()
    anonymous = TestClient(app)
    provisioned = anonymous.post("/v1/provision", json=dict(device_id=created["id"], enrollment_code=created["enrollment_code"]))
    assert provisioned.status_code == 200, provisioned.text
    return created["id"], provisioned.json()["device_token"]


def calibrate(client, device_id, days_valid=365, status="pass", metric=None):
    now = datetime.now(UTC)
    response = client.post("/v1/devices/%s/calibrations" % device_id, json=dict(
        performed_at=(now - timedelta(days=400)).isoformat(), valid_until=(now + timedelta(days=days_valid)).isoformat(),
        status=status, reference="fixture-cal", metric=metric))
    assert response.status_code == 201, response.text


_counter = [0]


def push(device_id, token, observations, batch_id=None, sent_at=None, client=None):
    _counter[0] += 1
    client = client or TestClient(app)
    return client.post("/v1/devices/%s/telemetry" % device_id, headers={"Authorization": "Bearer " + token}, json=dict(
        batch_id=batch_id or "fixture-batch-%d" % _counter[0], sent_at=(sent_at or datetime.now(UTC)).isoformat(),
        observations=observations))


def obs(metric_key, at, value, unit):
    return dict(metric=metric_key, observed_at=at.isoformat(), value=value, unit=unit)


def hour_floor(moment=None):
    moment = moment or datetime.now(UTC)
    return moment.replace(minute=0, second=0, microsecond=0)
