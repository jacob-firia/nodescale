# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""property_sync: waypoint_id becomes node_id

Renames the column and its foreign key to nodes; the primary key keeps its name.

Revision ID: e42d51fc808d
Revises: 10dc20469ed4
Create Date: 2026-12-10 00:00:04.000000

"""

from collections.abc import Sequence
from typing import Union

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "e42d51fc808d"
down_revision: Union[str, None] = "10dc20469ed4"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    insp = sa.inspect(op.get_bind())
    cols = {c["name"] for c in insp.get_columns("property_sync")}
    fks = {fk["name"] for fk in insp.get_foreign_keys("property_sync")}
    if "waypoint_id" not in cols and "fk_property_sync_node_id_nodes" in fks:
        return

    if "waypoint_id" in cols and "node_id" in cols:
        # The schema fixup added node_id next to waypoint_id: waypoint_id holds the values.
        op.execute("UPDATE property_sync SET node_id = waypoint_id WHERE node_id IS NULL OR node_id = ''")
        with op.batch_alter_table("property_sync", recreate="always", reflect_kwargs={"resolve_fks": False}) as b:
            b.drop_constraint("pk_property_sync", type_="primary")
            b.drop_column("waypoint_id")
            b.create_primary_key("pk_property_sync", ["node_id", "feature_set", "prop"])
    elif "waypoint_id" in cols:
        # The primary key keeps its name and follows the column.
        op.alter_column("property_sync", "waypoint_id", new_column_name="node_id")

    # Dropping the old column dropped its foreign key with it; renaming it kept the key.
    fks = {fk["name"] for fk in sa.inspect(op.get_bind()).get_foreign_keys("property_sync")}
    stale = fks - {None, "fk_property_sync_node_id_nodes"}
    if stale or "fk_property_sync_node_id_nodes" not in fks:
        with op.batch_alter_table("property_sync", recreate="always", reflect_kwargs={"resolve_fks": False}) as b:
            for name in sorted(stale):
                b.drop_constraint(name, type_="foreignkey")
            b.create_foreign_key(
                "fk_property_sync_node_id_nodes", "nodes", ["node_id"], ["node_id"], ondelete="CASCADE"
            )


def downgrade() -> None:
    raise NotImplementedError("Downgrades are not supported. Ship a new forward migration instead.")
