# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Notes storage, asserted against the migrations rather than the models.

Production never calls ``Base.metadata.create_all`` — ``_init_database`` runs
``alembic upgrade head``. So a model and a migration that disagree produce a
gateway that works in every test and fails on a real box, and the failure lands
at startup on a device in a field. These tests therefore migrate a real (temp
file) SQLite database and inspect *that*, which is the only version of the schema
a gateway ever has.

Scope is the notes storage this phase adds. A whole-schema parity check between
the ORM metadata and the migration chain would be worth having and is logged as a
follow-up; it is a different test with a different blast radius.
"""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING, Any

import pytest
from sqlalchemy import create_engine, inspect, text

from tests._products import default_test_packs

if TYPE_CHECKING:
    from collections.abc import Iterator

pytestmark = pytest.mark.unit


@pytest.fixture
def migrated_db(tmp_path: Path) -> Iterator[Any]:
    """A SQLite file migrated to head by Alembic, exactly as startup does it."""
    from alembic import command
    from alembic.config import Config

    db_path = tmp_path / "gateway.db"
    engine = create_engine(f"sqlite:///{db_path}")

    alembic_ini = Path(__file__).resolve().parents[4] / "alembic.ini"
    cfg = Config(str(alembic_ini))
    cfg.set_main_option("sqlalchemy.url", f"sqlite:///{db_path}")
    with engine.connect() as conn:
        cfg.attributes["connection"] = conn
        command.upgrade(cfg, "head")
        conn.commit()

    yield engine
    engine.dispose()


class TestDeviceNotesTable:
    def test_the_table_exists_after_migrating(self, migrated_db: Any) -> None:
        assert "device_notes" in inspect(migrated_db).get_table_names()

    def test_it_carries_the_columns_a_note_needs(self, migrated_db: Any) -> None:
        columns = {c["name"]: c for c in inspect(migrated_db).get_columns("device_notes")}
        assert set(columns) == {"id", "node_id", "body", "author", "created_at"}
        # Body and owner are the two things a note is useless without.
        assert columns["body"]["nullable"] is False
        assert columns["node_id"]["nullable"] is False
        assert columns["created_at"]["nullable"] is False
        # Author is nullable on purpose: a note from an unauthenticated local
        # session is still worth keeping.
        assert columns["author"]["nullable"] is True

    def test_reads_are_indexed_the_way_the_card_reads_them(self, migrated_db: Any) -> None:
        """Newest-first per device. Without the index that is a full scan per card."""
        indexes = {ix["name"]: ix["column_names"] for ix in inspect(migrated_db).get_indexes("device_notes")}
        assert indexes.get("ix_device_notes_node_created") == ["node_id", "created_at"]

    def test_a_note_round_trips(self, migrated_db: Any) -> None:
        with migrated_db.begin() as conn:
            conn.execute(
                text(
                    "INSERT INTO nodes (node_id, device_id, name, is_detached) "
                    "VALUES ('N-1', 'dev-1', 'Row 1', 0)"
                )
            )
            conn.execute(
                text(
                    "INSERT INTO device_notes (node_id, body, author, created_at) "
                    "VALUES ('N-1', 'Encoder coupling loose, retorqued', 'field-tech', '2026-08-14 12:00:00')"
                )
            )

        with migrated_db.connect() as conn:
            row = conn.execute(text("SELECT node_id, body, author FROM device_notes")).one()
        assert row == ("N-1", "Encoder coupling loose, retorqued", "field-tech")

    def test_notes_go_with_the_device_they_describe(self, migrated_db: Any) -> None:
        """A note about a deleted device has nothing to say and no way to be read.

        SQLite enforces foreign keys only when asked, so the pragma is set here
        the way the app's session does — the cascade is a property of the schema
        and worth proving rather than assuming.
        """
        with migrated_db.begin() as conn:
            conn.execute(text("PRAGMA foreign_keys = ON"))
            conn.execute(
                text(
                    "INSERT INTO nodes (node_id, device_id, name, is_detached) "
                    "VALUES ('N-2', 'dev-2', 'Row 2', 0)"
                )
            )
            conn.execute(
                text(
                    "INSERT INTO device_notes (node_id, body, created_at) "
                    "VALUES ('N-2', 'gone with the row', '2026-08-14 12:00:00')"
                )
            )
            conn.execute(text("DELETE FROM nodes WHERE node_id = 'N-2'"))
            remaining = conn.execute(text("SELECT COUNT(*) FROM device_notes")).scalar()

        assert remaining == 0


class TestSiteNoteColumn:
    def test_the_settings_row_can_hold_a_site_note(self, migrated_db: Any) -> None:
        columns = {c["name"]: c for c in inspect(migrated_db).get_columns("gateway_settings")}
        assert "site_notes" in columns, "gateway_settings has no site_notes column"
        # Nullable and no default: "nobody has written one" and "it is empty"
        # are the same fact, and an empty string would render as edited-then-cleared.
        assert columns["site_notes"]["nullable"] is True
        assert columns["site_notes"]["default"] is None

    def test_it_round_trips_on_the_singleton_row(self, migrated_db: Any) -> None:
        note = "Gate code 4417. North access road floods after rain — use the south gate."
        with migrated_db.begin() as conn:
            conn.execute(text("INSERT INTO gateway_settings (id, site_notes) VALUES (1, :note)"), {"note": note})

        with migrated_db.connect() as conn:
            stored = conn.execute(text("SELECT site_notes FROM gateway_settings WHERE id = 1")).scalar()
        assert stored == note


class TestTheModelMatchesTheMigration:
    """The ORM's view of these two things agrees with the migrated database.

    This is the drift that would otherwise be invisible: every test in the suite
    builds its schema from the models, so a column that exists only in the model
    passes everywhere and is missing on the gateway.
    """

    def test_device_note_model_columns_exist_in_the_migrated_schema(self, migrated_db: Any) -> None:
        from src.infrastructure.persistence.models.device_note_model import DeviceNoteModel

        migrated = {c["name"] for c in inspect(migrated_db).get_columns("device_notes")}
        declared = {c.name for c in DeviceNoteModel.__table__.columns}
        assert declared == migrated

    def test_the_model_is_registered_so_the_table_is_known_at_startup(self) -> None:
        from src.infrastructure.database import Base, register_models

        register_models(default_test_packs())
        assert "device_notes" in Base.metadata.tables

    def test_settings_model_declares_the_site_note(self, migrated_db: Any) -> None:
        from src.infrastructure.persistence.models.gateway_models import GatewaySettingsModel

        assert "site_notes" in {c.name for c in GatewaySettingsModel.__table__.columns}
        assert "site_notes" in {c["name"] for c in inspect(migrated_db).get_columns("gateway_settings")}
