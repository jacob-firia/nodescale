# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Each device's links (``LinkStore``, ``src/mesh/device_links.py``), a ``device_links`` row per link."""

from __future__ import annotations

from typing import TYPE_CHECKING

from src.infrastructure.persistence.models.device_link_model import DeviceLinkModel
from src.mesh.device_links import MeshLink

if TYPE_CHECKING:
    from collections.abc import Callable, Sequence

    from sqlalchemy.orm import Session


class DeviceLinkRepository:
    """Loads and saves ``device_links`` rows, a short-lived session per call."""

    def __init__(self, session_factory: Callable[[], Session]) -> None:
        self._session_factory = session_factory

    def load(self) -> list[MeshLink]:
        session = self._session_factory()
        try:
            return [
                MeshLink(
                    mesh_id=row.mesh_id,
                    link_mac=row.link_mac,
                    device_id=row.device_id,
                    address=row.address,
                    last_heard=row.last_heard,
                    active=row.active,
                )
                for row in session.query(DeviceLinkModel).all()
            ]
        finally:
            session.close()

    def save(self, links: Sequence[MeshLink]) -> None:
        session = self._session_factory()
        try:
            for link in links:
                session.merge(
                    DeviceLinkModel(
                        mesh_id=link.mesh_id,
                        link_mac=link.link_mac,
                        device_id=link.device_id,
                        address=link.address,
                        last_heard=link.last_heard,
                        active=link.active,
                    )
                )
            session.commit()
        finally:
            session.close()

    def delete(self, device_id: str) -> None:
        session = self._session_factory()
        try:
            session.query(DeviceLinkModel).filter_by(device_id=device_id).delete()
            session.commit()
        finally:
            session.close()
