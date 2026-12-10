"""Tests for SQLite persistence: save_run, get_history, and /history endpoint."""
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from core.database import save_run, get_history, Base, engine

Base.metadata.create_all(engine)  # idempotent: ensures tables exist

from fastapi.testclient import TestClient
from main import app

import pytest


@pytest.fixture(autouse=True)
def authenticated_client(token_for, monkeypatch):
    monkeypatch.setitem(client.headers, "Authorization", token_for())


client = TestClient(app)


class TestSaveAndHistory:
    def test_save_run_returns_int_id(self):
        rid = save_run(
            org_name="TestCorp", org_type="University",
            coverage_pct=80.0, confidence_pct=75.0,
            regen_before=55.0, regen_after=72.0,
            wasted_liters=1200.0, wasted_kwh=340.0, co2_kg=300.0,
            tenant="fixture", payload_dict={"test": True},
        )
        assert isinstance(rid, int) and rid > 0

    def test_get_history_returns_saved_row(self):
        save_run(
            org_name="HistOrg", org_type="Hospital",
            coverage_pct=60.0, confidence_pct=70.0,
            regen_before=40.0, regen_after=60.0,
            wasted_liters=500.0, wasted_kwh=100.0, co2_kg=90.0,
            tenant="fixture", payload_dict={},
        )
        runs = get_history("HistOrg", tenant="fixture")
        assert len(runs) >= 1
        assert runs[0]["org_name"] == "HistOrg"
        assert runs[0]["regen_score_before"] == 40.0

    def test_history_nonexistent_org_returns_empty(self):
        runs = get_history("OrgThatDoesNotExist_xyz123", tenant="fixture")
        assert runs == []


class TestHistoryEndpoint:
    def test_history_endpoint_empty_org(self):
        r = client.get("/history/NoSuchOrg_abc987")
        assert r.status_code == 200
        data = r.json()
        assert data["runs"] == []
        assert data["org_name"] == "NoSuchOrg_abc987"

    def test_history_endpoint_returns_saved_data(self):
        save_run(
            org_name="EndpointOrg", org_type="Factory",
            coverage_pct=100.0, confidence_pct=90.0,
            regen_before=65.0, regen_after=80.0,
            wasted_liters=800.0, wasted_kwh=200.0, co2_kg=180.0,
            tenant="fixture", payload_dict={},
        )
        r = client.get("/history/EndpointOrg")
        assert r.status_code == 200
        data = r.json()
        assert len(data["runs"]) >= 1
        assert data["runs"][0]["regen_score_before"] == 65.0


def test_revision_one_preserves_unassigned_legacy_analysis():
    from sqlalchemy import create_engine, select
    from sqlalchemy.orm import Session
    from core.database import AnalysisRun, RunOwner
    from core.schema import SchemaRevision, upgrade
    legacy = create_engine("sqlite://")
    AnalysisRun.__table__.create(legacy)
    with Session(legacy) as db:
        old = AnalysisRun(org_name="Synthetic legacy facility", org_type="University", payload="{}")
        db.add(old)
        db.commit()
        identifier = old.id
    upgrade(legacy)
    upgrade(legacy)
    with Session(legacy) as db:
        assert db.get(AnalysisRun, identifier).org_name == "Synthetic legacy facility"
        assert db.get(RunOwner, identifier) is None
        assert db.scalars(select(SchemaRevision.version)).all() == [8]
        from sqlalchemy import inspect
        assert inspect(legacy).has_table("execution_jobs")
    legacy.dispose()

def test_upgrade_revision_one_and_restore_synthetic_backup(tmp_path):
    import sqlite3
    from sqlalchemy import create_engine, inspect
    from core.schema import SchemaRevision, upgrade
    source, restored = (tmp_path / name for name in ("fixture.db", "restored.db"))
    target = create_engine(f"sqlite:///{source}")
    SchemaRevision.__table__.create(target)
    with target.begin() as conn:
        conn.execute(SchemaRevision.__table__.insert().values(version=1))
        conn.exec_driver_sql("CREATE TABLE fixture_marker (id INTEGER PRIMARY KEY)")
        conn.exec_driver_sql("INSERT INTO fixture_marker VALUES (19)")
    upgrade(target)
    target.dispose()
    with sqlite3.connect(source) as src, sqlite3.connect(restored) as dst:
        src.backup(dst)
    target = create_engine(f"sqlite:///{restored}")
    upgrade(target)
    with target.connect() as conn:
        assert conn.exec_driver_sql("SELECT id FROM fixture_marker").scalar_one() == 19
        assert conn.exec_driver_sql("SELECT version FROM regen_schema_revision").scalar_one() == 8
        assert inspect(conn).has_table("execution_jobs")
        assert inspect(conn).has_table("mission_inference_budgets")
    target.dispose()


def test_revision_three_upgrades_additively_to_universal_facility_schema(tmp_path):
    from sqlalchemy import create_engine, inspect
    from core.database import AnalysisRun, RunOwner
    from core.execution_queue import ExecutionJob
    from core.database import MissionInferenceBudget
    from core.schema import REVISION_4_MODELS, REVISION_5_MODELS, REVISION_6_MODELS, REVISION_7_MODELS, REVISION_8_MODELS, SchemaRevision, upgrade
    from core.telemetry import Device, Observation
    target = create_engine(f"sqlite:///{tmp_path / 'rev3.db'}")
    for table in (SchemaRevision, AnalysisRun, RunOwner, ExecutionJob, MissionInferenceBudget, Device, Observation):
        table.__table__.create(target)
    with target.begin() as conn:
        conn.execute(SchemaRevision.__table__.insert().values(version=3))
        conn.exec_driver_sql("INSERT INTO analysis_runs (org_name, org_type, created_at, payload) VALUES ('Synthetic revision-three site', 'University', '2026-01-01 00:00:00', '{}')")
        conn.exec_driver_sql("INSERT INTO analysis_run_owners VALUES (1, 'tenant-three')")
        conn.exec_driver_sql("INSERT INTO meter_devices VALUES ('legacy-meter', 'tenant-three', '{}', 'hash')")
    assert not inspect(target).has_table("facility_sites")
    upgrade(target)
    upgrade(target)
    with target.connect() as conn:
        assert conn.exec_driver_sql("SELECT version FROM regen_schema_revision").scalar_one() == 8
        assert all(inspect(conn).has_table(m.__tablename__) for m in (*REVISION_4_MODELS, *REVISION_5_MODELS, *REVISION_6_MODELS, *REVISION_7_MODELS, *REVISION_8_MODELS))
        assert conn.exec_driver_sql("SELECT org_name FROM analysis_runs").scalar_one() == "Synthetic revision-three site"
        assert conn.exec_driver_sql("SELECT tenant FROM analysis_run_owners").scalar_one() == "tenant-three"
        assert conn.exec_driver_sql("SELECT id FROM meter_devices").scalar_one() == "legacy-meter"
        indexes = {i["name"] for i in inspect(conn).get_indexes("hw_observations")}
        assert "ix_hw_obs_tenant_time" in indexes and "ix_hw_obs_range" not in indexes   # revision 6 drops the duplicate
    target.dispose()


def test_revision_four_upgrades_additively_to_operational_schema(tmp_path):
    from sqlalchemy import create_engine, inspect
    from core.database import Base
    from core.schema import REVISION_4_MODELS, REVISION_5_MODELS, REVISION_6_MODELS, SchemaRevision, upgrade
    target = create_engine(f"sqlite:///{tmp_path / 'rev4.db'}")
    base = {t for t in Base.metadata.tables if t not in {m.__tablename__ for m in (*REVISION_5_MODELS, *REVISION_6_MODELS)}}
    Base.metadata.create_all(target, tables=[Base.metadata.tables[t] for t in base])
    with target.begin() as conn:
        SchemaRevision.__table__.create(conn, checkfirst=True)
        conn.execute(SchemaRevision.__table__.insert().values(version=4))
        conn.exec_driver_sql("INSERT INTO facility_sites (id, tenant, name, facility_type, data_origin, archived, created_at) VALUES ('s1', 't1', 'Existing site', 'custom', 'real', 0, '2026-01-01 00:00:00')")
    assert not inspect(target).has_table("mon_alerts")
    upgrade(target)
    upgrade(target)
    with target.connect() as conn:
        assert conn.exec_driver_sql("SELECT version FROM regen_schema_revision").scalar_one() == 8
        assert all(inspect(conn).has_table(m.__tablename__) for m in (*REVISION_5_MODELS, *REVISION_6_MODELS))
        assert conn.exec_driver_sql("SELECT name FROM facility_sites").scalar_one() == "Existing site"
    target.dispose()


def test_universal_schema_compiles_for_postgresql_with_composite_tenant_keys():
    """Offline DDL check; the live PostgreSQL suite exercises the same tables when REGEN_TEST_POSTGRES=1."""
    from sqlalchemy.dialects import postgresql
    from sqlalchemy.schema import CreateTable
    from core.schema import REVISION_4_MODELS, REVISION_5_MODELS
    ddl = {m.__tablename__: str(CreateTable(m.__table__).compile(dialect=postgresql.dialect())) for m in (*REVISION_4_MODELS, *REVISION_5_MODELS)}
    assert "BIGSERIAL" in ddl["hw_observations"] and "TIMESTAMP WITH TIME ZONE" in ddl["hw_observations"]
    for table in ("facility_zones", "facility_assets", "hw_devices", "hw_observations"):
        assert "FOREIGN KEY(tenant" in ddl[table] and "ON DELETE RESTRICT" in ddl[table], table
    assert "UNIQUE (tenant, id)" in ddl["hw_devices"] and "UNIQUE (device_id, metric, observed_at)" in ddl["hw_observations"]


def test_failed_postgresql_migration_rolls_back_completely_and_can_be_retried():
    """Audit 4: a migration that fails part-way leaves the database at its old revision, and the retry succeeds."""
    import os
    import pytest
    if os.environ.get("REGEN_TEST_POSTGRES") != "1":
        pytest.skip("Needs the PostgreSQL integration target (transactional DDL).")
    from uuid import uuid4
    import psycopg
    from sqlalchemy import create_engine, event, inspect
    from sqlalchemy.engine import make_url
    from core.database import Base
    from core.schema import REVISION_4_MODELS, REVISION_5_MODELS, REVISION_6_MODELS, SchemaRevision, upgrade
    dsn = os.environ["REGEN_TEST_POSTGRES_DSN"]
    schema = "migration_" + uuid4().hex
    with psycopg.connect(dsn, autocommit=True) as plain:
        plain.execute(psycopg.sql.SQL("CREATE SCHEMA {}").format(psycopg.sql.Identifier(schema)))
    url = make_url(dsn).set(drivername="postgresql+psycopg").update_query_dict({"options": "-csearch_path=" + schema})
    target = create_engine(url)
    try:
        base = {t for t in Base.metadata.tables if t not in {m.__tablename__ for m in (*REVISION_5_MODELS, *REVISION_6_MODELS)}}
        Base.metadata.create_all(target, tables=[Base.metadata.tables[t] for t in base])
        with target.begin() as conn:
            SchemaRevision.__table__.create(conn, checkfirst=True)
            conn.execute(SchemaRevision.__table__.insert().values(version=4))

        @event.listens_for(target, "before_cursor_execute")
        def fail_at_the_end(conn, cursor, statement, parameters, context, executemany):
            if statement.startswith("UPDATE regen_schema_revision"):
                raise RuntimeError("injected failure after the new tables were created")
        with pytest.raises(Exception, match="injected failure"):
            upgrade(target)
        event.remove(target, "before_cursor_execute", fail_at_the_end)
        with target.connect() as conn:
            assert conn.exec_driver_sql("SELECT version FROM regen_schema_revision").scalar_one() == 4
            assert not any(inspect(conn).has_table(m.__tablename__) for m in (*REVISION_5_MODELS, *REVISION_6_MODELS))    # nothing half-applied
        upgrade(target)
        with target.connect() as conn:
            assert conn.exec_driver_sql("SELECT version FROM regen_schema_revision").scalar_one() == 8
            assert all(inspect(conn).has_table(m.__tablename__) for m in (*REVISION_5_MODELS, *REVISION_6_MODELS))
    finally:
        target.dispose()
        with psycopg.connect(dsn, autocommit=True) as plain:
            plain.execute(psycopg.sql.SQL("DROP SCHEMA {} CASCADE").format(psycopg.sql.Identifier(schema)))


def _revision_seven_database(target):
    """A database exactly as revision 7 left it: every table except the revision 8 ones, one real-looking facility row."""
    from core.database import Base
    from core.schema import REVISION_8_MODELS, SchemaRevision
    skipped = {m.__tablename__ for m in REVISION_8_MODELS}
    Base.metadata.create_all(target, tables=[t for name, t in Base.metadata.tables.items() if name not in skipped])
    with target.begin() as conn:
        SchemaRevision.__table__.create(conn, checkfirst=True)
        conn.execute(SchemaRevision.__table__.insert().values(version=7))
        conn.exec_driver_sql("INSERT INTO facility_sites (id, tenant, name, facility_type, data_origin, archived, created_at) VALUES ('s7', 'tenant-seven', 'Revision seven site', 'custom', 'real', false, '2026-01-01 00:00:00')")


def test_revision_seven_upgrades_to_organizations_without_touching_existing_records(tmp_path):
    from sqlalchemy import create_engine, inspect
    from core.schema import REVISION_8_MODELS, upgrade
    target = create_engine(f"sqlite:///{tmp_path / 'rev7.db'}")
    _revision_seven_database(target)
    assert not inspect(target).has_table("organizations")
    upgrade(target)
    upgrade(target)                                   # idempotent
    with target.connect() as conn:
        assert conn.exec_driver_sql("SELECT version FROM regen_schema_revision").scalar_one() == 8
        assert all(inspect(conn).has_table(m.__tablename__) for m in REVISION_8_MODELS)
        assert conn.exec_driver_sql("SELECT name FROM facility_sites").scalar_one() == "Revision seven site"
        assert conn.exec_driver_sql("SELECT count(*) FROM organizations").scalar_one() == 0     # no organization is invented
    target.dispose()


def test_postgresql_revision_seven_to_eight_migration_preserves_records_and_is_repeatable():
    import os
    import pytest
    if os.environ.get("REGEN_TEST_POSTGRES") != "1":
        pytest.skip("Needs the PostgreSQL integration target.")
    from uuid import uuid4
    import psycopg
    from sqlalchemy import create_engine, inspect
    from sqlalchemy.engine import make_url
    from core.schema import REVISION_8_MODELS, upgrade
    dsn = os.environ["REGEN_TEST_POSTGRES_DSN"]
    schema = "rev8_" + uuid4().hex
    with psycopg.connect(dsn, autocommit=True) as plain:
        plain.execute(psycopg.sql.SQL("CREATE SCHEMA {}").format(psycopg.sql.Identifier(schema)))
    target = create_engine(make_url(dsn).set(drivername="postgresql+psycopg").update_query_dict({"options": "-csearch_path=" + schema}))
    try:
        _revision_seven_database(target)
        upgrade(target)
        upgrade(target)
        with target.connect() as conn:
            assert conn.exec_driver_sql("SELECT version FROM regen_schema_revision").scalar_one() == 8
            assert all(inspect(conn).has_table(m.__tablename__) for m in REVISION_8_MODELS)
            assert conn.exec_driver_sql("SELECT name FROM facility_sites").scalar_one() == "Revision seven site"
            constraints = {c["name"] for c in inspect(conn).get_unique_constraints("organizations")}
            assert any("created_by" in name for name in constraints)      # one organization per account is a database guarantee
    finally:
        target.dispose()
        with psycopg.connect(dsn, autocommit=True) as plain:
            plain.execute(psycopg.sql.SQL("DROP SCHEMA {} CASCADE").format(psycopg.sql.Identifier(schema)))
