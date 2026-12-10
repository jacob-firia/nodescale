# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""firmware_rollouts: waypoint_ids becomes node_ids

Renames the JSON column of node ids.

Revision ID: a43b6d6b1414
Revises: fc5432442fe0
Create Date: 2026-12-10 00:00:06.000000

"""

from collections.abc import Sequence
from typing import Union

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "a43b6d6b1414"
down_revision: Union[str, None] = "fc5432442fe0"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    cols = {c["name"] for c in sa.inspect(op.get_bind()).get_columns("firmware_rollouts")}
    if "waypoint_ids" not in cols:
        return

    if "node_ids" in cols:
        # The schema fixup added node_ids next to waypoint_ids: waypoint_ids holds the values.
        op.execute("UPDATE firmware_rollouts SET node_ids = waypoint_ids WHERE node_ids IS NULL OR node_ids = ''")
        with op.batch_alter_table("firmware_rollouts", recreate="always") as b:
            b.drop_column("waypoint_ids")
    else:
        op.alter_column("firmware_rollouts", "waypoint_ids", new_column_name="node_ids")


def downgrade() -> None:
    raise NotImplementedError("Downgrades are not supported. Ship a new forward migration instead.")
