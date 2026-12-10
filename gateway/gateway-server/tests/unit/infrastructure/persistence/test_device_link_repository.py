# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""The device-link repository, against a really-migrated database.

Production runs ``alembic upgrade head``, never ``create_all``, so this is also
the check that the ``device_links`` migration is well-formed. What is pinned is
what the gateway depends on after a restart: every link comes back as saved,
and saving a link again replaces it rather than adding a second row.
"""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING, Any

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from src.infrastructure.persistence.repositories.device_links import DeviceLinkRepository
from src.mesh.device_links import MeshLink

if TYPE_CHECKING:
    from collections.abc import Iterator

pytestmark = pytest.mark.unit

DEVICE = "00:00:5E:EF:10:00:00:0B"
COPROC_MAC = "00:00:5E:EF:10:00:00:08"


@pytest.fixture
def repo(tmp_path: Path) -> Iterator[DeviceLinkRepository]:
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
    yield DeviceLinkRepository(session_factory=sessionmaker(bind=engine))
    engine.dispose()


def _sorted(links: Any) -> list[MeshLink]:
    return sorted(links, key=lambda link: (link.mesh_id, link.link_mac))


def test_an_empty_table_loads_no_links(repo: DeviceLinkRepository) -> None:
    assert repo.load() == []


def test_links_come_back_as_saved_and_a_resave_replaces(repo: DeviceLinkRepository) -> None:
    thread = MeshLink("2p4ghz", COPROC_MAC, DEVICE, "fdde:ad00:beef::9", 1_790_000_000.5, True)
    repo.save([thread])

    left = MeshLink("2p4ghz", COPROC_MAC, DEVICE, "fdde:ad00:beef::9", 1_790_000_100.0, False)
    wisun = MeshLink("subghz", DEVICE, DEVICE, "fd12:3456::200:5eef:1000:b", None, True)
    repo.save([left, wisun])

    assert _sorted(repo.load()) == [left, wisun]
