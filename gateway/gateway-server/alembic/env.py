# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Alembic migration environment.

Configures Alembic for:
- SQLite batch mode (render_as_batch=True)
- Programmatic DB URL from application Settings
- Model discovery via model_registry
"""

import logging
from logging.config import fileConfig

from alembic import context
from sqlalchemy import Connection, engine_from_config, pool

from src.infrastructure.config import get_settings
from src.infrastructure.database import Base, register_models

# Interpret the config file for Python logging
config = context.config

if config.config_file_name is not None and logging.getLogger().handlers:
    # Run by the gateway at startup (app.py), which configured logging first
    # (``src/cli/serve/run.py`` ``log_config``). fileConfig would replace the root
    # handler with alembic.ini's plain one, so every later line would lose its
    # timestamp and the formatter that keeps secrets out of logged URLs. Keep
    # the gateway's handlers, and take
    # alembic.ini's levels as fileConfig always did (root INFO, SQLAlchemy's
    # engine WARN so no SQL statement is logged).
    logging.getLogger().setLevel(min(logging.getLogger().level or logging.INFO, logging.INFO))
    logging.getLogger("sqlalchemy.engine").setLevel(logging.WARNING)
elif config.config_file_name is not None:
    # Run from the alembic CLI, with no logging configured yet.
    # disable_existing_loggers=False prevents Alembic from silently disabling
    # all application loggers (src.*, mesh.*) that were created before this
    # point.  Without this, log.critical() in exception handlers produces no
    # output.
    fileConfig(config.config_file_name, disable_existing_loggers=False)

# The models the migrations are compared against. A program that runs the
# migrations itself (the app, its tests) hands over its connection and has
# registered its own product's models first. Run from the alembic command line
# (autogenerate, offline SQL), the revisions are the core's own folder's, so
# the target is the core's models alone: a pack's tables have revisions of
# their own, in the pack's folder.
if "connection" not in config.attributes:
    register_models([])

target_metadata = Base.metadata


def run_migrations_offline() -> None:
    """Run migrations in 'offline' mode — generates SQL without a DB connection."""
    url = get_settings().DB_URL
    context.configure(
        url=url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        render_as_batch=True,
    )

    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    """Run migrations in 'online' mode — connects to the DB and applies."""
    settings = get_settings()

    # Allow an external connection to be passed in (for programmatic use / tests)
    connectable = config.attributes.get("connection", None)

    if connectable is None:
        # Build engine from settings
        configuration = config.get_section(config.config_ini_section, {})
        configuration["sqlalchemy.url"] = settings.DB_URL

        # SQLite needs check_same_thread=False
        connect_args = {}
        if "sqlite" in settings.DB_URL:
            connect_args["check_same_thread"] = False

        connectable = engine_from_config(
            configuration,
            prefix="sqlalchemy.",
            poolclass=pool.NullPool,
            connect_args=connect_args,
        )

    def _run_with_connection(connection: Connection) -> None:
        sqlite = connection.dialect.name == "sqlite"
        context.configure(
            connection=connection,
            target_metadata=target_metadata,
            render_as_batch=True,
            compare_type=True,
            transactional_ddl=True if sqlite else None,
        )
        if sqlite:
            _begin_sqlite_transaction(connection)
        with context.begin_transaction():
            context.run_migrations()

    if isinstance(connectable, Connection):
        # Already have a connection (the app's runner, tests): its owner commits
        # or rolls back, so a failed upgrade leaves the database as it was.
        _run_with_connection(connectable)
    else:
        # Have an Engine — open a connection, and commit what ran.
        with connectable.connect() as connection:
            _run_with_connection(connection)
            connection.commit()


def _begin_sqlite_transaction(connection: Connection) -> None:
    """Open a real SQLite transaction, so DDL commits or rolls back with the rest.

    Python's sqlite3 driver begins a transaction only before INSERT, UPDATE and
    DELETE. A CREATE or ALTER run outside one commits by itself: a revision that
    fails halfway, or a power cut during a table rebuild, would leave its earlier
    tables and columns behind while ``alembic_version`` still names the revision
    before it. SQLite rolls DDL back like any other change once it is inside a
    transaction, so every revision in this run, and the ledger row, now land
    together or not at all. No revision may run a PRAGMA or VACUUM that only
    works outside a transaction.
    """
    if not connection.connection.dbapi_connection.in_transaction:
        connection.exec_driver_sql("BEGIN")


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
