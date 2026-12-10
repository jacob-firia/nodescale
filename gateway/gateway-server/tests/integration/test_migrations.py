# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Integration tests for the core's Alembic migrations."""

import importlib
import pkgutil
from pathlib import Path
from typing import Any
from unittest.mock import patch

import pytest
from alembic import command
from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy import create_engine, inspect, text

from src.infrastructure.database import Base, fixup_pre_alembic_schema, register_models
from src.infrastructure.persistence import models as models_package
from tests._products import default_test_packs

ALEMBIC_INI = Path(__file__).resolve().parents[2] / "alembic.ini"


def _get_alembic_cfg(connection: Any) -> Any:
    """Create Alembic config that uses the given connection."""
    cfg = Config(str(ALEMBIC_INI))
    cfg.attributes["connection"] = connection
    return cfg


def _script() -> ScriptDirectory:
    return ScriptDirectory.from_config(Config(str(ALEMBIC_INI)))


def _core_model_tables() -> set[str]:
    """The tables the core's own models map: every model under ``src``, none of a pack's.

    Every module of the core's models package is imported first: ``register_models``
    binds only the ones startup needs, and the others are bound when some code
    path first imports them, so which are mapped otherwise depends on the tests
    that ran before.
    """
    register_models([])
    for module in pkgutil.iter_modules(models_package.__path__):
        importlib.import_module(f"{models_package.__name__}.{module.name}")
    return {
        mapper.local_table.name
        for mapper in Base.registry.mappers
        if mapper.class_.__module__.startswith("src.") and mapper.local_table is not None
    }


def _ledger(conn: Any) -> list[str]:
    return sorted(row[0] for row in conn.execute(text("SELECT version_num FROM alembic_version")))


@pytest.fixture
def empty_engine() -> Any:
    """Create a fresh in-memory SQLite engine."""
    engine = create_engine("sqlite:///:memory:")
    register_models(default_test_packs())
    # Every core model, as startup's schema repair needs them: otherwise which
    # tables the repair knows depends on the tests this worker ran before.
    _core_model_tables()
    return engine


@pytest.mark.integration
class TestMigrations:
    """The core's revisions: one line, from one baseline."""

    def test_migrations_have_a_single_head(self) -> None:
        """Two migrations with the same parent leave two heads. Startup's
        ``upgrade head`` then fails on every gateway, and a deploy cannot
        compare the image's head with the database's. Merge or re-parent
        the newer migration before it ships."""
        heads = _script().get_heads()
        assert len(heads) == 1, f"alembic/versions has {len(heads)} heads: {sorted(heads)}"

    def test_the_line_starts_from_one_baseline(self) -> None:
        bases = _script().get_bases()
        assert len(bases) == 1, f"alembic/versions has {len(bases)} first revisions: {sorted(bases)}"

    def test_upgrade_from_empty_builds_exactly_the_core_models_tables(self, empty_engine: Any) -> None:
        """A pack's tables come from the pack's own revisions, never the core's."""
        with empty_engine.connect() as conn:
            command.upgrade(_get_alembic_cfg(conn), "head")
            tables = set(inspect(conn).get_table_names())

        assert tables - {"alembic_version"} == _core_model_tables()

    def test_upgrade_is_idempotent(self, empty_engine: Any) -> None:
        """Running upgrade twice is a no-op the second time."""
        with empty_engine.connect() as conn:
            cfg = _get_alembic_cfg(conn)
            command.upgrade(cfg, "head")
            command.upgrade(cfg, "head")

            assert _ledger(conn) == [_script().get_current_head()]

    def test_pre_alembic_database_gets_missing_columns_and_the_head(self, empty_engine: Any) -> None:
        """A database whose tables an older model built, with no ledger, is fixed up and stamped.

        Simulates a gateway whose tables were created before it ran Alembic:
        ``device_links`` lacks a column the models have since gained. The
        baseline stops on the table that already exists; startup adds the
        column, creates the tables that are missing, and stamps the head.
        """
        with empty_engine.connect() as conn:
            conn.execute(
                text("""
                CREATE TABLE device_links (
                    mesh_id VARCHAR NOT NULL,
                    link_mac VARCHAR NOT NULL,
                    device_id VARCHAR NOT NULL,
                    address VARCHAR NOT NULL,
                    last_heard FLOAT,
                    PRIMARY KEY (mesh_id, link_mac)
                )
            """)
            )
            conn.execute(
                text(
                    "INSERT INTO device_links (mesh_id, link_mac, device_id, address) "
                    "VALUES ('subghz', 'link-1', 'dev-1', 'fd00::1')"
                )
            )
            conn.commit()

        with patch("src.app.get_engine", return_value=empty_engine):
            from src.app import _run_migrations

            _run_migrations()

        with empty_engine.connect() as conn:
            assert "active" in {c["name"] for c in inspect(conn).get_columns("device_links")}
            assert conn.execute(text("SELECT active FROM device_links WHERE link_mac = 'link-1'")).scalar() == 0
            assert _core_model_tables() <= set(inspect(conn).get_table_names())
            assert _ledger(conn) == [_script().get_current_head()]

    def test_recovery_from_partial_migration(self, empty_engine: Any) -> None:
        """A schema ahead of its ledger recovers: the tables are completed and the head stamped.

        A table the baseline creates is already there while the ledger is
        empty, as when a schema was changed outside a migration. The baseline
        then fails with "already exists"; startup repairs the schema from the
        models and stamps the head.
        """
        with empty_engine.connect() as conn:
            conn.execute(text("CREATE TABLE alembic_version (version_num VARCHAR(32) NOT NULL PRIMARY KEY)"))
            conn.execute(
                text("""
                CREATE TABLE audit_log (
                    id INTEGER PRIMARY KEY,
                    timestamp DATETIME,
                    "user" VARCHAR,
                    action VARCHAR,
                    target VARCHAR,
                    details JSON
                )
            """)
            )
            conn.commit()

        with patch("src.app.get_engine", return_value=empty_engine):
            from src.app import _run_migrations

            _run_migrations()

        with empty_engine.connect() as conn:
            assert _core_model_tables() <= set(inspect(conn).get_table_names())
            assert _ledger(conn) == [_script().get_current_head()]


@pytest.mark.integration
class TestSchemaFixup:
    """Test fixup_pre_alembic_schema utility."""

    def test_fixup_adds_missing_not_null_column(self, empty_engine: Any) -> None:
        """Fixup adds is_detached with default 0 to existing rows."""
        with empty_engine.connect() as conn:
            conn.execute(
                text("""
                CREATE TABLE nodes (
                    node_id VARCHAR PRIMARY KEY,
                    device_id VARCHAR NOT NULL UNIQUE,
                    name VARCHAR,
                    commissioned_at DATETIME,
                    commissioned_by VARCHAR
                )
            """)
            )
            conn.execute(text("INSERT INTO nodes (node_id, device_id) VALUES ('node-1', 'dev-1')"))
            conn.commit()

        changes = fixup_pre_alembic_schema(empty_engine)
        assert any("is_detached" in c for c in changes)

        with empty_engine.connect() as conn:
            columns = {c["name"] for c in inspect(conn).get_columns("nodes")}
            assert "is_detached" in columns

            row = conn.execute(text("SELECT is_detached FROM nodes WHERE node_id = 'node-1'")).fetchone()
            assert row[0] == 0

    def test_fixup_creates_missing_tables(self, empty_engine: Any) -> None:
        """Fixup creates tables that are entirely missing from the DB."""
        # Create only gateway_settings — all other ORM tables are missing
        with empty_engine.connect() as conn:
            conn.execute(text("CREATE TABLE gateway_settings (id INTEGER PRIMARY KEY)"))
            conn.commit()

        changes = fixup_pre_alembic_schema(empty_engine)
        assert any("Created table" in c for c in changes)

        with empty_engine.connect() as conn:
            tables = set(inspect(conn).get_table_names())
            assert "nodes" in tables
            assert "audit_log" in tables

    def test_fixup_is_idempotent(self, empty_engine: Any) -> None:
        """Running fixup twice returns empty change list the second time."""
        # Create a partial schema
        with empty_engine.connect() as conn:
            conn.execute(text("CREATE TABLE gateway_settings (id INTEGER PRIMARY KEY)"))
            conn.commit()

        changes_1 = fixup_pre_alembic_schema(empty_engine)
        assert len(changes_1) > 0

        changes_2 = fixup_pre_alembic_schema(empty_engine)
        assert changes_2 == []


@pytest.mark.integration
class TestNewerDatabase:
    """An image never starts on a database a newer image has migrated.

    On a database stamped with a revision this image's migrations do not have
    (a newer release ran on it, then the image was rolled back without
    restoring the database), startup stops before ``alembic upgrade head``
    with a typed error naming the way back, rather than running old code over
    a schema it does not know. The way back is the backup a deploy takes,
    which a rollback restores.
    ``tests/unit/test_run_migrations.py`` pins the message and the error
    record; this test pins, on a real database, that nothing is changed.
    """

    _NEWER_HEAD = "0123456789ab"

    def test_startup_migration_refuses_a_head_it_does_not_know(self, empty_engine: Any) -> None:
        from src.app import _run_migrations
        from src.infrastructure.database.revision_guard import DatabaseRevisionUnknownError

        with empty_engine.connect() as conn:
            command.upgrade(_get_alembic_cfg(conn), "head")
            conn.execute(text("UPDATE alembic_version SET version_num = :v"), {"v": self._NEWER_HEAD})
            conn.commit()
            tables = set(inspect(conn).get_table_names())

        with (
            patch("src.app.get_engine", return_value=empty_engine),
            pytest.raises(DatabaseRevisionUnknownError, match=self._NEWER_HEAD),
        ):
            _run_migrations()

        with empty_engine.connect() as conn:
            assert conn.execute(text("SELECT version_num FROM alembic_version")).scalar() == self._NEWER_HEAD
            assert set(inspect(conn).get_table_names()) == tables
