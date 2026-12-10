# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""The revisions after the baseline that rename the node table and its references.

A database the baseline built holds ``waypoints`` and ``waypoint_id`` columns;
the models map ``nodes`` and ``node_id``. These tests build such a database
with rows in every table the rename touches, upgrade it, and check that the
rows, their ids and their links survive; that every revision can run again;
that the tables startup's schema repair leaves behind converge; and that the
upgraded schema equals the models.
"""

import json
from pathlib import Path
from typing import Any

import pytest
from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.config import Config
from alembic.runtime.migration import MigrationContext
from alembic.script import ScriptDirectory
from sqlalchemy import Connection, column, create_engine, func, inspect, select, table, text

from src.infrastructure.database import Base, fixup_pre_alembic_schema, register_models
from tests._products import default_test_packs
from tests.integration.test_migrations import _core_model_tables

ALEMBIC_INI = Path(__file__).resolve().parents[2] / "alembic.ini"
BASELINE = "a19fe1eb81ec"

LEGACY_ID = "WP-AUTO-AA:BB:CC:DD:EE:01"
NODE_IDS = [LEGACY_ID, "WP-AUTO-AA:BB:CC:DD:EE:02", "wp-1"]
NAMES_BEFORE = ["WP-1", "WP-2", "Lab-7"]
NAMES_AFTER = ["N-1", "N-2", "Lab-7"]
JSON_TABLES = {
    "firmware_rollouts": "rollout_id",
    "firmware_update_batches": "batch_id",
    "mfota_sessions": "campaign_id",
    "mfota_updates": "update_id",
}
COUNTED = ["nodes", "device_notes", "property_sync", "mesh_rollups", "audit_log", *JSON_TABLES]


def _cfg(conn: Connection) -> Config:
    cfg = Config(str(ALEMBIC_INI))
    cfg.attributes["connection"] = conn
    return cfg


def _script() -> ScriptDirectory:
    return ScriptDirectory.from_config(Config(str(ALEMBIC_INI)))


def _rename_revisions() -> list[str]:
    """The revisions after the baseline, oldest first."""
    chain = [rev.revision for rev in _script().walk_revisions(base="base", head="heads")]
    chain.reverse()
    return chain[chain.index(BASELINE) + 1 :]


def _ledger(conn: Connection) -> list[str]:
    return [row[0] for row in conn.execute(text("SELECT version_num FROM alembic_version"))]


def _fill_baseline(conn: Connection) -> None:
    """Rows in every table the rename touches, as a 0.7.0 gateway wrote them."""
    for node_id, name, n in zip(NODE_IDS, NAMES_BEFORE, range(1, 4), strict=True):
        conn.execute(
            text("INSERT INTO waypoints (waypoint_id, device_id, name, is_detached) VALUES (:id, :dev, :name, 0)"),
            {"id": node_id, "dev": f"AA:BB:CC:DD:EE:0{n}", "name": name},
        )
    conn.execute(
        text(
            "INSERT INTO device_notes (id, waypoint_id, body, created_at) VALUES "
            "(1, :a, 'first note', '2026-01-01 00:00:00'), (2, :b, 'second note', '2026-01-02 00:00:00')"
        ),
        {"a": LEGACY_ID, "b": "wp-1"},
    )
    conn.execute(
        text(
            "INSERT INTO property_sync (waypoint_id, feature_set, prop, desired, auto_captured) VALUES "
            "(:a, 'led', 'mode', '\"on\"', 0), (:b, 'led', 'mode', '\"off\"', 0)"
        ),
        {"a": LEGACY_ID, "b": "wp-1"},
    )
    conn.execute(
        text(
            "INSERT INTO mesh_rollups (id, waypoint_id, bucket_start, bucket_end, polls, responses, rssi_samples) "
            "VALUES (1, :a, '2026-01-01 00:00:00', '2026-01-01 01:00:00', 10, 9, 0)"
        ),
        {"a": LEGACY_ID},
    )
    ids = json.dumps(NODE_IDS)
    conn.execute(
        text(
            "INSERT INTO firmware_rollouts (rollout_id, created_at, created_by, waypoint_ids, firmware_targets, "
            "stage_percentages, auto_advance_stages, trigger_timeout_sec, stall_timeout_sec, max_retries, "
            "max_concurrent, soak_time_minutes, status) VALUES "
            "('r-1', '2026-01-01', 'admin', :ids, '{}', '[100]', 0, 60, 60, 1, 1, 0, 'completed')"
        ),
        {"ids": ids},
    )
    conn.execute(
        text(
            "INSERT INTO firmware_update_batches (batch_id, processor, target_version, waypoint_ids, total_count, "
            "created_by, created_at, rollout_id, status) VALUES "
            "('b-1', 'app', '1.2.3', :ids, 3, 'admin', '2026-01-01', 'r-1', 'completed')"
        ),
        {"ids": ids},
    )
    conn.execute(
        text(
            "INSERT INTO mfota_sessions (campaign_id, created_at, created_by, processor, version, image_id, "
            "image_size, frag_size, frag_count, packets_per_pass, rate_pps, parity, waypoint_ids, status, "
            "pass_number, next_packet, packets_sent, pass_start_pct, last_pass_gainers, passes, curve, "
            "curve_interval_s) VALUES ('c-1', '2026-01-01', 'admin', 'app', '1.2.3', 1, 100, 10, 10, 10, 1.0, 0, "
            ":ids, 'done', 1, 0, 10, '{}', '[]', '[]', '[]', 1.0)"
        ),
        {"ids": ids},
    )
    conn.execute(
        text(
            "INSERT INTO mfota_updates (update_id, created_at, created_by, mesh_id, waypoint_ids, steps, status, "
            "step_index, results) VALUES ('u-1', '2026-01-01', 'admin', 'subghz', :ids, '[]', 'done', 0, '{}')"
        ),
        {"ids": ids},
    )
    conn.execute(
        text(
            'INSERT INTO audit_log (id, "user", action, target) VALUES '
            "(1, 'admin', 'rename_waypoint', :a), (2, 'system', 'auto_commission_waypoint', :b), "
            "(3, 'admin', 'login', 'admin')"
        ),
        {"a": LEGACY_ID, "b": "wp-1"},
    )


def _counts(conn: Connection) -> dict[str, int]:
    return {t: conn.execute(select(func.count()).select_from(table(t))).scalar_one() for t in COUNTED}


EXPECTED_COUNTS = {
    "nodes": 3,
    "device_notes": 2,
    "property_sync": 2,
    "mesh_rollups": 1,
    "audit_log": 3,
    **dict.fromkeys(JSON_TABLES, 1),
}


def _assert_renamed(conn: Connection) -> None:
    """The schema is the models' and every row is where the baseline put it, under the new names."""
    insp = inspect(conn)
    tables = set(insp.get_table_names())
    assert "nodes" in tables
    assert "waypoints" not in tables
    for name in COUNTED:
        cols = {c["name"] for c in insp.get_columns(name)}
        assert not {c for c in cols if "waypoint" in c}, (name, cols)

    assert _counts(conn) == EXPECTED_COUNTS

    rows = conn.execute(text("SELECT node_id, name FROM nodes ORDER BY device_id")).all()
    assert [r.node_id for r in rows] == NODE_IDS
    assert [r.name for r in rows] == NAMES_AFTER

    assert insp.get_pk_constraint("nodes")["name"] == "pk_nodes"
    assert [u["name"] for u in insp.get_unique_constraints("nodes")] == ["uq_nodes_device_id"]
    assert "ix_nodes_name" in {ix["name"] for ix in insp.get_indexes("nodes")}

    for name in ("device_notes", "property_sync"):
        (fk,) = insp.get_foreign_keys(name)
        assert fk["name"] == f"fk_{name}_node_id_nodes"
        assert (fk["constrained_columns"], fk["referred_table"], fk["referred_columns"]) == (
            ["node_id"],
            "nodes",
            ["node_id"],
        )
        assert fk["options"].get("ondelete") == "CASCADE"
    assert {ix["name"] for ix in insp.get_indexes("device_notes")} == {"ix_device_notes_node_created"}
    pk = insp.get_pk_constraint("property_sync")
    assert (pk["name"], pk["constrained_columns"]) == ("pk_property_sync", ["node_id", "feature_set", "prop"])
    assert [u["name"] for u in insp.get_unique_constraints("mesh_rollups")] == ["uq_mesh_rollups_node_bucket"]

    notes = conn.execute(text("SELECT id, node_id FROM device_notes ORDER BY id")).all()
    assert [tuple(r) for r in notes] == [(1, LEGACY_ID), (2, "wp-1")]
    synced = conn.execute(text("SELECT node_id, desired FROM property_sync ORDER BY node_id")).all()
    assert [tuple(r) for r in synced] == [(LEGACY_ID, '"on"'), ("wp-1", '"off"')]
    assert conn.execute(text("SELECT node_id FROM mesh_rollups")).scalar_one() == LEGACY_ID
    for name in JSON_TABLES:
        assert json.loads(conn.execute(select(column("node_ids")).select_from(table(name))).scalar_one()) == NODE_IDS

    actions = conn.execute(text("SELECT id, action, target FROM audit_log ORDER BY id")).all()
    assert [tuple(r) for r in actions] == [
        (1, "rename_node", LEGACY_ID),
        (2, "auto_commission_node", "wp-1"),
        (3, "login", "admin"),
    ]


@pytest.fixture
def engine() -> Any:
    engine = create_engine("sqlite:///:memory:")
    register_models(default_test_packs())
    _core_model_tables()
    return engine


@pytest.fixture
def baseline(engine: Any) -> Any:
    """A database at the baseline, holding a 0.7.0 gateway's rows."""
    with engine.connect() as conn:
        command.upgrade(_cfg(conn), BASELINE)
        _fill_baseline(conn)
        conn.commit()
    return engine


@pytest.mark.integration
class TestNodeRename:
    def test_the_rename_revisions_are_ten_and_follow_the_baseline(self) -> None:
        assert len(_rename_revisions()) == 10

    def test_a_populated_database_keeps_its_rows_ids_and_links(self, baseline: Any) -> None:
        with baseline.connect() as conn:
            command.upgrade(_cfg(conn), "head")
            conn.commit()
            assert _ledger(conn) == [_script().get_current_head()]
            _assert_renamed(conn)

    def test_deleting_a_node_cascades_to_its_notes_and_synced_properties(self, baseline: Any) -> None:
        with baseline.connect() as conn:
            command.upgrade(_cfg(conn), "head")
            conn.commit()
            # Outside a transaction, so the pragma takes effect.
            conn.exec_driver_sql("PRAGMA foreign_keys=ON")
            assert conn.exec_driver_sql("PRAGMA foreign_keys").scalar() == 1
            conn.execute(text("DELETE FROM nodes WHERE node_id = :id"), {"id": LEGACY_ID})
            conn.commit()

            assert [r[0] for r in conn.execute(text("SELECT node_id FROM device_notes"))] == ["wp-1"]
            assert [r[0] for r in conn.execute(text("SELECT node_id FROM property_sync"))] == ["wp-1"]
            conn.exec_driver_sql("PRAGMA foreign_keys=OFF")

    def test_upgrading_twice_changes_nothing(self, baseline: Any) -> None:
        with baseline.connect() as conn:
            cfg = _cfg(conn)
            command.upgrade(cfg, "head")
            command.upgrade(cfg, "head")
            conn.commit()
            assert _ledger(conn) == [_script().get_current_head()]
            _assert_renamed(conn)

    @pytest.mark.parametrize("revision", _rename_revisions())
    def test_each_revision_runs_again_on_a_renamed_database(self, baseline: Any, revision: str) -> None:
        """A retry after a crash between a revision's work and its ledger entry finds the work done."""
        with baseline.connect() as conn:
            cfg = _cfg(conn)
            command.upgrade(cfg, "head")
            parent = _script().get_revision(revision).down_revision
            assert isinstance(parent, str)
            command.stamp(cfg, parent)
            command.upgrade(cfg, "head")
            conn.commit()
            assert _ledger(conn) == [_script().get_current_head()]
            _assert_renamed(conn)

    def test_the_tables_and_columns_the_schema_repair_adds_converge(self, baseline: Any) -> None:
        """Startup's schema repair ran on the baseline: an empty ``nodes`` and empty ``node_id`` columns.

        The revisions drop the empty table, fill the new columns from the old
        ones, and drop the old columns.
        """
        changes = fixup_pre_alembic_schema(baseline)
        assert "Created table nodes" in changes
        assert "Added column device_notes.node_id" in changes
        with baseline.connect() as conn:
            assert conn.execute(text("SELECT count(*) FROM nodes")).scalar_one() == 0
            command.upgrade(_cfg(conn), "head")
            conn.commit()
            _assert_renamed(conn)

    def test_an_empty_waypoints_table_next_to_nodes_is_dropped(self, baseline: Any) -> None:
        """The node table is already renamed and an empty copy of the old one exists: the copy goes."""
        with baseline.connect() as conn:
            cfg = _cfg(conn)
            command.upgrade(cfg, _rename_revisions()[0])
            conn.execute(text("CREATE TABLE waypoints (waypoint_id VARCHAR PRIMARY KEY, device_id VARCHAR)"))
            command.stamp(cfg, BASELINE)
            command.upgrade(cfg, "head")
            conn.commit()
            _assert_renamed(conn)

    def test_two_populated_node_tables_stop_the_upgrade_and_keep_both(self, baseline: Any) -> None:
        with baseline.connect() as conn:
            conn.execute(text("CREATE TABLE nodes (node_id VARCHAR PRIMARY KEY, device_id VARCHAR, name VARCHAR)"))
            conn.execute(text("INSERT INTO nodes VALUES ('node-AA:BB:CC:DD:EE:09', 'AA:BB:CC:DD:EE:09', 'N-9')"))
            conn.commit()
            with pytest.raises(RuntimeError, match="hold rows"):
                command.upgrade(_cfg(conn), "head")
            conn.rollback()

            assert _ledger(conn) == [BASELINE]
            assert conn.execute(text("SELECT count(*) FROM waypoints")).scalar_one() == 3
            assert conn.execute(text("SELECT count(*) FROM nodes")).scalar_one() == 1

    def test_the_upgraded_schema_equals_the_core_models(self, engine: Any) -> None:
        """Autogenerate finds nothing to add, drop or alter in the core's tables but the known drift."""
        core = _core_model_tables()
        with engine.connect() as conn:
            command.upgrade(_cfg(conn), "head")
            diffs = [_diff_key(d) for d in compare_metadata(MigrationContext.configure(conn), Base.metadata)]

        assert sorted(d for d in diffs if d[1] in core and d not in KNOWN_DRIFT) == []


# Differences between the baseline and the models that the node rename does not
# touch: indexes and NOT NULL flags the models declare and the baseline does not.
KNOWN_DRIFT = {
    ("add_index", "audit_log", "ix_audit_log_action"),
    ("add_index", "audit_log", "ix_audit_log_target"),
    ("add_index", "audit_log", "ix_audit_log_timestamp"),
    ("modify_nullable", "gateway_settings", "temperature_unit"),
    ("modify_nullable", "overlays", "opacity"),
    ("modify_nullable", "overlays", "rotation"),
}


def _diff_key(diff: Any) -> tuple[str, str, str]:
    """One autogenerate difference as (kind, table, name)."""
    if isinstance(diff, list):  # column modifications: [(kind, schema, table, column, ...)]
        kind, _schema, table, column = diff[0][:4]
        return (kind, table, column)
    kind, obj = diff[0], diff[1]
    if kind in ("add_table", "remove_table"):
        return (kind, obj.name, obj.name)
    if kind in ("add_column", "remove_column"):
        return (kind, diff[2], diff[3].name)
    return (kind, obj.table.name, str(obj.name))


def _startup(engine: Any, fail: Any) -> list[Any]:
    """Run startup's migrations on ``engine``; ``fail(target, call)`` says which upgrades fail.

    A failing upgrade raises "already exists" before it runs. Returns the typed
    records of revisions the recovery stamped.
    """
    from unittest.mock import patch

    from sqlalchemy.exc import OperationalError

    from src.app import _run_migrations
    from src.infrastructure.database import revision_guard

    real_upgrade = command.upgrade
    calls: dict[str, int] = {}
    stamped: list[Any] = []

    def upgrade(cfg: Config, target: str, *args: Any, **kwargs: Any) -> None:
        calls[target] = calls.get(target, 0) + 1
        if fail(target, calls[target]):
            raise OperationalError("CREATE TABLE x", {}, Exception("table x already exists"))
        real_upgrade(cfg, target, *args, **kwargs)

    def record(from_revisions: Any, head: Any, error: str) -> None:
        stamped.append(head)

    with (
        patch("src.app.get_engine", return_value=engine),
        patch("alembic.command.upgrade", side_effect=upgrade),
        patch.object(revision_guard, "report_partial_migration_stamped", side_effect=record),
    ):
        _run_migrations()
    return stamped


@pytest.mark.integration
class TestStartupRecovery:
    """Startup's recovery from an upgrade that failed with "already exists" still runs the rename."""

    def test_a_failed_upgrade_from_the_baseline_still_renames(self, baseline: Any) -> None:
        stamped = _startup(baseline, lambda target, call: target == "heads" and call == 1)
        assert stamped == []
        with baseline.connect() as conn:
            assert _ledger(conn) == [_script().get_current_head()]
            _assert_renamed(conn)

    def test_the_schema_repair_before_the_rename_converges(self, baseline: Any) -> None:
        """The first rename revision fails once: the repair adds ``nodes`` and the ``node_id``
        columns from the models over the populated baseline, and the revisions still move
        every row."""
        first = _rename_revisions()[0]
        stamped = _startup(baseline, lambda target, call: call == 1 and target in ("heads", first))
        assert stamped == []
        with baseline.connect() as conn:
            assert _ledger(conn) == [_script().get_current_head()]
            _assert_renamed(conn)

    def test_a_revision_that_keeps_failing_is_stamped_alone(self, baseline: Any) -> None:
        """Only the revision that fails after the repair is stamped; the ones after it run."""
        revisions = _rename_revisions()
        stuck = revisions[3]
        stamped = _startup(baseline, lambda target, call: (target == "heads" and call == 1) or target == stuck)
        assert stamped == [stuck]
        with baseline.connect() as conn:
            assert _ledger(conn) == [_script().get_current_head()]
            names = [r[0] for r in conn.execute(text("SELECT name FROM nodes ORDER BY device_id"))]
            assert names == NAMES_AFTER
            actions = [r[0] for r in conn.execute(text("SELECT action FROM audit_log ORDER BY id"))]
            assert actions == ["rename_node", "auto_commission_node", "login"]

    def test_another_error_in_recovery_stops_startup(self, baseline: Any) -> None:
        from unittest.mock import patch

        from sqlalchemy.exc import OperationalError

        from src.app import _run_migrations

        first = _rename_revisions()[0]
        real_upgrade = command.upgrade

        def upgrade(cfg: Config, target: str, *args: Any, **kwargs: Any) -> None:
            if target == "heads":
                raise OperationalError("CREATE TABLE x", {}, Exception("table x already exists"))
            if target == first:
                raise OperationalError("ALTER TABLE x", {}, Exception("database is locked"))
            real_upgrade(cfg, target, *args, **kwargs)

        with (
            patch("src.app.get_engine", return_value=baseline),
            patch("alembic.command.upgrade", side_effect=upgrade),
            pytest.raises(OperationalError, match="database is locked"),
        ):
            _run_migrations()
