# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""A failed startup upgrade leaves the database exactly as it found it.

SQLite can roll back DDL, but only DDL run inside a transaction, and Python's
sqlite3 driver opens one only before INSERT, UPDATE and DELETE. Without an
explicit BEGIN, each CREATE or ALTER a revision runs commits on its own: a
revision that fails halfway leaves its earlier tables behind while the ledger
still names the revision before it, and the next start trips over them.

These tests run the gateway's own startup runner on a WAL database file, as a
gateway does, with a synthetic pack branch whose second revision fails.
"""

from __future__ import annotations

import sqlite3
from types import SimpleNamespace
from typing import TYPE_CHECKING, Any
from unittest.mock import patch

import pytest
from sqlalchemy import create_engine, event
from sqlalchemy.exc import OperationalError

from src.app import _run_migrations
from src.infrastructure.database import register_models, revision_guard
from src.infrastructure.database.session import _set_sqlite_pragmas
from tests._products import default_test_packs

if TYPE_CHECKING:
    from pathlib import Path

_REVISION = '''"""Synthetic revision {revision}."""

import sqlalchemy as sa
from alembic import op

revision = "{revision}"
down_revision = {down_revision!r}
branch_labels = {branch_labels!r}
depends_on = None


def upgrade() -> None:
{body}


def downgrade() -> None:
    raise NotImplementedError
'''

_CREATE = '    op.create_table("txn_probe", sa.Column("id", sa.Integer, primary_key=True))'
_ADD = '    op.add_column("txn_probe", sa.Column("note", sa.String))'
_FAIL = '    op.execute("INSERT INTO no_such_table VALUES (1)")'


def _write(folder: Path, revision: str, down_revision: str | None, body: str, *, first: bool) -> None:
    (folder / f"{revision}_synthetic.py").write_text(
        _REVISION.format(
            revision=revision,
            down_revision=down_revision,
            branch_labels=("synthetic",) if first else None,
            body=body,
        )
    )


def _engine(path: Path) -> Any:
    engine = create_engine(f"sqlite:///{path}", connect_args={"check_same_thread": False})
    event.listen(engine, "connect", _set_sqlite_pragmas)
    return engine


def _migrate(engine: Any, packs: Any = ()) -> None:
    with (
        patch("src.app.get_engine", return_value=engine),
        patch.object(revision_guard, "get_error_store", return_value=None),
    ):
        _run_migrations(packs)


def _state(path: Path) -> tuple[set[str], set[str], list[str]]:
    """Tables, ledger rows and txn_probe's columns, read on a connection of its own."""
    db = sqlite3.connect(path)
    try:
        tables = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
        rows = {r[0] for r in db.execute("SELECT version_num FROM alembic_version")}
        columns = [r[1] for r in db.execute("PRAGMA table_info(txn_probe)")]
    finally:
        db.close()
    return tables, rows, columns


@pytest.fixture
def at_core_head(tmp_path: Path) -> tuple[Path, Any]:
    register_models(default_test_packs())
    path = tmp_path / "gateway.db"
    engine = _engine(path)
    _migrate(engine)
    return path, engine


@pytest.mark.integration
class TestMigrationTransactions:
    def test_a_failed_revision_rolls_back_the_tables_before_it(
        self, tmp_path: Path, at_core_head: tuple[Path, Any]
    ) -> None:
        path, engine = at_core_head
        tables_before, rows_before, _ = _state(path)
        branch = tmp_path / "branch"
        branch.mkdir()
        _write(branch, "5ynth0000001", None, _CREATE, first=True)
        _write(branch, "5ynth0000002", "5ynth0000001", _FAIL, first=False)

        with pytest.raises(OperationalError, match="no such table"):
            _migrate(engine, [SimpleNamespace(id="synthetic", migrations=branch)])

        tables, rows, _ = _state(path)
        assert "txn_probe" not in tables
        assert tables == tables_before
        assert rows == rows_before

    def test_a_failed_alter_rolls_back_with_its_revision(self, tmp_path: Path, at_core_head: tuple[Path, Any]) -> None:
        path, engine = at_core_head
        branch = tmp_path / "branch"
        branch.mkdir()
        _write(branch, "5ynth0000001", None, _CREATE, first=True)
        pack = SimpleNamespace(id="synthetic", migrations=branch)
        _migrate(engine, [pack])
        _, rows_before, columns_before = _state(path)
        _write(branch, "5ynth0000002", "5ynth0000001", f"{_ADD}\n{_FAIL}", first=False)

        with pytest.raises(OperationalError, match="no such table"):
            _migrate(engine, [pack])

        _, rows, columns = _state(path)
        assert columns == columns_before == ["id"]
        assert rows == rows_before
        assert "5ynth0000001" in rows

    def test_a_successful_upgrade_is_committed(self, tmp_path: Path, at_core_head: tuple[Path, Any]) -> None:
        path, engine = at_core_head
        branch = tmp_path / "branch"
        branch.mkdir()
        _write(branch, "5ynth0000001", None, _CREATE, first=True)
        _write(branch, "5ynth0000002", "5ynth0000001", _ADD, first=False)

        _migrate(engine, [SimpleNamespace(id="synthetic", migrations=branch)])

        tables, rows, columns = _state(path)
        assert "txn_probe" in tables
        assert "5ynth0000002" in rows
        assert columns == ["id", "note"]
