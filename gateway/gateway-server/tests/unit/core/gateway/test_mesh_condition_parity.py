# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""The mesh verdict has one rule, written twice — this test keeps them one.

``build_mesh_health`` grades the mesh on the gateway. The TypeScript package
``gateway/mesh-condition`` grades it everywhere else (the gateway dashboard's
dot and bars, the cloud's chip and chart) and mirrors ``build_mesh_health``
for the cloud's copy of the verdict. Both read the same two files:

* ``mesh-condition.json`` — the cut-offs. Python keeps its own constants (the
  gateway image does not ship the package), so they are compared here.
* ``scenarios.json`` — inputs with the verdict and the exact sentences the
  gateway produces for them. This test runs every scenario through the real
  ``build_mesh_health``; the package's vitest runs the same file through
  ``deriveMeshVerdict``. A change to either implementation that the other does
  not make fails one of the two.

The ``expected`` blocks are generated from Python, never typed by hand:

    UPDATE_SNAPSHOTS=1 uv run pytest tests/unit/core/gateway/test_mesh_condition_parity.py
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, get_args

import pytest

from src.core.gateway.rules.build_mesh_health import (
    REACHABLE_GREEN_ABOVE_PCT,
    REACHABLE_YELLOW_ABOVE_PCT,
    RESET_COUNT_UNSTABLE,
    build_mesh_health,
)
from src.core.gateway.use_cases.schemas.gateway_schemas import CoapContextStatus
from tests.snapshots._helpers import should_update


def _package_src() -> Path:
    """``gateway/mesh-condition/src``, found by walking up from this file so
    the test does not depend on where pytest was started."""
    for parent in Path(__file__).resolve().parents:
        candidate = parent / "mesh-condition" / "src"
        if (candidate / "mesh-condition.json").is_file():
            return candidate
    raise FileNotFoundError("gateway/mesh-condition/src not found above " + str(Path(__file__)))


PACKAGE_SRC = _package_src()
CUT_OFFS: dict[str, Any] = json.loads((PACKAGE_SRC / "mesh-condition.json").read_text(encoding="utf-8"))
SCENARIOS_PATH = PACKAGE_SRC / "scenarios.json"
SCENARIOS: list[dict[str, Any]] = json.loads(SCENARIOS_PATH.read_text(encoding="utf-8"))

# Every trigger the schema accepts, plus None (no reset recorded yet).
_TRIGGER_ANNOTATION = CoapContextStatus.model_fields["last_reset_trigger"].annotation
_KNOWN_TRIGGERS: set[str | None] = {
    None,
    *get_args(next(arg for arg in get_args(_TRIGGER_ANNOTATION) if arg is not type(None))),
}

# The CoAP inputs a gateway with no CoAP context is equivalent to.
_NO_CONTEXT_EQUIVALENT = {
    "reset_in_progress": False,
    "reset_count_24h": 0,
    "reset_downtime_ms_24h": 0,
    "last_reset_trigger": None,
}


def _coap_context(inputs: dict[str, Any]) -> CoapContextStatus:
    """A CoAP context carrying the scenario's reset state.

    Only the four wire fields reach the verdict. The rest feed the itemised
    issues, which the package does not port, so they hold quiet defaults.

    A trigger outside the schema's list is built without validation. The
    cloud can receive one from a gateway newer than its own copy of the
    wording, and both rules must fall back to the "unrecorded reason" copy
    for it; ``build_mesh_health`` does, so the scenario pins that fallback.
    """
    fields: dict[str, Any] = {
        "reset_count": inputs["reset_count_24h"],
        "reset_count24h": inputs["reset_count_24h"],
        "last_reset_at": None,
        "last_reset_trigger": inputs["last_reset_trigger"],
        "reset_in_progress": inputs["reset_in_progress"],
        "fget_payload_monitor": None,
        "reset_downtime_ms24h": inputs["reset_downtime_ms_24h"],
    }
    if fields["last_reset_trigger"] not in _KNOWN_TRIGGERS:
        return CoapContextStatus.model_construct(**fields)
    return CoapContextStatus(**fields)


def _verdict(inputs: dict[str, Any], coap_context: CoapContextStatus | None) -> dict[str, Any]:
    summary = build_mesh_health(
        online_node_count=inputs["online"],
        registered_node_count=inputs["registered"],
        expected_down_count=inputs["expected_down"],
        poll_success_rate_pct=inputs["poll_success_pct"],
        poller_health=inputs["poller_health"],
        no_route_to_mesh=inputs["no_route_to_mesh"],
        tx_wedge_active=inputs["tx_wedge_active"],
        coap_context=coap_context,
    )
    return {
        "verdict": summary.verdict,
        "headline": summary.headline,
        "detail": summary.detail,
        "action": summary.action,
    }


def test_python_constants_match_the_package_cut_offs() -> None:
    assert CUT_OFFS["healthyAboveShare"] * 100 == REACHABLE_GREEN_ABOVE_PCT
    assert CUT_OFFS["fairAboveShare"] * 100 == REACHABLE_YELLOW_ABOVE_PCT
    assert CUT_OFFS["resetsUnstable24h"] == RESET_COUNT_UNSTABLE


def test_scenario_names_are_unique() -> None:
    names = [s["name"] for s in SCENARIOS]
    assert len(names) == len(set(names))


def test_regenerate_expected_from_python() -> None:
    """Rewrites every ``expected`` block from ``build_mesh_health`` when
    UPDATE_SNAPSHOTS=1; a no-op otherwise."""
    if not should_update():
        pytest.skip("set UPDATE_SNAPSHOTS=1 to regenerate scenarios.json")
    for scenario in SCENARIOS:
        scenario["expected"] = _verdict(scenario["inputs"], _coap_context(scenario["inputs"]))
    SCENARIOS_PATH.write_text(json.dumps(SCENARIOS, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


@pytest.mark.parametrize("scenario", SCENARIOS, ids=[s["name"] for s in SCENARIOS])
def test_build_mesh_health_produces_the_scenario(scenario: dict[str, Any]) -> None:
    assert _verdict(scenario["inputs"], _coap_context(scenario["inputs"])) == scenario["expected"], (
        "build_mesh_health disagrees with scenarios.json. If the change is intended, regenerate "
        "with UPDATE_SNAPSHOTS=1 uv run pytest tests/unit/core/gateway/test_mesh_condition_parity.py "
        "and make deriveMeshVerdict in gateway/mesh-condition agree."
    )


@pytest.mark.parametrize(
    "scenario",
    [s for s in SCENARIOS if all(s["inputs"][k] == v for k, v in _NO_CONTEXT_EQUIVALENT.items())],
    ids=lambda s: s["name"],
)
def test_no_coap_context_reads_as_the_quiet_defaults(scenario: dict[str, Any]) -> None:
    """The package has no "no context" input; it documents that a missing CoAP
    context means these four defaults. Hold Python to the same equivalence."""
    assert _verdict(scenario["inputs"], None) == scenario["expected"]
