# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""The node log repository, against a really-migrated database (as test_device_note_repository.py)."""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING, Any

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from src.core.devices.node_log.dictionary import LogFormat
from src.core.devices.node_log.ports import StoredLogRecord
from src.infrastructure.persistence.repositories.node_logs import NodeLogRepository

if TYPE_CHECKING:
    from collections.abc import Iterator

pytestmark = pytest.mark.unit


@pytest.fixture
def repo(tmp_path: Path) -> Iterator[NodeLogRepository]:
    from alembic import command
    from alembic.config import Config

    db_path = tmp_path / "gateway.db"
    engine = create_engine(f"sqlite:///{db_path}")
    cfg = Config(str(Path(__file__).resolve().parents[4] / "alembic.ini"))
    cfg.set_main_option("sqlalchemy.url", f"sqlite:///{db_path}")
    with engine.connect() as conn:
        cfg.attributes["connection"] = conn
        command.upgrade(cfg, "head")
        conn.commit()
    yield NodeLogRepository(session_factory=sessionmaker(bind=engine))
    engine.dispose()


def rec(seq: int, ring: int = 1, device: str = "A") -> StoredLogRecord:
    return StoredLogRecord(device, ring, seq, bytes([6, 1, 2, 3, 4, 2, seq & 0x7F]), 2, 0, seq, None, 100.0, 0)


def test_records_are_kept_once_and_read_newest_first(repo: NodeLogRepository) -> None:
    assert repo.add_records([rec(0), rec(1)]) == 2
    assert repo.add_records([rec(1), rec(2)]) == 1
    assert [r.seq for r in repo.records("A", limit=10)] == [2, 1, 0]
    assert repo.records("A", limit=10)[0].record == rec(2).record
    assert repo.records("B", limit=10) == []


def test_the_resume_point_is_after_the_newest_record_of_the_newest_ring(repo: NodeLogRepository) -> None:
    assert repo.resume_point("A") is None
    repo.add_records([rec(5, ring=1), rec(0, ring=2)])
    assert repo.resume_point("A") == (2, 1)


def test_prune_keeps_the_newest(repo: NodeLogRepository) -> None:
    repo.add_records([rec(i) for i in range(10)])
    assert repo.prune("A", keep=3) == 7
    assert [r.seq for r in repo.records("A", limit=10)] == [9, 8, 7]
    assert repo.prune("A", keep=3) == 0


def test_formats_are_kept_once(repo: NodeLogRepository) -> Any:
    repo.add_formats([LogFormat(2, "a %d", "x.fpk"), LogFormat(2, "b", "x.fpk")])
    repo.add_formats([LogFormat(2, "a %d", "y.fpk"), LogFormat(0, "a %d", "core")])
    assert sorted((f.source, f.fmt) for f in repo.formats()) == [(0, "a %d"), (2, "a %d"), (2, "b")]
