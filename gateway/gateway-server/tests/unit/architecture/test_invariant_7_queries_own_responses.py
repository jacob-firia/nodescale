# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Architecture Invariant §7: query modules in core/ own response schemas.

Each core context that has a use_cases/queries/ or use_cases/commands/ subdirectory
must also expose a schemas/ subdirectory (either at the context root or under
use_cases/) where its response Pydantic models live. This enforces that response
shape is owned by the core layer next to the code that produces it, not in
api/schemas/ above.

Use cases live under src/core/<ctx>/use_cases/, and the canonical location of
the response models is use_cases/schemas/.
"""

from pathlib import Path

CORE_SRC = Path(__file__).resolve().parents[3] / "src" / "core"

# Contexts that legitimately do not need a schemas/ subdirectory:
# - shared: cross-cutting types (CamelModel base, pagination wrapper)
# - system: get_updates returns (list, bool) built from an interface-injected
#   version_schema callable — no Pydantic shape of its own
# - cloud: heartbeat publisher exposes no REST-facing types
EXEMPT_CONTEXTS = frozenset({"shared", "system", "cloud"})


def test_each_context_with_queries_or_commands_has_schemas_directory():
    contexts_with_queries_or_commands: list[str] = []
    for context_dir in sorted(CORE_SRC.iterdir()):
        if not context_dir.is_dir():
            continue
        if context_dir.name in EXEMPT_CONTEXTS:
            continue
        # use_cases/queries and use_cases/commands are the canonical locations.
        # Some contexts still have queries/commands at the top
        # of the use_cases tree (asset_tags, devices) — accept either shape.
        use_cases = context_dir / "use_cases"
        has_queries = (use_cases / "queries").is_dir() or (context_dir / "queries").is_dir()
        has_commands = (use_cases / "commands").is_dir() or (context_dir / "commands").is_dir()
        if has_queries or has_commands:
            contexts_with_queries_or_commands.append(context_dir.name)

    # Accept schemas at either the context root or under use_cases/
    # (canonical). Either location satisfies the invariant.
    missing_schemas = [
        context
        for context in contexts_with_queries_or_commands
        if not (CORE_SRC / context / "schemas").is_dir() and not (CORE_SRC / context / "use_cases" / "schemas").is_dir()
    ]

    assert not missing_schemas, (
        f"These core contexts have queries/commands but no schemas/ directory "
        f"(checked both <ctx>/schemas/ and <ctx>/use_cases/schemas/): {missing_schemas}"
    )
