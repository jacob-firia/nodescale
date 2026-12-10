# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""SQLAlchemy declarative base with naming convention.

All ORM models inherit from Base. The naming convention ensures
all constraints have deterministic names, which is required for
Alembic migrations (especially SQLite batch mode).
"""

from sqlalchemy import MetaData
from sqlalchemy.orm import DeclarativeBase

convention = {
    "ix": "ix_%(table_name)s_%(column_0_name)s",
    "uq": "uq_%(table_name)s_%(column_0_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}


class Base(DeclarativeBase):
    """Base class for all ORM models.

    Includes a MetaData naming convention so Alembic can reliably
    detect, create, and drop constraints across all backends.
    """

    metadata = MetaData(naming_convention=convention)
