# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""default node names: WP-<n> becomes N-<n>

Data only. A name of WP- followed by digits alone is a default name; any
other name is the user's and is kept.

Revision ID: 61430deff641
Revises: 3847dbe2b369
Create Date: 2026-12-10 00:00:02.000000

"""

from collections.abc import Sequence
from typing import Union

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "61430deff641"
down_revision: Union[str, None] = "3847dbe2b369"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    if "nodes" not in sa.inspect(op.get_bind()).get_table_names():
        return
    # Only a default name: WP- and digits, nothing else. A name somebody gave is kept.
    op.execute(
        "UPDATE nodes SET name = 'N-' || substr(name, 4) "
        "WHERE name GLOB 'WP-[0-9]*' AND substr(name, 4) NOT GLOB '*[^0-9]*'"
    )


def downgrade() -> None:
    raise NotImplementedError("Downgrades are not supported. Ship a new forward migration instead.")
