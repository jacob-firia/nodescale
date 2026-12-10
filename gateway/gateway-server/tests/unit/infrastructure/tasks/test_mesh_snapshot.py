# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""The mesh_stats envelope counts the nodes that are actually online.

`nodes_online` was computed as `not getattr(n, "offline", False)`, and
`TransportNodeProxy` carries no `offline` attribute — so the getattr default
answered every time and the count equalled `nodes_total` in every envelope this
gateway has ever published, including through an outage where nothing answered.

The channel goes to cloud once a minute and is one of the few fleet-level
signals available off-site, so "all nodes online" arriving during a stall is
worse than no signal at all.
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from src.infrastructure.tasks.mesh_telemetry import build_mesh_snapshot
from src.mesh.feature_data import ConnectionStatus


def _node(status: ConnectionStatus) -> SimpleNamespace:
    return SimpleNamespace(status=status)


def _report(mesh: str, registered: int = 0, online: int = 0, stall_cycles: int = 0) -> SimpleNamespace:
    return SimpleNamespace(mesh=mesh, registered=registered, online=online, stall_cycles=stall_cycles)


def _gateway(
    *statuses: ConnectionStatus, reports: list[SimpleNamespace] | None = None, **extra: object
) -> SimpleNamespace:
    """A gateway with these nodes and, by default, one sub-GHz mesh reporting nothing."""
    by_mesh = {r.mesh: r for r in (reports if reports is not None else [_report("subghz")])}
    return SimpleNamespace(
        registered_nodes={f"mac{i}": _node(s) for i, s in enumerate(statuses)},
        sweeps=dict.fromkeys(by_mesh),
        mesh_report=lambda mesh_id, _tx_wedged: by_mesh[mesh_id],
        **extra,
    )


class TestNodesOnline:
    def test_offline_nodes_are_not_counted_as_online(self) -> None:
        gateway = _gateway(ConnectionStatus.ONLINE, ConnectionStatus.OFFLINE, ConnectionStatus.ONLINE)

        snapshot = build_mesh_snapshot(gateway)

        assert snapshot is not None
        assert snapshot["nodes_total"] == 3
        assert snapshot["nodes_online"] == 2

    def test_a_total_outage_reports_zero_online(self) -> None:
        """Every node offline is zero online, not a missing snapshot."""
        gateway = _gateway(ConnectionStatus.OFFLINE, ConnectionStatus.OFFLINE)

        snapshot = build_mesh_snapshot(gateway)

        assert snapshot is not None
        assert snapshot["nodes_total"] == 2
        assert snapshot["nodes_online"] == 0

    def test_a_healthy_fleet_still_reports_everything_online(self) -> None:
        gateway = _gateway(ConnectionStatus.ONLINE, ConnectionStatus.ONLINE)

        snapshot = build_mesh_snapshot(gateway)

        assert snapshot is not None
        assert snapshot["nodes_online"] == snapshot["nodes_total"] == 2

    @pytest.mark.parametrize("status", [s for s in ConnectionStatus if s is not ConnectionStatus.ONLINE])
    def test_only_online_counts(self, status: ConnectionStatus) -> None:
        """Whatever other states exist, none of them is "online"."""
        snapshot = build_mesh_snapshot(_gateway(status))

        assert snapshot is not None
        assert snapshot["nodes_online"] == 0


class TestTheRestOfTheRollup:
    def test_each_mesh_carries_its_own_counts_and_stall(self) -> None:
        """A stalled Thread mesh is reported as that mesh's stall, beside a healthy Wi-SUN one."""
        gateway = _gateway(
            ConnectionStatus.ONLINE,
            reports=[_report("subghz", 40, 38), _report("2p4ghz", 3, 0, stall_cycles=7)],
            context_reset_count=4,
        )

        snapshot = build_mesh_snapshot(gateway)

        assert snapshot is not None
        assert snapshot["context_reset_count"] == 4
        assert snapshot["meshes"] == [
            {"mesh": "subghz", "nodes_total": 40, "nodes_online": 38, "consecutive_all_timeout_cycles": 0},
            {"mesh": "2p4ghz", "nodes_total": 3, "nodes_online": 0, "consecutive_all_timeout_cycles": 7},
        ]
        assert "consecutive_all_timeout_cycles" not in snapshot

    def test_a_reset_count_absent_on_the_gateway_defaults_to_zero(self) -> None:
        snapshot = build_mesh_snapshot(_gateway(ConnectionStatus.ONLINE))

        assert snapshot is not None
        assert snapshot["context_reset_count"] == 0


class TestNothingToReport:
    def test_no_gateway_yet_emits_nothing(self) -> None:
        assert build_mesh_snapshot(None) is None

    def test_a_broken_gateway_emits_nothing_rather_than_raising(self) -> None:
        """Telemetry must never take the server down; the tick is skipped."""

        class Exploding:
            @property
            def registered_nodes(self) -> dict:
                raise RuntimeError("registry is mid-swap")

        assert build_mesh_snapshot(Exploding()) is None

    def test_an_empty_fleet_reports_zeroes_rather_than_nothing(self) -> None:
        snapshot = build_mesh_snapshot(_gateway())

        assert snapshot == {
            "nodes_total": 0,
            "nodes_online": 0,
            "context_reset_count": 0,
            "meshes": [{"mesh": "subghz", "nodes_total": 0, "nodes_online": 0, "consecutive_all_timeout_cycles": 0}],
        }
