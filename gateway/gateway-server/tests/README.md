<!-- SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors -->
<!-- SPDX-License-Identifier: Apache-2.0 -->

# Tests Directory

Every test of the framework's gateway server lives here. A pack's own tests
live with the pack.

## Structure

```
tests/
├── unit/           # One module at a time; mirrors src/ (core/, mesh/, api/, …)
│   └── architecture/  # Invariants that enforce the layer rules
├── integration/    # Several modules together: DB, real sockets, mock mesh
│   └── features/   # Mirror of the feature slices
├── e2e/            # Full app boot with mock nodes (see e2e/README.md)
├── fixtures/       # Shared harnesses (mock mesh bus, CoAP test harness)
├── snapshots/      # Golden files (OpenAPI, route roles)
├── load/           # Standalone load scripts, not collected by pytest
└── conftest.py     # Fixtures every suite gets (process globals, DB cleanup)
```

> `tests/load/polling_soak.py` is a **standalone script, not a pytest module** — it is run
> directly against a gateway (`uv run python tests/load/polling_soak.py --help` for its options) and is
> deliberately outside the `python_files` patterns, so no pytest selection collects it. An empty
> result for `tests/load/` is expected, not a gap.

## Tests are hermetic

Every test must pass the same way on any machine: a laptop, a container, or
a hosted CI runner. Never depend on the checkout's folder name, the host's
identity, an IPv6 network, or a developer's `.env`. The root `conftest.py`
enforces what it can for every test: each pytest process gets a database file
of its own (`DB_URL`), the machine id is fixed, and an IPv6 literal such as
`::1` resolves on a host with no IPv6 network. A test that needs a file or a
port takes a fresh one (`tmp_path`, port 0), never a fixed one, since the suite
runs on every core at once.

## Running Tests

```bash
uv run pytest -m unit          # Unit tests (fast)
uv run pytest -m integration   # Integration tests
uv run pytest -m e2e           # End-to-end tests
uv run pytest -m golden        # The reference application's golden master
uv run pytest -m perf -n0      # Performance budgets (excluded by default)
```

## Test Placement Rules

- **One module under test** → `tests/unit/`, at the path that mirrors `src/`
- **Several modules or layers together** → `tests/integration/`
  (feature slices under `tests/integration/features/{feature}/`)
- **Full HTTP cycle through the booted app** → `tests/e2e/`
- **Performance budgets** are marked `perf`, which the default run excludes

The default `uv run pytest` runs every tier but `perf`, on every core; `-m`
selects one tier, and `-n0` runs in one process.
