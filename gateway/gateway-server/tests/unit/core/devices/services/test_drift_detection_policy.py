# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Unit tests for drift_detection_policy.policy_for.

Verifies that DriftPolicy is assigned correctly for each (prop_name, PropAccess)
combination without any I/O, fixtures, or mocking.
"""

import pytest

from src.core.devices.use_cases.commands.commands_domain import ORCHESTRATION_OWNED
from src.core.devices.use_cases.services.drift_detection_policy import (
    DriftPolicy,
    policy_for,
)
from src.mesh.feature_encoder import PropAccess
from src.mesh.features_desc import NODE_SET


@pytest.mark.unit
class TestDriftDetectionPolicy:
    """policy_for maps (prop_name, access) → DriftPolicy correctly."""

    # ------------------------------------------------------------------
    # RW_NV (persistent) properties → AWAIT_ECHO
    # ------------------------------------------------------------------

    def test_rw_nv_returns_await_echo(self) -> None:
        """Standard RW_NV property gets AWAIT_ECHO drift policy."""
        assert policy_for(NODE_SET, "coprocAnt", PropAccess.RW_NV) == DriftPolicy.AWAIT_ECHO

    def test_rw_nv_arbitrary_name_returns_await_echo(self) -> None:
        """Any non-orchestration RW_NV prop name returns AWAIT_ECHO."""
        assert policy_for(NODE_SET, "someArbitraryRwNvProp", PropAccess.RW_NV) == DriftPolicy.AWAIT_ECHO

    # ------------------------------------------------------------------
    # RW (fire-and-forget) properties → SETTLE_ON_ACK
    # ------------------------------------------------------------------

    def test_rw_returns_settle_on_ack(self) -> None:
        """RW (non-persistent) property gets SETTLE_ON_ACK policy."""
        assert policy_for(NODE_SET, "alarmsAck", PropAccess.RW) == DriftPolicy.SETTLE_ON_ACK

    def test_rw_arbitrary_name_returns_settle_on_ack(self) -> None:
        """Any non-orchestration RW prop name returns SETTLE_ON_ACK."""
        assert policy_for(NODE_SET, "someRwProp", PropAccess.RW) == DriftPolicy.SETTLE_ON_ACK

    # ------------------------------------------------------------------
    # Read-only / unknown access → BYPASS
    # ------------------------------------------------------------------

    def test_read_only_returns_bypass(self) -> None:
        """READ-only property gets BYPASS (no writes should happen anyway)."""
        assert policy_for(NODE_SET, "uptime", PropAccess.READ) == DriftPolicy.BYPASS

    def test_write_only_returns_bypass(self) -> None:
        """WRITE-only access gets BYPASS (no standard writes from PSM)."""
        assert policy_for(NODE_SET, "writeProp", PropAccess.WRITE) == DriftPolicy.BYPASS

    # ------------------------------------------------------------------
    # Orchestration-owned names always BYPASS regardless of access
    # ------------------------------------------------------------------

    def test_fwMainSet_is_bypass_even_with_rw_nv(self) -> None:  # noqa: N802 - names the wire property fwMainSet
        """fwMainSet bypasses drift detection regardless of PropAccess."""
        assert policy_for(NODE_SET, "fwMainSet", PropAccess.RW_NV) == DriftPolicy.BYPASS

    def test_fwCoprocSet_is_bypass(self) -> None:  # noqa: N802 - names the wire property fwCoprocSet
        """fwCoprocSet bypasses drift detection."""
        assert policy_for(NODE_SET, "fwCoprocSet", PropAccess.RW_NV) == DriftPolicy.BYPASS

    def test_do_id_is_bypass(self) -> None:
        """do_id bypasses drift detection."""
        assert policy_for(NODE_SET, "do_id", PropAccess.RW_NV) == DriftPolicy.BYPASS

    def test_orchestration_owned_with_rw_is_still_bypass(self) -> None:
        """Orchestration-owned prop with RW access still gets BYPASS."""
        assert policy_for(NODE_SET, "fwMainSet", PropAccess.RW) == DriftPolicy.BYPASS

    def test_all_orchestration_owned_names_are_bypass(self) -> None:
        """Every orchestration-owned name returns BYPASS for any access mode."""
        for feature_set, name in ORCHESTRATION_OWNED:
            for access in (PropAccess.RW_NV, PropAccess.RW, PropAccess.READ):
                assert (
                    policy_for(feature_set, name, access) == DriftPolicy.BYPASS
                ), f"Expected BYPASS for orchestration-owned '{feature_set}.{name}' with access {access}"

    def test_app_set_is_bypass(self) -> None:
        """app.set (the application goal) is the rollout coordinator's."""
        assert policy_for("app", "set", PropAccess.RW_NV) == DriftPolicy.BYPASS

    def test_ownership_is_per_feature_set(self) -> None:
        """A property named like an owned one in another feature set is not owned."""
        assert policy_for("envsns", "set", PropAccess.RW_NV) == DriftPolicy.AWAIT_ECHO
        assert policy_for("app", "fwMainSet", PropAccess.RW_NV) == DriftPolicy.AWAIT_ECHO

    # ------------------------------------------------------------------
    # DriftPolicy enum values
    # ------------------------------------------------------------------

    def test_drift_policy_values_are_strings(self) -> None:
        """DriftPolicy values are stable string identifiers."""
        assert DriftPolicy.AWAIT_ECHO.value == "await_echo"
        assert DriftPolicy.SETTLE_ON_ACK.value == "settle_on_ack"
        assert DriftPolicy.BYPASS.value == "bypass"
