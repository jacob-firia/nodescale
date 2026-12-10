# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""The change key of a serialized state chain: its state, without its countdowns.

Every view-model cache publishes a model only when its change key differs from
the last one sent. A state chain carries per-second countdowns, so a key that
kept them would differ every second and push the whole model to every browser
for as long as a countdown ran; a key that dropped the chain would miss a
change that shows only in the chain.

The device cache and any pack cache that shows a chain key on this one
projection. Each once kept its own list of countdown fields, and a second copy
fell behind: it missed a countdown and republished every second while it ran.

The core lists the countdowns its own chain shapes carry. A pack whose chain
builders write other per-poll values into a link names them in
``PackRegistration.volatile_state_chain_fields``; ``create_app`` installs them
here (:data:`PACK_VOLATILE_STATE_CHAIN_FIELDS`), and the projection drops both.

Pure module: no imports beyond the standard library.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from collections.abc import Iterable

# Countdown / now_epoch-derived sub-fields dropped from INSIDE the state chain by
# semantic_state_chain (both camelCase model aliases and the snake keys used in
# the free-form StateLink.metadata dict). Everything NOT listed here, or by a
# composed pack, is semantic and participates in the emit diff.
#
# Audited against every per-second key the chain builders write: an operator
# move's "elapsed_sec", a timed hold's "timeout_remaining_sec", the top-level
# recovery_remaining_sec field, and the EtaSummary "timed_total_sec" bound.
# Deliberately KEPT (fixed → semantic): recovery_total_sec, timeout_total_sec,
# recovery_delay_sec (a fixed preview delay), and resolution_hint.at (a fixed
# deadline). Add any NEW per-second metadata key here, or in the pack that
# writes it — and never interpolate a per-second value into a KEPT string field
# (reason / label / resolution_hint.text): the keyname drop can't catch that, so
# the chain builders keep live counters in metadata only (e.g. a move's builder
# holds elapsed in metadata.elapsed_sec, not in reason). Dropping a field from
# the diff does not drop it from the wire: the strip runs on a serialized copy
# inside the change key, so metadata stays available to consumers.
VOLATILE_STATE_CHAIN_FIELDS = frozenset(
    {
        "recovery_remaining_sec",  # StateLink top-level countdown until a layer releases
        "recoveryRemainingSec",
        "timeout_remaining_sec",  # a timed hold's countdown — StateLink.metadata
        "timeoutRemainingSec",
        "timed_total_sec",  # EtaSummary bounding timer — ticks every second
        "timedTotalSec",
        "elapsed_sec",  # an operator move's elapsed time — StateLink.metadata
        "elapsedSec",
        "now_epoch",  # defensive: any now_epoch-derived stamp
        "nowEpoch",
    }
)


class PackVolatileStateChainFields:
    """The per-poll chain fields the composed packs name, installed once per composed app."""

    def __init__(self) -> None:
        self._names: frozenset[str] = frozenset()

    def install(self, names: Iterable[str]) -> None:
        """Make these the packs' volatile chain fields, replacing any installed before."""
        self._names = frozenset(names)

    def reset(self) -> None:
        self.install(())

    def names(self) -> frozenset[str]:
        """Every field the projection drops: the core's, and the composed packs'."""
        return VOLATILE_STATE_CHAIN_FIELDS | self._names


#: The volatile chain fields of the product the process composed.
PACK_VOLATILE_STATE_CHAIN_FIELDS = PackVolatileStateChainFields()


def semantic_state_chain(chain: Any) -> Any:
    """Project a serialized state-chain to its semantic identity.

    Recursively drops every name in VOLATILE_STATE_CHAIN_FIELDS, and every one a
    composed pack names, at every nesting level (top-level, eta_summary, each
    link, and inside each link's free-form metadata) while keeping everything
    that encodes *what state the device or fleet is in*
    (state/layer/cause/label/target, recovery_total_sec, resolution_hint.at).

    Returns the input unchanged when it is None or a scalar, so a malformed or
    absent chain degrades to "treated as semantic" (an extra emit at worst, never
    a crash). Does not mutate the input.
    """
    return _project(chain, PACK_VOLATILE_STATE_CHAIN_FIELDS.names())


def _project(chain: Any, volatile: frozenset[str]) -> Any:
    if isinstance(chain, dict):
        return {key: _project(value, volatile) for key, value in chain.items() if key not in volatile}
    if isinstance(chain, list):
        return [_project(item, volatile) for item in chain]
    return chain
