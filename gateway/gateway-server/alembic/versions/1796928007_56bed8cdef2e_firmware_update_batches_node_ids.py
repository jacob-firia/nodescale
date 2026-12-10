# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""firmware_update_batches: waypoint_ids becomes node_ids

Renames the JSON column of node ids.

Revision ID: 56bed8cdef2e
Revises: a43b6d6b1414
Create Date: 2026-12-10 00:00:07.000000

"""

from collections.abc import Sequence
from typing import Union

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "56bed8cdef2e"
down_revision: Union[str, None] = "a43b6d6b1414"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    cols = {c["name"] for c in sa.inspect(op.get_bind()).get_columns("firmware_update_batches")}
    if "waypoint_ids" not in cols:
        return

    if "node_ids" in cols:
        # The schema fixup added node_ids next to waypoint_ids: waypoint_ids holds the values.
        op.execute("UPDATE firmware_update_batches SET node_ids = waypoint_ids WHERE node_ids IS NULL OR node_ids = ''")
        with op.batch_alter_table("firmware_update_batches", recreate="always") as b:
            b.drop_column("waypoint_ids")
    else:
        op.alter_column("firmware_update_batches", "waypoint_ids", new_column_name="node_ids")


def downgrade() -> None:
    raise NotImplementedError("Downgrades are not supported. Ship a new forward migration instead.")
