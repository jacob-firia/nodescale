# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""What a node's self-recovery report means for a rollout (the self-applied target).

A node commits a new core and puts it on trial: the core must hear the radio
chip on the coprocessor link and have the gateway acknowledge its registration. One that
does not, within its boots or its time, makes the node fetch the core it
replaced from the gateway and reinstall it. The node reports what happened on
that target's state and error properties:

- ``ERROR``/``REVERTED``: the previous core runs again. The target failed and
  must not be sent again: the node refuses the goal while it names that
  version, and a new attempt would fail the same way. The gateway fails it
  ``non_retryable`` with "reverted by the node".
- ``ERROR``/``REVERT_PENDING``: the node still runs the new core and its fetches
  of the previous one keep failing. The node needs nothing from the rollout but
  the previous image to stay served, so the target is held: no commit, no
  completion on the version match, until it reports something else.
"""

from __future__ import annotations

from enum import Enum

from src.core.firmware.constants import FwOtaError, FwOtaState
from src.core.firmware.rules.image_targets import IMAGE_TARGETS


class SelfRecovery(Enum):
    """A node's self-recovery state, as its report says."""

    REVERTED = "reverted"
    AWAITING_PREVIOUS = "awaiting_previous"


def self_recovery_of(processor: str, reported_state: int | None, raw_error: int | None) -> SelfRecovery | None:
    """The self-recovery state a report of the self-applied target shows, or None."""
    if not IMAGE_TARGETS.applies_self(processor) or reported_state != FwOtaState.ERROR or raw_error is None:
        return None
    if raw_error == FwOtaError.REVERTED:
        return SelfRecovery.REVERTED
    if raw_error == FwOtaError.REVERT_PENDING:
        return SelfRecovery.AWAITING_PREVIOUS
    return None


def _label(processor: str) -> str:
    target = IMAGE_TARGETS.get(processor)
    return target.label if target is not None else processor


def reverted_message(processor: str, target_version: str, current_version: object) -> str:
    """The failure's message: which core the node refused, which it runs."""
    return (
        f"{_label(processor)} reverted by the node: v{target_version} never confirmed (coprocessor link and registration), "
        f"so the node reinstalled v{current_version}"
    )


def awaiting_message(processor: str, target_version: str) -> str:
    """The held target's message."""
    return (
        f"{_label(processor)} v{target_version} never confirmed; the node is fetching its previous core back "
        "(the previous image must stay on the gateway)"
    )
