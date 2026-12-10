# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""The sync-state vocabulary has exactly two authoritative definitions.

``commands_domain.SyncStatus`` is the PropertySyncManager's working enum;
``enums.SyncStatusEnum`` is the API-facing (Pydantic / OpenAPI) mirror the
frontend's generated client is built from. Everything else — presenters,
allowlists, tests — must derive from one of these two, never restate the
member list: a restated mirror falls behind the enum, and a stale allowlist
renders the states it lacks as "untracked".

Two gates below, and it is worth saying why they are shaped the way they are.
(A pack that restates part of the vocabulary checks that restatement against
``SyncStatusEnum`` in its own tests.)

The members are ``synced / pending / sent / error / offline``,
all of them ordinary English that this codebase uses for unrelated things: node
status is "offline", a diag handler returns ``{"error": ...}``, a state chain has
its own PENDING. A grep over those names finds four files that are not restating
anything, and would keep finding more. So the grep is aimed only at names that
are not states (``awaiting_verify``, ``out_of_sync``, ``drift_detected``), where
it discriminates, and the live vocabulary is checked by
comparing each deliberate restatement against the enum directly — a real
assertion instead of a heuristic that has to be re-tuned every time a member
name becomes a common word.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from src.core.devices.enums import SyncStatusEnum
from src.core.devices.use_cases.commands.commands_domain import SyncStatus

SRC_ROOT = Path(__file__).resolve().parents[4] / "src"

# The two files allowed to spell out the member list.
AUTHORITATIVE_FILES = {
    SRC_ROOT / "core" / "devices" / "enums.py",
    SRC_ROOT / "core" / "devices" / "use_cases" / "commands" / "commands_domain.py",
}

# Names that are not sync states. None may appear as a literal: each names a
# step of a retry ladder the gateway does not run, so a file spelling one is
# either dead code or a consumer out of step with the enum.
_RETIRED = ("awaiting_verify", "out_of_sync", "drift_detected")


@pytest.mark.unit
def test_the_two_authoritative_enums_agree() -> None:
    assert {m.value for m in SyncStatus} == {m.value for m in SyncStatusEnum}


@pytest.mark.unit
def test_mesh_feature_data_does_not_restate_sync_status() -> None:
    import src.mesh.feature_data as feature_data

    assert not hasattr(feature_data, "SyncStatus"), (
        "mesh/feature_data.py grew a SyncStatus again — import the enum from "
        "commands_domain (manager) or enums (API) instead of restating it."
    )


@pytest.mark.unit
def test_no_source_file_names_a_retired_sync_state() -> None:
    """A single hit is enough here — unlike the live values, these words have
    no innocent use in this codebase."""
    offenders: list[str] = []
    pattern = re.compile(r"[\"'](" + "|".join(_RETIRED) + r")[\"']")
    for path in SRC_ROOT.rglob("*.py"):
        text = path.read_text(encoding="utf-8", errors="ignore")
        hits = set(pattern.findall(text))
        if hits:
            offenders.append(f"{path.relative_to(SRC_ROOT)}: {sorted(hits)}")
    assert not offenders, (
        "retired sync states named as literals — the verify window, the retry "
        "ladder and the drift verdict no longer exist:\n  " + "\n  ".join(offenders)
    )
