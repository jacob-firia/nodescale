<!-- SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors -->
<!-- SPDX-License-Identifier: Apache-2.0 -->

# SQLite DDL Safety Rules

This document covers SQLite-specific pitfalls for Alembic migrations on the gateway-server.

## Why SQLite DDL needs special care

Python's `sqlite3` driver opens a transaction only before `INSERT`, `UPDATE` and `DELETE`, so a `CREATE` or `ALTER` run outside one commits by itself. `env.py` therefore opens a real transaction (`BEGIN`) before the run, and every revision in it lands together with the `alembic_version` row, or not at all.

That transaction does not cover every way a database can get ahead of its ledger. A schema changed by hand, or by a container running migrations its image does not have, leaves tables and columns that a revision then tries to create again. When a multi-DDL migration meets such a database:

- `alembic_version` still points to the *previous* revision.
- The new table already exists on disk.
- Re-running the migration fails with `"table already exists"`.
- The gateway cannot start.

A migration that combines a `CREATE TABLE` with an `ALTER TABLE` on another table can stop halfway: the table is created, the `ALTER` fails, and the migration cannot be retried.

## The one-DDL-target-per-migration rule

**Each migration must touch exactly one DDL target** (one table create, one table alter, or one table drop). If a change requires multiple DDL targets, split it into separate migration files.

### What's safe in a single migration

- One `op.create_table()` call (with its own indexes/constraints)
- One `batch_alter_table()` block adding/modifying columns on an existing table
- One `op.drop_table()` call
- Multiple column additions to the *same* table in one `batch_alter_table()` block

### What needs splitting

- `CREATE TABLE` + `ALTER TABLE` on a different table
- `ALTER TABLE` on two different tables
- `CREATE TABLE` + `DROP TABLE`
- Any combination of DDL on multiple tables

### How to split a multi-table migration

If `alembic revision --autogenerate` generates a migration with multiple DDL targets, split it manually:

```bash
# 1. Generate the combined migration
uv run alembic revision --autogenerate -m "add foo table and bar columns"

# 2. Look at the generated file -- it has two DDL targets. Delete it.
rm alembic/versions/<timestamp>_<hash>_add_foo_table_and_bar_columns.py

# 3. Create two separate migrations with targeted descriptions
uv run alembic revision --autogenerate -m "add foo table"
# Edit: keep only the create_table('foo') operations, delete the rest

uv run alembic revision --autogenerate -m "add bar columns to baz"
# Edit: keep only the batch_alter_table('baz') operations, delete the rest
```

Alternatively, create empty revisions and fill them manually:

```bash
uv run alembic revision -m "add foo table"
uv run alembic revision -m "add bar columns to baz"
# Edit each file with the appropriate operations
```

## Idempotency patterns

Every migration must be **idempotent** -- safe to re-run if a previous attempt partially succeeded. Use `sa.inspect()` to check state before making changes.

### Guard CREATE TABLE

```python
def upgrade() -> None:
    conn = op.get_bind()
    inspector = sa.inspect(conn)
    if "my_table" not in inspector.get_table_names():
        op.create_table(
            "my_table",
            sa.Column("id", sa.Integer(), nullable=False),
            sa.PrimaryKeyConstraint("id", name=op.f("pk_my_table")),
        )
```

### Guard ADD COLUMN

For one column:

```python
def upgrade() -> None:
    conn = op.get_bind()
    inspector = sa.inspect(conn)
    columns = {c["name"] for c in inspector.get_columns("gateway_settings")}
    if "site_notes" not in columns:
        with op.batch_alter_table("gateway_settings") as batch_op:
            batch_op.add_column(sa.Column("site_notes", sa.String(), nullable=True))
```

### Guard DROP TABLE

For a table:

```python
def upgrade() -> None:
    conn = op.get_bind()
    inspector = sa.inspect(conn)
    if "firmware_audit_events" in inspector.get_table_names():
        op.drop_table("firmware_audit_events")
```

### Guard multiple columns on the same table

Check which columns are missing, then add only those:

```python
def upgrade() -> None:
    conn = op.get_bind()
    inspector = sa.inspect(conn)
    existing = {c["name"] for c in inspector.get_columns("nodes")}
    new_columns = [
        ("commissioned_at", sa.DateTime()),
        ("commissioned_by", sa.String()),
    ]
    missing = [(n, t) for n, t in new_columns if n not in existing]
    if missing:
        with op.batch_alter_table("nodes") as batch_op:
            for col_name, col_type in missing:
                batch_op.add_column(sa.Column(col_name, col_type, nullable=True))
```

### Guard ADD COLUMN with server_default

For a column with a server default:

```python
def upgrade() -> None:
    conn = op.get_bind()
    inspector = sa.inspect(conn)
    columns = {c["name"] for c in inspector.get_columns("nodes")}
    if "is_detached" not in columns:
        op.add_column(
            "nodes",
            sa.Column("is_detached", sa.Boolean(), nullable=False, server_default="0"),
        )
```

## Recovery from partial failures

`_run_migrations()` in `src/app.py` includes automatic recovery for partial migration failures. On startup, if `upgrade heads` fails with an "already exists" error, it:

1. Uses `fixup_pre_alembic_schema()` to add any missing columns/tables from the ORM metadata
2. Stamps the database at its heads
3. Logs a warning so the issue is visible

However, recovery is only possible when migrations are **idempotent**. A non-idempotent migration that crashes will leave the database in a state that even the recovery logic cannot fix, requiring manual intervention on the gateway.

## The baseline

The core's revisions in `versions/` start from one baseline, which creates every table the
core's models declare and nothing else. It runs only on an empty database, so it creates
without checking first, and it has no downgrade. A later revision follows it as an ordinary
revision does.

A database whose ledger names a revision this folder does not have is refused at start
(`src/infrastructure/database/revision_guard.py`), before any migration runs: a newer image
migrated it, or its revisions are on a line this one does not continue.

## A pack's own migrations

The core's revisions in `versions/` are one chain with one head. A pack whose tables need
migrations of their own keeps them in a folder of its own, named by its
`PackRegistration.migrations`:

- the pack's first revision sets `branch_labels = ("<pack id>",)` and `down_revision` to the
  core's head at that moment; never re-parent a core revision onto it;
- startup reads the core's folder and every composed pack's (`version_locations`), and upgrades
  to `heads`: once the core moves on, the database holds one row per branch;
- a pack's downgrade runs alone, `alembic downgrade <pack id>@-1`. The core's revisions refuse
  downgrades;
- a product that stops composing a pack passes its folder to `create_app(retired_migrations=...)`.
  The revisions stay known, so a gateway that ran the pack still boots; the branch is not
  upgraded, and a new database never gets its tables.

`src/infrastructure/database/migrations.py` holds the rule; `tests/integration/test_migration_heads.py`
proves it on a synthetic branch.

## Pre-commit checklist

Before committing a new migration, verify:

- [ ] **One DDL target**: the migration touches only one table's DDL
- [ ] **Idempotent**: every `CREATE TABLE`, `ADD COLUMN`, and `DROP TABLE` is guarded with an `inspector` check (a baseline, which runs only on an empty database, is the one exception)
- [ ] **No model imports**: uses `op.*` and `sa.*` only, never imports from `src.*` (a model changes after the migration is written; the migration must not)
- [ ] **Downgrade raises**: `downgrade()` raises `NotImplementedError`
- [ ] **Descriptive message**: migration message describes the change (e.g., `"add rpc_timeout to mesh_tuning"`)
- [ ] **Tested against fresh DB**: `uv run alembic upgrade head` succeeds from scratch
- [ ] **Tested against existing DB**: migration applies cleanly to a database at the previous revision
