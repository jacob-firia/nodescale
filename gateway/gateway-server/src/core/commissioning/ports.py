# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Port interfaces for the commissioning bounded context.

RolloutMembershipPort — scrubbing a deleted node from active rollouts.
"""

from __future__ import annotations

from typing import Protocol, runtime_checkable


@runtime_checkable
class RolloutMembershipPort(Protocol):
    """Port for scrubbing a deleted node from active firmware rollouts.

    Declared here so core/commissioning imports neither core/firmware nor
    src/infrastructure.
    The infra adapter (FirmwareRolloutRepository) satisfies this port
    structurally at composition time.
    """

    def remove_node_from_active_rollouts(self, node_id: str) -> None:
        """Remove *node_id* from the ``node_ids`` list of every rollout
        whose status is ``pending``, ``active``, or ``paused``.

        Terminal rollouts (``completed``, ``failed``, ``cancelled``) are not
        modified — they are an immutable record of what shipped.

        Idempotent: no-op when *node_id* is absent from all active rollouts.
        """
        ...
