# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""device_notes: waypoint_id becomes node_id

Renames the column, its foreign key to nodes and its index.

Revision ID: 10dc20469ed4
Revises: 61430deff641
Create Date: 2026-12-10 00:00:03.000000

"""

from collections.abc import Sequence
from typing import Union

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "10dc20469ed4"
down_revision: Union[str, None] = "61430deff641"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    insp = sa.inspect(op.get_bind())
    cols = {c["name"] for c in insp.get_columns("device_notes")}
    fks = {fk["name"] for fk in insp.get_foreign_keys("device_notes")}
    indexes = {ix["name"] for ix in insp.get_indexes("device_notes")}
    if (
        "waypoint_id" not in cols
        and "fk_device_notes_node_id_nodes" in fks
        and "ix_device_notes_node_created" in indexes
    ):
        return

    op.drop_index("ix_device_notes_waypoint_created", "device_notes", if_exists=True)
    if "waypoint_id" in cols and "node_id" in cols:
        # The schema fixup added node_id next to waypoint_id: waypoint_id holds the values.
        op.execute("UPDATE device_notes SET node_id = waypoint_id WHERE node_id IS NULL OR node_id = ''")
        with op.batch_alter_table("device_notes", recreate="always", reflect_kwargs={"resolve_fks": False}) as b:
            b.drop_column("waypoint_id")
    elif "waypoint_id" in cols:
        op.alter_column("device_notes", "waypoint_id", new_column_name="node_id")

    # Dropping the old column dropped its foreign key with it; renaming it kept the key.
    fks = {fk["name"] for fk in sa.inspect(op.get_bind()).get_foreign_keys("device_notes")}
    stale = fks - {None, "fk_device_notes_node_id_nodes"}
    if stale or "fk_device_notes_node_id_nodes" not in fks:
        with op.batch_alter_table("device_notes", recreate="always", reflect_kwargs={"resolve_fks": False}) as b:
            for name in sorted(stale):
                b.drop_constraint(name, type_="foreignkey")
            b.create_foreign_key("fk_device_notes_node_id_nodes", "nodes", ["node_id"], ["node_id"], ondelete="CASCADE")
    op.create_index("ix_device_notes_node_created", "device_notes", ["node_id", "created_at"], if_not_exists=True)


def downgrade() -> None:
    raise NotImplementedError("Downgrades are not supported. Ship a new forward migration instead.")
