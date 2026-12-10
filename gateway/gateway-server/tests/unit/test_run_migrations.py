# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Startup migrations against a database the image may not understand.

``_run_migrations`` runs Alembic's ``upgrade head`` on every start. These
tests stand in for the slow part (the 80-odd migrations) with a mock, so
they check what happens around it: an older image on a database a newer
image migrated must stop with a typed error and a plain message, without
asking Alembic to move the database at all.
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any
from unittest.mock import MagicMock, patch

import pytest
from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy import create_engine, text

from src.app import _run_migrations
from src.infrastructure.database import revision_guard
from src.infrastructure.database.revision_guard import DatabaseRevisionUnknownError
from src.infrastructure.errors.error_store import ErrorStore

pytestmark = pytest.mark.unit

ALEMBIC_INI = Path(__file__).resolve().parents[2] / "alembic.ini"


def _head() -> str:
    head = ScriptDirectory.from_config(Config(str(ALEMBIC_INI))).get_current_head()
    assert head is not None
    return head


def _engine_at(revision: str | None) -> Any:
    """An in-memory database with one app table, at ``revision`` (None: no version table)."""
    engine = create_engine("sqlite://")
    with engine.begin() as conn:
        conn.execute(text("CREATE TABLE nodes (id INTEGER PRIMARY KEY)"))
        if revision is not None:
            conn.execute(text("CREATE TABLE alembic_version (version_num VARCHAR(32) NOT NULL)"))
            conn.execute(text("INSERT INTO alembic_version VALUES (:r)"), {"r": revision})
    return engine


def _run(engine: Any, *, store: Any = None) -> MagicMock:
    """Run _run_migrations on ``engine`` with upgrade mocked; return the mock."""
    with (
        patch("src.app.get_engine", return_value=engine),
        patch("alembic.command.upgrade") as upgrade,
        patch.object(revision_guard, "get_error_store", return_value=store),
    ):
        _run_migrations()
    return upgrade


def test_a_database_past_this_image_stops_startup_without_an_upgrade(caplog: pytest.LogCaptureFixture) -> None:
    engine = _engine_at("ffffdeadbeef")
    upgrade = MagicMock()
    caplog.set_level(logging.WARNING)

    with (
        patch("src.app.get_engine", return_value=engine),
        patch("alembic.command.upgrade", upgrade),
        patch.object(revision_guard, "get_error_store", return_value=None),
        pytest.raises(DatabaseRevisionUnknownError) as raised,
    ):
        _run_migrations()

    upgrade.assert_not_called()
    message = str(raised.value)
    assert "ffffdeadbeef" in message
    assert _head() in message
    assert "backup" in message

    records = [r for r in caplog.records if r.name == "error.database_revision_unknown"]
    assert len(records) == 1, [r.name for r in caplog.records]
    assert records[0].levelno == logging.ERROR
    payload = records[0].msg
    assert isinstance(payload, dict)
    assert payload["component"] == "database"
    assert payload["severity"] == "CRITICAL"
    assert payload["context"]["unknown"] == ["ffffdeadbeef"]
    assert payload["context"]["image_heads"] == [_head()]

    with engine.connect() as conn:
        assert conn.execute(text("SELECT version_num FROM alembic_version")).scalar() == "ffffdeadbeef"


def test_the_error_goes_to_the_store_when_there_is_one() -> None:
    store = ErrorStore(capacity=10)
    with (
        patch("src.app.get_engine", return_value=_engine_at("ffffdeadbeef")),
        patch("alembic.command.upgrade"),
        patch.object(revision_guard, "get_error_store", return_value=store),
        pytest.raises(DatabaseRevisionUnknownError),
    ):
        _run_migrations()

    assert [r["error_code"] for r in store.get_recent()] == ["database.revision_unknown"]


def test_a_truncated_revision_id_is_not_taken_for_a_known_one() -> None:
    # Alembic's get_revision accepts a unique prefix of an id; the check must not.
    with pytest.raises(DatabaseRevisionUnknownError):
        _run(_engine_at(_head()[:6]))


def test_a_database_this_image_knows_is_upgraded() -> None:
    upgrade = _run(_engine_at(_head()))
    upgrade.assert_called_once()
    # Every head: a pack's own branch is a second one. The core chain has one.
    assert upgrade.call_args.args[1] == "heads"


def test_a_new_database_is_upgraded() -> None:
    upgrade = _run(create_engine("sqlite://"))
    upgrade.assert_called_once()


def test_a_partial_migration_stamps_only_the_revisions_that_fail_after_the_repair(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """The recovery runs the pending revisions one at a time; one that still fails
    after the schema repair is stamped alone, with a typed record, and the ones
    after it still run. It stays (a gateway must start), but it may not be silent."""
    from sqlalchemy.exc import OperationalError

    script = ScriptDirectory.from_config(Config(str(ALEMBIC_INI)))
    chain = [rev.revision for rev in script.walk_revisions(base="base", head="heads")]
    chain.reverse()
    start, stuck = chain[-3], chain[-2]
    failure = OperationalError("CREATE TABLE x", {}, Exception("table x already exists"))

    def upgrade(cfg: Any, target: str) -> None:
        if target in ("heads", stuck):
            raise failure

    caplog.set_level(logging.WARNING)
    with (
        patch("src.app.get_engine", return_value=_engine_at(start)),
        patch("alembic.command.upgrade", side_effect=upgrade) as upgrades,
        patch("alembic.command.stamp") as stamp,
        patch("src.app.fixup_pre_alembic_schema", return_value=[]) as fixup,
        patch.object(revision_guard, "get_error_store", return_value=None),
    ):
        _run_migrations()

    assert [c.args[1] for c in upgrades.call_args_list] == ["heads", stuck, stuck, chain[-1]]
    fixup.assert_called_once()
    assert [c.args[1] for c in stamp.call_args_list] == [stuck]
    records = [r for r in caplog.records if r.name == "error.database_partial_migration_stamped"]
    assert len(records) == 1, [r.name for r in caplog.records]
    payload = records[0].msg
    assert isinstance(payload, dict)
    assert payload["severity"] == "HIGH"
    assert payload["context"] == {"from_revisions": [start], "stamped_at": stuck}
    assert "already exists" in payload["message"]
