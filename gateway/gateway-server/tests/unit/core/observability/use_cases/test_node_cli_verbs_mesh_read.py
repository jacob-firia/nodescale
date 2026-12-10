# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""The gateway's live node-CLI reads all answer over the mesh on a secure build.

A secure node answers over the mesh only the console lines that
shared/mesh_commands.py classes mesh-read. The gateway's governed live reads
send each verb in NODE_CLI_READ_VERBS bare, so each must be a mesh-read line,
or the read would be refused by every secure node.
"""

from __future__ import annotations

import importlib.util
from pathlib import Path

from src.core.observability.use_cases.diag_handlers import NODE_CLI_READ_VERBS

# tests/unit/core/observability/use_cases/ is six folders inside the gateway
# server, which sits in gateway/ at the framework's root.
SHARED = Path(__file__).resolve().parents[7] / "shared" / "mesh_commands.py"


def _mesh_commands():
    spec = importlib.util.spec_from_file_location("mesh_commands", SHARED)
    assert spec and spec.loader, SHARED
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_every_live_read_verb_is_mesh_read() -> None:
    mc = _mesh_commands()
    refused = sorted(v for v in NODE_CLI_READ_VERBS if not mc.allowed(v))
    assert not refused, f"secure nodes refuse these live reads over the mesh: {refused}"
