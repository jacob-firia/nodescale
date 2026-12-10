# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""mesh_rollups: waypoint_id becomes node_id

Renames the column; the unique constraint keeps its name.

Revision ID: fc5432442fe0
Revises: e42d51fc808d
Create Date: 2026-12-10 00:00:05.000000

"""

from collections.abc import Sequence
from typing import Union

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "fc5432442fe0"
down_revision: Union[str, None] = "e42d51fc808d"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    cols = {c["name"] for c in sa.inspect(op.get_bind()).get_columns("mesh_rollups")}
    if "waypoint_id" not in cols:
        return

    if "node_id" in cols:
        # The schema fixup added node_id next to waypoint_id: waypoint_id holds the values.
        op.execute("UPDATE mesh_rollups SET node_id = waypoint_id WHERE node_id IS NULL OR node_id = ''")
        with op.batch_alter_table("mesh_rollups", recreate="always") as b:
            b.drop_constraint("uq_mesh_rollups_node_bucket", type_="unique")
            b.drop_column("waypoint_id")
            b.create_unique_constraint("uq_mesh_rollups_node_bucket", ["node_id", "bucket_start"])
    else:
        # The unique constraint keeps its name and follows the column.
        op.alter_column("mesh_rollups", "waypoint_id", new_column_name="node_id")


def downgrade() -> None:
    raise NotImplementedError("Downgrades are not supported. Ship a new forward migration instead.")
