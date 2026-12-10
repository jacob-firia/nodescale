# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""the node table: waypoints becomes nodes

Renames the table, its key column (node_id), its primary key and unique
constraint, and adds the name index the model declares. The ids are kept.
A table the schema fixup created empty next to the other is dropped; when
both hold rows the revision stops.

Revision ID: 3847dbe2b369
Revises: a19fe1eb81ec
Create Date: 2026-12-10 00:00:01.000000

"""

from collections.abc import Sequence
from typing import Union

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "3847dbe2b369"
down_revision: Union[str, None] = "a19fe1eb81ec"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    bind = op.get_bind()
    tables = set(sa.inspect(bind).get_table_names())
    if "waypoints" in tables and "nodes" in tables:
        _drop_the_empty_one(bind)
        tables = set(sa.inspect(bind).get_table_names())
    if "waypoints" in tables:
        op.rename_table("waypoints", "nodes")

    insp = sa.inspect(bind)
    if "waypoint_id" in {c["name"] for c in insp.get_columns("nodes")}:
        op.execute("ALTER TABLE nodes RENAME COLUMN waypoint_id TO node_id")
        insp = sa.inspect(bind)

    # The constraint names follow the table's name (the models' naming convention).
    # A constraint with no name (a table built before migrations) is kept as it is.
    pk = insp.get_pk_constraint("nodes").get("name")
    uniques = insp.get_unique_constraints("nodes")
    stale = {u["name"] for u in uniques if u["name"] and u["name"] != "uq_nodes_device_id"}
    device_id_unique = any(u["column_names"] == ["device_id"] and u["name"] not in stale for u in uniques)
    if pk not in (None, "pk_nodes") or stale:
        with op.batch_alter_table("nodes", recreate="always") as b:
            if pk not in (None, "pk_nodes"):
                b.drop_constraint(pk, type_="primary")
                b.create_primary_key("pk_nodes", ["node_id"])
            for name in sorted(stale):
                b.drop_constraint(name, type_="unique")
            if not device_id_unique:
                b.create_unique_constraint("uq_nodes_device_id", ["device_id"])
    op.create_index("ix_nodes_name", "nodes", ["name"], if_not_exists=True)


def _drop_the_empty_one(bind: sa.Connection) -> None:
    """Both tables exist: one is a copy the schema fixup created empty. Drop it, never data."""
    old_rows = bind.execute(sa.text("SELECT count(*) FROM waypoints")).scalar()
    new_rows = bind.execute(sa.text("SELECT count(*) FROM nodes")).scalar()
    if old_rows and new_rows:
        raise RuntimeError(
            f"Both waypoints ({old_rows} rows) and nodes ({new_rows} rows) hold rows: "
            "merge them by hand, keep one table, and start the gateway again."
        )
    op.drop_table("nodes" if not new_rows else "waypoints")


def downgrade() -> None:
    raise NotImplementedError("Downgrades are not supported. Ship a new forward migration instead.")
