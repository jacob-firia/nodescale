# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Schema fixup for recovery from a partial migration.

Diffs the live database columns against ORM metadata and emits
ALTER TABLE ADD COLUMN for anything missing. Startup calls it when an
upgrade fails with "already exists", so the database can be stamped at
its heads with a complete schema (``src.app._run_migrations``).
"""

import logging
from typing import Any

from sqlalchemy import inspect, text
from sqlalchemy.engine import Engine

from .base_model import Base

log = logging.getLogger(__name__)


def _python_default_to_sql(column: Any) -> str | None:
    """Extract a SQL-literal DEFAULT from a Column's Python default.

    Handles bool→0/1, int, float, str.  Returns None for callables
    (e.g. datetime.utcnow) since those can't be expressed as a
    server default in a simple ALTER TABLE.
    """
    if column.default is None:
        return None
    arg = column.default.arg
    if callable(arg):
        return None
    if isinstance(arg, bool):
        return "1" if arg else "0"
    if isinstance(arg, int | float):
        return str(arg)
    if isinstance(arg, str):
        return f"'{arg}'"
    return None


def fixup_pre_alembic_schema(engine: Engine) -> list[str]:
    """Add missing tables/columns so the database matches ORM metadata.

    Returns a list of human-readable change descriptions (for logging).
    """
    inspector = inspect(engine)
    existing_tables = set(inspector.get_table_names())
    changes: list[str] = []

    for table in Base.metadata.sorted_tables:
        if table.name not in existing_tables:
            table.create(bind=engine, checkfirst=True)
            changes.append(f"Created table {table.name}")
            continue

        existing_columns = {c["name"] for c in inspector.get_columns(table.name)}

        for column in table.columns:
            if column.name in existing_columns:
                continue

            col_type = column.type.compile(dialect=engine.dialect)
            parts = [f"ALTER TABLE {table.name} ADD COLUMN {column.name} {col_type}"]

            if not column.nullable:
                default_sql = _python_default_to_sql(column)
                if default_sql is not None:
                    parts.append(f"NOT NULL DEFAULT {default_sql}")
                else:
                    parts.append("NOT NULL DEFAULT ''")
            elif column.default is not None:
                default_sql = _python_default_to_sql(column)
                if default_sql is not None:
                    parts.append(f"DEFAULT {default_sql}")

            sql = " ".join(parts)
            with engine.connect() as conn:
                conn.execute(text(sql))
                conn.commit()

            changes.append(f"Added column {table.name}.{column.name}")

    return changes
