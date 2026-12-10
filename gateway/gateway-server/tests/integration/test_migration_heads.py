# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""The migration runner over more than one head: a pack's own branch, and a retired one.

Each test writes a synthetic pack branch into a temporary folder and runs the core's real
revisions beside it. The core's line is one baseline so far, so each test also adds a
synthetic core revision after it, as the core's next revision will be, and roots the
branch on the revision before the core's head: a branch does that once the core has
moved on past where it began, so the script has two heads.
"""

from __future__ import annotations

import shutil
from types import SimpleNamespace
from typing import TYPE_CHECKING, Any
from unittest.mock import patch

import pytest
from alembic import command
from alembic.config import Config
from alembic.runtime.migration import MigrationContext
from alembic.script import ScriptDirectory
from sqlalchemy import create_engine, inspect, text

from src.infrastructure.database import migrations, register_models
from src.infrastructure.database.migrations import ALEMBIC_INI, migration_config, target_heads, upgrade_targets
from src.infrastructure.database.revision_guard import DatabaseRevisionUnknownError, check_database_revision
from tests._products import default_test_packs

if TYPE_CHECKING:
    from pathlib import Path

BRANCH_REVISION = "5ynth0000001"
CORE_NEXT = "c0re5ynth001"

_CORE_REVISION = '''"""A synthetic core revision after the core's real head."""

import sqlalchemy as sa
from alembic import op

revision = "{revision}"
down_revision = "{down_revision}"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table("synthetic_core_widget", sa.Column("id", sa.Integer, primary_key=True))


def downgrade() -> None:
    raise NotImplementedError
'''

_REVISION = '''"""A synthetic pack's first revision."""

import sqlalchemy as sa
from alembic import op

revision = "{revision}"
down_revision = "{branch_point}"
branch_labels = ("synthetic",)
depends_on = None


def upgrade() -> None:
    op.create_table("synthetic_widget", sa.Column("id", sa.Integer, primary_key=True))


def downgrade() -> None:
    op.drop_table("synthetic_widget")
'''


@pytest.fixture(autouse=True)
def core_moved_on(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """The core's real revisions in a folder of their own, and one synthetic revision after them."""
    folder = tmp_path / "core_versions"
    shutil.copytree(migrations.CORE_VERSIONS, folder, ignore=shutil.ignore_patterns("__pycache__"))
    head = ScriptDirectory.from_config(Config(str(ALEMBIC_INI))).get_current_head()
    (folder / f"{CORE_NEXT}_synthetic_core.py").write_text(
        _CORE_REVISION.format(revision=CORE_NEXT, down_revision=head)
    )
    monkeypatch.setattr(migrations, "CORE_VERSIONS", folder)
    return folder


def _core_head() -> str:
    head = ScriptDirectory.from_config(migration_config()).get_current_head()
    assert head is not None
    return head


def _branch_point() -> str:
    script = ScriptDirectory.from_config(migration_config())
    parent = script.get_revision(_core_head()).down_revision
    assert isinstance(parent, str)
    return parent


@pytest.fixture
def branch(tmp_path: Path) -> Path:
    folder = tmp_path / "synthetic_migrations"
    folder.mkdir()
    (folder / f"{BRANCH_REVISION}_synthetic.py").write_text(
        _REVISION.format(revision=BRANCH_REVISION, branch_point=_branch_point())
    )
    return folder


@pytest.fixture
def engine() -> Any:
    register_models(default_test_packs())
    return create_engine("sqlite:///:memory:")


def _pack(folder: Path) -> Any:
    return SimpleNamespace(id="synthetic", migrations=folder)


def _cfg(conn: Any, packs: Any = (), retired: Any = ()) -> Config:
    cfg = migration_config(packs, retired)
    cfg.attributes["connection"] = conn
    return cfg


def _rows(conn: Any) -> set[str]:
    return set(MigrationContext.configure(conn).get_current_heads())


def _upgrade(cfg: Config, packs: Any = ()) -> None:
    targets = upgrade_targets(ScriptDirectory.from_config(cfg), packs)
    for target in [targets] if isinstance(targets, str) else targets:
        command.upgrade(cfg, target)


@pytest.mark.integration
class TestMigrationHeads:
    def test_without_pack_branches_the_target_is_the_plain_heads(self) -> None:
        script = ScriptDirectory.from_config(migration_config())
        assert upgrade_targets(script) == "heads"
        assert target_heads(script, "heads") == [_core_head()]

    def test_a_new_database_takes_both_heads(self, engine: Any, branch: Path) -> None:
        with engine.connect() as conn:
            _upgrade(_cfg(conn, [_pack(branch)]), [_pack(branch)])
            assert _rows(conn) == {_core_head(), BRANCH_REVISION}
            assert "synthetic_widget" in inspect(conn).get_table_names()
            assert "nodes" in inspect(conn).get_table_names()

    def test_the_branch_downgrades_alone_and_upgrades_again(self, engine: Any, branch: Path) -> None:
        with engine.connect() as conn:
            cfg = _cfg(conn, [_pack(branch)])
            _upgrade(cfg, [_pack(branch)])
            command.downgrade(cfg, "synthetic@-1")
            assert _rows(conn) == {_core_head()}
            assert "synthetic_widget" not in inspect(conn).get_table_names()
            assert "nodes" in inspect(conn).get_table_names()
            _upgrade(cfg, [_pack(branch)])
            assert _rows(conn) == {_core_head(), BRANCH_REVISION}

    def test_a_branch_upgrades_a_database_already_at_the_cores_head(self, engine: Any, branch: Path) -> None:
        with engine.connect() as conn:
            command.upgrade(_cfg(conn), "heads")
            assert _rows(conn) == {_core_head()}
            _upgrade(_cfg(conn, [_pack(branch)]), [_pack(branch)])
            assert _rows(conn) == {_core_head(), BRANCH_REVISION}

    def test_a_retired_branch_stays_known_and_is_not_upgraded(self, engine: Any, branch: Path) -> None:
        with engine.connect() as conn:
            _upgrade(_cfg(conn, [_pack(branch)]), [_pack(branch)])
            # The product no longer composes the pack but keeps its folder.
            cfg = _cfg(conn, retired=[branch])
            script = ScriptDirectory.from_config(cfg)
            check_database_revision(_rows(conn), script)
            assert upgrade_targets(script) == [_core_head()]
            _upgrade(cfg)
            assert _rows(conn) == {_core_head(), BRANCH_REVISION}

    def test_a_dropped_branch_without_its_folder_refuses_boot(self, engine: Any, branch: Path) -> None:
        with engine.connect() as conn:
            _upgrade(_cfg(conn, [_pack(branch)]), [_pack(branch)])
            with pytest.raises(DatabaseRevisionUnknownError):
                check_database_revision(_rows(conn), ScriptDirectory.from_config(migration_config()))

    def test_a_new_database_never_gets_a_retired_branchs_tables(self, engine: Any, branch: Path) -> None:
        with engine.connect() as conn:
            _upgrade(_cfg(conn, retired=[branch]))
            assert _rows(conn) == {_core_head()}
            assert "synthetic_widget" not in inspect(conn).get_table_names()

    def test_startup_migrates_a_packs_branch(self, engine: Any, branch: Path) -> None:
        from src.app import _run_migrations

        with patch("src.app.get_engine", return_value=engine):
            _run_migrations([_pack(branch)])
        with engine.connect() as conn:
            assert _rows(conn) == {_core_head(), BRANCH_REVISION}
            assert conn.execute(text("SELECT count(*) FROM synthetic_widget")).scalar() == 0

    def test_a_retired_branch_on_the_cores_head_still_boots(self, engine: Any, tmp_path: Path) -> None:
        # A branch begun on the core's head, before the core moved on: the database's
        # one row is the branch's, past the core's head. Retired, it must still boot.
        folder = tmp_path / "on_head"
        folder.mkdir()
        (folder / f"{BRANCH_REVISION}_synthetic.py").write_text(
            _REVISION.format(revision=BRANCH_REVISION, branch_point=_core_head())
        )
        with engine.connect() as conn:
            _upgrade(_cfg(conn, [_pack(folder)]), [_pack(folder)])
            assert _rows(conn) == {BRANCH_REVISION}
            cfg = _cfg(conn, retired=[folder])
            script = ScriptDirectory.from_config(cfg)
            check_database_revision(_rows(conn), script)
            assert upgrade_targets(script) == [_core_head()]
            _upgrade(cfg)
            assert _rows(conn) == {BRANCH_REVISION}
