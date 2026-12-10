# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Serialising the mesh trend response.

This exists because the first version of the route used ``vars()`` on the core
trend types, which are slotted dataclasses and have no ``__dict__`` — a 500 on
every request that only the sixty-second e2e caught. The conversion from core
dataclass to wire schema is the one piece of this endpoint the unit tests were
stepping over, so it gets its own cheap test here.
"""

from __future__ import annotations

from dataclasses import asdict
from datetime import UTC, datetime, timedelta

import pytest

from src.api.schemas.observability.observability_schemas import (
    MeshTrendGapSchema,
    MeshTrendNodeRowSchema,
    MeshTrendPointSchema,
    MeshTrendsResponse,
)
from src.core.observability.use_cases.mesh_trends import (
    MeshTrendGap,
    MeshTrendNodeRow,
    MeshTrendPoint,
    MeshTrends,
)

pytestmark = pytest.mark.unit

NOON = datetime(2026, 8, 14, 12, 0, tzinfo=UTC)


def _response(trends: MeshTrends, mesh: str = "subghz") -> MeshTrendsResponse:
    """The exact conversion the route performs."""
    return MeshTrendsResponse(
        mesh=mesh,
        range=trends.range_key,
        resolution=trends.resolution,
        resolution_note=trends.resolution_note,
        since=trends.since,
        points=[MeshTrendPointSchema(**asdict(p)) for p in trends.points],
        nodes=[MeshTrendNodeRowSchema(**asdict(n)) for n in trends.nodes],
        gaps=[MeshTrendGapSchema(**asdict(g)) for g in trends.gaps],
    )


def _trends() -> MeshTrends:
    return MeshTrends(
        range_key="24h",
        resolution="rollup",
        resolution_note="Ten-minute averages.",
        since=NOON - timedelta(hours=24),
        points=[MeshTrendPoint(ts=NOON, success_pct=97.5, latency_p50_ms=120.0, nodes_answering=3)],
        nodes=[MeshTrendNodeRow(node_id="N-1", range_polls=40, range_success_pct=97.5)],
        gaps=[MeshTrendGap(start=NOON, end=NOON + timedelta(hours=1))],
    )


class TestSerialisation:
    def test_every_core_type_converts(self) -> None:
        """Slotted dataclasses have no __dict__; this is the assertion that
        would have caught the 500."""
        response = _response(_trends())

        assert len(response.points) == 1
        assert len(response.nodes) == 1
        assert len(response.gaps) == 1

    def test_an_empty_answer_serialises(self) -> None:
        response = _response(MeshTrends(range_key="3h", resolution="fine", resolution_note="note.", since=NOON))

        assert response.points == []

    def test_the_response_names_the_mesh_it_is_of(self) -> None:
        """Each mesh's trends are drawn by themselves; the answer says whose they are."""
        assert _response(_trends(), mesh="2p4ghz").model_dump(by_alias=True)["mesh"] == "2p4ghz"

    def test_the_page_gets_camel_case_keys(self) -> None:
        dumped = _response(_trends()).model_dump(by_alias=True)

        assert "resolutionNote" in dumped
        assert dumped["points"][0]["successPct"] == 97.5
        assert dumped["nodes"][0]["nodeId"] == "N-1"

    def test_nulls_stay_null_rather_than_becoming_zero(self) -> None:
        """A chart that renders "not measured" as zero turns a quiet minute
        into an outage."""
        trends = MeshTrends(
            range_key="3h",
            resolution="fine",
            resolution_note="note.",
            since=NOON,
            points=[MeshTrendPoint(ts=NOON)],
        )

        dumped = _response(trends).model_dump(by_alias=True)

        assert dumped["points"][0]["successPct"] is None
        assert dumped["points"][0]["cycleSeconds"] is None

    def test_the_resolution_travels_with_the_numbers(self) -> None:
        dumped = _response(_trends()).model_dump(by_alias=True)

        assert dumped["resolution"] == "rollup"
        assert dumped["range"] == "24h"
