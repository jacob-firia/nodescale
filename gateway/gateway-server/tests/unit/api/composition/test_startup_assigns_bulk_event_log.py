# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""The lifespan publishes the bulk event log and the command services on ``app.state``.

The routers and the bulk-job orchestrators read them there by name. Read
statically from the lifespan's source, as ``test_diag_deps`` reads the
diagnostic names: booting the app to check would need the whole
composition root.
"""

from __future__ import annotations

import ast
import inspect

import src.app as app_module


def _published() -> set[str]:
    names: set[str] = set()
    for node in ast.walk(ast.parse(inspect.getsource(app_module.lifespan))):
        if isinstance(node, ast.Assign):
            for target in node.targets:
                if (
                    isinstance(target, ast.Attribute)
                    and isinstance(target.value, ast.Attribute)
                    and target.value.attr == "state"
                    and isinstance(target.value.value, ast.Name)
                    and target.value.value.id == "app"
                ):
                    names.add(target.attr)
    return names


def test_the_lifespan_publishes_the_bulk_event_log_and_the_command_services() -> None:
    assert {"bulk_event_log", "command_service", "command_status_port", "command_ring"} <= _published()
