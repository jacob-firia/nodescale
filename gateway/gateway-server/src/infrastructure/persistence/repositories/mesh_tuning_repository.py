# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Each radio's tuning (``MeshTuningStorePort``), a ``mesh_tuning`` row per radio."""

from __future__ import annotations

from typing import TYPE_CHECKING

from src.core.gateway.use_cases.schemas.mesh_config_schemas import MeshTuning, MeshTuningUpdate
from src.infrastructure.persistence.models.gateway_models import MeshTuningModel

if TYPE_CHECKING:
    from sqlalchemy.orm import Session

FIELDS: tuple[str, ...] = tuple(MeshTuning.model_fields)


class MeshTuningRepository:
    """Reads and saves ``mesh_tuning`` rows."""

    def __init__(self, db: Session) -> None:
        self._db = db

    def stored(self, radio: str) -> dict[str, int | None]:
        row = self._db.get(MeshTuningModel, radio)
        return {field: getattr(row, field) if row is not None else None for field in FIELDS}

    def get(self, radio: str) -> MeshTuning:
        return MeshTuning(**{k: v for k, v in self.stored(radio).items() if v is not None})

    def save(self, radio: str, update: MeshTuningUpdate) -> MeshTuning:
        row = self._db.get(MeshTuningModel, radio)
        if row is None:
            row = MeshTuningModel(radio=radio)
            self._db.add(row)
        for field, value in update.model_dump(by_alias=False, exclude_none=True).items():
            setattr(row, field, value)
        self._db.commit()
        return self.get(radio)
