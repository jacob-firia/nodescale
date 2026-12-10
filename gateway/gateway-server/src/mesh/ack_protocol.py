# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""The two halves of the diff-acknowledgement protocol.

Outbound, :func:`build_poll_args` assembles the argument list carrying the
acknowledgement; inbound, :func:`strip_report_seq` takes the sequence back out
of a decoded response before anything else sees it. Both are pure, so the wire
contract has one definition and is testable without a gateway.

Wire shape, with acknowledgement::

    ["get", [<desired>, <ondemand_targets>, <ack_seq>]]

Three elements, always, for every node. That rests on two asymmetries in how
the firmware reads the array:

* **Index 0 must be a map.** A ``null`` there fails the desired-properties
  decode and the whole request is rejected with 4.00. So the empty case is
  ``{}``, never ``None``.
* **Index 2 may be null, and null is its correct empty value.** It is read
  only as an acknowledgement sequence, where "no value" is a distinct and
  necessary state from any number. Sequence 0 is a live value that a freshly
  booted node genuinely reports, so 0 cannot double as "nothing acknowledged".

A decoder walks the arguments it knows and ignores the rest, so a node that
does not read the acknowledgement sequence accepts the third element too.
"""

from __future__ import annotations

from typing import Any

from src.mesh.features_desc import NODE_SET

__all__ = ["REPORT_SEQ_PROP", "build_poll_args", "strip_report_seq"]

REPORT_SEQ_PROP = "reportSeq"


def build_poll_args(
    desired: dict[int, Any] | None,
    ondemand_targets: dict[int, list[int]] | None,
    ack_seq: int | None,
) -> list[Any]:
    """Build the three-element argument list for a poll.

    Args:
        desired: Wire-encoded desired properties (int-keyed), or None/empty.
        ondemand_targets: Force-read targets as ``{feature_key: [prop_key, ...]}``,
            or None/empty.
        ack_seq: The reportSeq last successfully ingested from this node, or
            None when nothing has been ingested yet. Passed through unchanged;
            None encodes as CBOR null.

    Returns:
        ``[desired_or_empty_map, targets_or_empty_map, ack_seq_or_none]``.
        Always length 3 — callers must not trim it, and there is no shape in
        which fewer elements are correct.
    """
    return [desired or {}, ondemand_targets or {}, ack_seq]


def strip_report_seq(decoded: dict[str, Any]) -> tuple[dict[str, Any], int | None]:
    """Remove ``node.reportSeq`` from a decoded response, returning both parts.

    The sequence is transport bookkeeping, not device state. Every response
    carries one and it changes on every response by construction — that is what
    makes a node self-dirty so a lost report is noticed — so letting it reach
    the digital twin would turn every idle poll into a state change. Concretely
    that means a DeviceEvent per poll per node, for a value no operator will
    ever look at.

    Removing the key is not enough on its own. ``{"node": {}}`` is still a
    truthy dict, so a payload that contained nothing but the sequence would
    survive as a non-empty update and drive the same tick this function exists
    to prevent. So a feature map left empty by the pop is pruned, and a payload
    left with nothing at all comes back as ``{}`` — falsy, and handled by the
    caller as the no-data poll it actually is.

    Only an empty-by-pop map is pruned. A feature set the node genuinely
    reported as empty (which is meaningful: it says the device runs that
    feature) is left alone, because it was not this function that emptied it.

    Args:
        decoded: Name-keyed decoded response. Not mutated.

    Returns:
        ``(payload_without_seq, seq)``. ``seq`` is None when the response
        carried no sequence — either firmware without acknowledgement, or a response whose
        sequence failed to decode. A non-int value is treated as absent rather
        than passed through, so a garbled sequence can never be acknowledged.
    """
    node_props = decoded.get(NODE_SET)
    if not isinstance(node_props, dict) or REPORT_SEQ_PROP not in node_props:
        return decoded, None

    remaining_node_props = {k: v for k, v in node_props.items() if k != REPORT_SEQ_PROP}
    # Rebuilt in the original order — node keeps its position rather than
    # being dropped and re-appended.
    payload = {
        key: (remaining_node_props if key == NODE_SET else value)
        for key, value in decoded.items()
        if key != NODE_SET or remaining_node_props
    }

    seq = node_props[REPORT_SEQ_PROP]
    return payload, seq if isinstance(seq, int) and not isinstance(seq, bool) else None
