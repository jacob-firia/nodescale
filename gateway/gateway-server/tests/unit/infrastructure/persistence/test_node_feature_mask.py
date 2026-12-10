# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""The feature-mask column, against a really-migrated database.

Production runs ``alembic upgrade head``, never ``create_all``, so a column
asserted against ORM metadata can pass here and be missing on a gateway in a
field. Running the real chain is also the only check that the migration itself
is well-formed under SQLite's batch rebuild.

What is pinned is the claim the column exists to make: the device type observed
before a restart is still readable after it. The in-memory NodeRegistry cannot
make that claim, which is the whole reason for the column.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker

from src.core.devices.records import NodeConfig
from src.infrastructure.store.persistence import hydrate_store, make_flush_callback
from src.infrastructure.store.store import Store

if TYPE_CHECKING:
    from collections.abc import Iterator
    from pathlib import Path

pytestmark = pytest.mark.unit

SENSOR_MASK = 0x39


def _migrate(db_path: Path) -> Any:
    """Run the real migration chain onto ``db_path``; return a session factory."""
    from pathlib import Path as _Path

    from alembic import command
    from alembic.config import Config

    engine = create_engine(f"sqlite:///{db_path}")
    alembic_ini = _Path(__file__).resolve().parents[4] / "alembic.ini"
    cfg = Config(str(alembic_ini))
    cfg.set_main_option("sqlalchemy.url", f"sqlite:///{db_path}")
    with engine.connect() as conn:
        cfg.attributes["connection"] = conn
        command.upgrade(cfg, "head")
        conn.commit()
    return engine, sessionmaker(bind=engine)


@pytest.fixture
def session_factory(tmp_path: Path) -> Iterator[Any]:
    engine, factory = _migrate(tmp_path / "gateway.db")
    yield factory
    engine.dispose()


def _make_store() -> Store:
    store = Store()
    store.register(NodeConfig, persistent=True)
    return store


def test_migration_adds_a_nullable_feature_mask_column(session_factory: Any) -> None:
    with session_factory() as db:
        cols = {row[1]: row for row in db.execute(text("PRAGMA table_info(nodes)")).fetchall()}

    assert "feature_mask" in cols, "the migration did not add the column"
    # notnull flag is index 3; 0 means nullable. NULL is the "never observed"
    # state that boot seeding skips, so a NOT NULL column would be wrong.
    assert cols["feature_mask"][3] == 0


def test_mask_survives_a_store_reload(session_factory: Any) -> None:
    """The reboot primitive: write through the store, drop everything in
    memory, hydrate a fresh store from the same database."""
    with session_factory() as db:
        store = _make_store()
        store.set_persistence_callback(make_flush_callback(db))
        store.put(
            NodeConfig,
            "node-1",
            NodeConfig(
                node_id="node-1",
                device_id="AA:BB:CC:DD:EE:01",
                name="Sensor 1",
                feature_mask=SENSOR_MASK,
            ),
        )

    with session_factory() as db:
        reloaded = _make_store()
        hydrate_store(reloaded, db)

    assert reloaded.get(NodeConfig, "node-1").feature_mask == SENSOR_MASK


def test_a_row_written_without_a_mask_reads_none(session_factory: Any) -> None:
    """Rows that predate the column — every row on a gateway at upgrade time —
    must hydrate as "never observed", not as a device with no features."""
    with session_factory() as db:
        store = _make_store()
        store.set_persistence_callback(make_flush_callback(db))
        store.put(
            NodeConfig,
            "node-2",
            NodeConfig(node_id="node-2", device_id="AA:BB:CC:DD:EE:02", name="Legacy"),
        )

    with session_factory() as db:
        reloaded = _make_store()
        hydrate_store(reloaded, db)

    assert reloaded.get(NodeConfig, "node-2").feature_mask is None
