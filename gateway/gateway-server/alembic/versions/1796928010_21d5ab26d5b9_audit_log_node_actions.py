# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""audit actions on nodes: *_waypoint* becomes *_node*

Data only: the audit log's action names for nodes follow the names the
gateway writes.

Revision ID: 21d5ab26d5b9
Revises: 8a192784127f
Create Date: 2026-12-10 00:00:10.000000

"""

from collections.abc import Sequence
from typing import Union

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "21d5ab26d5b9"
down_revision: Union[str, None] = "8a192784127f"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


ACTIONS = (
    "auto_commission_waypoint",
    "rename_waypoint",
    "commission_waypoint",
    "decommission_waypoint",
    "delete_waypoint",
    "update_waypoint_name",
    "update_waypoint_detached",
)


def upgrade() -> None:
    if "audit_log" not in sa.inspect(op.get_bind()).get_table_names():
        return
    update = sa.text("UPDATE audit_log SET action = replace(action, 'waypoint', 'node') WHERE action IN :actions")
    op.execute(update.bindparams(sa.bindparam("actions", ACTIONS, expanding=True)))


def downgrade() -> None:
    raise NotImplementedError("Downgrades are not supported. Ship a new forward migration instead.")
