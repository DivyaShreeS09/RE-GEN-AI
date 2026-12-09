from fastapi.testclient import TestClient
from sqlalchemy.exc import IntegrityError
import pytest

from main import app
from tests.facility_fixtures import config, make_site, staff


def test_builtin_templates_are_suggestions_only(token_for):
    client = staff(token_for, "tpl-a")
    body = client.get("/v1/facility-templates").json()
    types = {t["facility_type"] for t in body["templates"]}
    assert types == {"university", "apartment", "hotel", "office", "hospital", "industrial", "commercial", "custom"}
    for template in body["templates"]:
        assert not {"readings", "observations", "tariffs", "partners", "savings"} & set(template)
    custom = dict(key="my-clinic", name="My clinic", facility_type="hospital", suggested_zones=[dict(name="Ward", kind="floor", children=[])],
                  kpis=["litres per bed day"])
    assert client.post("/v1/facility-templates", json=custom).status_code == 201
    assert client.post("/v1/facility-templates", json=custom).status_code == 409
    assert "my-clinic" in [t["key"] for t in client.get("/v1/facility-templates").json()["templates"]]
    other = staff(token_for, "tpl-b").get("/v1/facility-templates").json()["templates"]
    assert "my-clinic" not in [t["key"] for t in other]


def test_custom_facility_configured_without_code_and_arbitrary_nesting(token_for):
    client = staff(token_for, "custom-a")
    site = make_site(client, "Fish processing plant", facility_type="custom", pin=None, modules=["water", "energy", "hardware"],
                     operating_context=dict(label="two-shift", denominator="tonnes_processed", value=42.5, source="plant log fixture"))
    parent = None
    for depth in range(6):
        response = client.post("/v1/sites/%s/zones" % site, json=dict(name="Level %d" % depth, kind="stage", parent_id=parent))
        assert response.status_code == 201
        parent = response.json()["id"]
        assert response.json()["depth"] == depth
    asset = client.post("/v1/sites/%s/assets" % site, json=dict(name="Brine pump", asset_type="pump", zone_id=parent,
                                                                attributes=dict(rated_power_kw=7.5))).json()
    tree = client.get("/v1/sites/%s/hierarchy" % site).json()
    node = tree["zones"][0]
    for _ in range(5):
        node = node["children"][0]
    assert node["assets"][0]["id"] == asset["id"]
    assert client.get("/v1/sites/%s" % site).json()["config"]["operating_context"]["denominator"] == "tonnes_processed"


def test_template_zones_are_structure_only(token_for):
    client = staff(token_for, "tpl-zones")
    site = make_site(client, "Hotel", template="hotel", zones=True, facility_type="hotel")
    zones = client.get("/v1/sites/%s/zones" % site).json()
    assert any(z["name"] == "Guest wing" for z in zones) and all(z["attributes"] == {"origin": "template"} for z in zones)
    assert client.get("/v1/devices", params=dict(site_id=site)).json() == []
    cfg = client.get("/v1/sites/%s" % site).json()["config"]
    assert cfg["template"] == "hotel" and cfg["kpis"] and cfg["tariffs"] == []


@pytest.mark.parametrize("bad", [
    dict(timezone="Mars/Olympus"), dict(currency="inr"), dict(pin="012345"), dict(pin=None),
    dict(facility_type="spaceport"), dict(units={"water_volume": "parsec"}), dict(modules=["water", "water"]),
    dict(holidays=[dict(date="2026-01-26", name="a"), dict(date="2026-01-26", name="b")]),
    dict(tariffs=[dict(resource="water", unit="kL", price_minor_per_unit=100, valid_from="2026-01-01", valid_to="2026-06-30", source="doc"),
                  dict(resource="water", unit="kL", price_minor_per_unit=120, valid_from="2026-06-30", source="doc")]),
    dict(schedules=[dict(name="x", days=["mon"], start="18:00", end="08:00")]),
    dict(operating_context=dict(value=10)), dict(policies=dict(raw_retention_days=90, rollup_retention_days=30)),
    dict(thresholds=[dict(id="a", quantity="nonsense", comparator=">", value=1)]), dict(unexpected=True),
])
def test_invalid_configuration_rejected(token_for, bad):
    client = staff(token_for, "validate")
    response = client.post("/v1/sites", json=dict(name="x" + str(abs(hash(str(bad)))), config=config(**bad)))
    assert response.status_code == 422


def test_configuration_is_versioned_and_concurrency_safe(token_for):
    client = staff(token_for, "versions")
    site = make_site(client)
    update = dict(expected_version=1, comment="Add tariff", config=config(tariffs=[dict(
        resource="electricity", unit="kWh", price_minor_per_unit=850, valid_from="2026-04-01", source="fixture bill")]))
    assert client.post("/v1/sites/%s/config" % site, json=update).json() == {"version": 2}
    assert client.post("/v1/sites/%s/config" % site, json=update).status_code == 409
    versions = client.get("/v1/sites/%s/config/versions" % site).json()
    assert [v["version"] for v in versions] == [2, 1]
    assert [s["config_version"] for s in client.get("/v1/sites").json()] == [2]       # the list reports the same version
    assert client.get("/v1/sites/%s/config/1" % site).json()["config"]["tariffs"] == []
    assert client.get("/v1/sites/%s" % site).json()["config"]["tariffs"][0]["price_minor_per_unit"] == 850
    viewer = staff(token_for, "versions", "viewer")
    assert viewer.post("/v1/sites/%s/config" % site, json=dict(update, expected_version=2)).status_code == 403
    assert viewer.get("/v1/sites/%s" % site).status_code == 200


def test_behaviour_comes_from_configuration():
    from datetime import date, datetime, timezone
    from core.facility import FacilityConfig, is_open, tariff_at
    cfg = FacilityConfig(**config(schedules=[dict(name="Office", days=["mon", "tue", "wed", "thu", "fri"], start="09:00", end="17:00")],
                                  holidays=[dict(date="2026-12-07", name="Fixture holiday")],
                                  tariffs=[dict(resource="water", unit="kL", price_minor_per_unit=90, valid_from="2026-01-01", valid_to="2026-12-31", source="fixture")])
                         ).model_dump(mode="json")
    monday_ist_10 = datetime(2026, 12, 14, 4, 30, tzinfo=timezone.utc)   # 10:00 IST
    assert is_open(cfg, monday_ist_10)
    assert not is_open(cfg, datetime(2026, 12, 7, 4, 30, tzinfo=timezone.utc))  # holiday
    assert not is_open(cfg, datetime(2026, 12, 13, 4, 30, tzinfo=timezone.utc))  # Sunday
    assert tariff_at(cfg, "water", date(2026, 6, 1))["price_minor_per_unit"] == 90
    assert tariff_at(cfg, "water", date(2027, 1, 1)) is None and tariff_at(cfg, "electricity", date(2026, 6, 1)) is None


def test_zone_move_rejects_cycles_and_updates_depth(token_for):
    client = staff(token_for, "moves")
    site = make_site(client)
    ids = []
    for name in "abc":
        ids.append(client.post("/v1/sites/%s/zones" % site, json=dict(name=name, parent_id=ids[-1] if ids else None)).json()["id"])
    assert client.post("/v1/zones/%s/move" % ids[0], json=dict(parent_id=ids[2])).status_code == 422
    assert client.post("/v1/zones/%s/move" % ids[1], json=dict(parent_id=None)).status_code == 200
    depths = {z["name"]: z["depth"] for z in client.get("/v1/sites/%s/zones" % site).json()}
    assert depths == dict(a=0, b=0, c=1)


def test_tenant_isolation_across_every_facility_object(token_for):
    owner, intruder = staff(token_for, "iso-owner"), staff(token_for, "iso-other")
    site = make_site(owner, "Private site")
    zone = owner.post("/v1/sites/%s/zones" % site, json=dict(name="Z")).json()["id"]
    asset = owner.post("/v1/sites/%s/assets" % site, json=dict(name="A", asset_type="pump")).json()["id"]
    for path in ("/v1/sites/%s" % site, "/v1/sites/%s/zones" % site, "/v1/sites/%s/assets" % site, "/v1/sites/%s/hierarchy" % site,
                 "/v1/sites/%s/config/versions" % site, "/v1/sites/%s/config/1" % site, "/v1/assets/%s/maintenance" % asset,
                 "/v1/sites/%s/analysis" % site):
        assert intruder.get(path).status_code == 404, path
    assert intruder.get("/v1/sites").json() == []
    assert intruder.post("/v1/sites/%s/zones" % site, json=dict(name="Q")).status_code == 404
    mine = make_site(intruder, "Mine")
    assert intruder.post("/v1/sites/%s/zones" % mine, json=dict(name="Q", parent_id=zone)).status_code == 404
    assert intruder.post("/v1/sites/%s/assets" % mine, json=dict(name="Q", asset_type="x", zone_id=zone)).status_code == 404
    assert intruder.post("/v1/zones/%s/move" % zone, json=dict(parent_id=None)).status_code == 404
    assert intruder.post("/v1/assets/%s/maintenance" % asset, json=dict(kind="service", reference="r", performed_at="2026-01-01T00:00:00Z")).status_code == 404
    assert intruder.post("/v1/sites/%s/config" % site, json=dict(expected_version=1, comment="x", config=config())).status_code == 404


def test_maintenance_metadata_and_future_dates(token_for):
    client = staff(token_for, "maint")
    site = make_site(client)
    asset = client.post("/v1/sites/%s/assets" % site, json=dict(name="Pump", asset_type="pump")).json()["id"]
    ok = dict(kind="service", reference="WO-1", performed_at="2026-01-01T00:00:00Z")
    assert client.post("/v1/assets/%s/maintenance" % asset, json=ok).status_code == 201
    assert client.post("/v1/assets/%s/maintenance" % asset, json=dict(ok, performed_at="2999-01-01T00:00:00Z")).status_code == 422
    assert client.get("/v1/assets/%s/maintenance" % asset).json()[0]["reference"] == "WO-1"


def test_database_rejects_cross_tenant_relationships():
    from sqlalchemy.orm import Session
    from core.database import engine
    from core.facility import Site, Zone
    if engine.dialect.name != "postgresql":
        pytest.skip("Composite foreign keys are enforced by PostgreSQL; SQLite leaves them off by default.")
    with Session(engine) as db:
        db.add_all([Site(id="s" * 32, tenant="fk-a", name="a", facility_type="custom")])
        db.commit()
        db.add(Zone(id="z" * 32, tenant="fk-b", site_id="s" * 32, name="bad", kind="x", depth=0, attributes={}))
        with pytest.raises(IntegrityError):
            db.commit()


def test_templates_suggest_each_schedule_once():
    from core.facility import builtin_templates
    for template in builtin_templates():
        names = [s["name"] for s in template["suggested_schedules"]]
        assert len(names) == len(set(names)), template["key"]
