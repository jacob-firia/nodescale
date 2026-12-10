# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Post-ingest handler: a node application's refusal of a gateway write.

A node's application may judge a group of a set's properties before a
write to it takes effect (``nodescale.dm.validate``), a calibration say. A
refused write leaves the old values in place and is reported
in ``app.wrRefused`` (shared/features_core.py), one UINT32:

- bits 31 to 24: the set's key, read in the node's pack (``app.pack``);
- bits 23 to 16: the code. 1 to 239 are the application's own, 253 its check
  failed, 254 it did not answer, 255 no application;
- bits 15 to 0: a sequence that moves on with each refusal; 0 for none since
  the node started.

The node remembers a refusal with a code up to 253 and refuses the same value
again without moving the sequence, so the gateway tags the set's writes as
refused and stops re-sending that value until the operator changes it
(``PropertySyncManager.mark_app_refused``). 254 and 255 are not remembered:
the node asks the application again next time, so those values keep riding
the poll, tagged so the reason shows.

The node forgets its refusals when it restarts (its uptime or the sequence
goes back) and when its application starts again (a new version or hash, or
a failure the supervisor restarted it from), so the gateway forgets them too
and sends the values again. A restart the gateway cannot see (an application
restarted by hand, with no failure) leaves a value held that the node might
now take; asking for a different value, or a node restart, releases it.

What was last seen is per device, in this factory's closure; the first
sequence seen after a gateway restart is taken as a refusal like any other,
because the writes it tags are only those sent and not taken.
"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING

from src.mesh.features_desc import NODE_SET, get_registry

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping

    from src.core.devices.node_domain import NodeRegistry
    from src.core.devices.poll_result import PollResult
    from src.core.devices.ports import StorePort
    from src.core.devices.use_cases.property_sync_manager import CommandsManager

log = logging.getLogger(__name__)

# Codes the node does not remember: the application did not answer (254), or
# there is none (255). The node asks again on the next write of the value.
UNREMEMBERED_CODES = frozenset({254, 255})

# The sequence is the core's uint16, so after 65535 it reads 0, 1, ... again.
# A fall from near the top to near the bottom is that wrap, not a restart.
_SEQ_WRAP_FROM = 0xF000
_SEQ_WRAP_TO = 0x1000


def decode_wr_refused(value: int) -> tuple[int, int, int]:
    """``app.wrRefused`` as ``(set key, code, sequence)``."""
    return (value >> 24) & 0xFF, (value >> 16) & 0xFF, value & 0xFFFF


def _wrapped(previous: int, seq: int) -> bool:
    """The 16-bit sequence ran past 65535 and started again, rather than the node restarting."""
    return previous >= _SEQ_WRAP_FROM and seq < _SEQ_WRAP_TO


def make_app_write_refused_handler(  # noqa: C901
    commands_manager: CommandsManager,
    node_registry: NodeRegistry,
) -> Callable[[StorePort, PollResult], None]:
    """Return a handler that tags the writes a node's application refused."""
    last_seq: dict[str, int] = {}
    last_uptime: dict[str, int] = {}
    last_app: dict[str, tuple[object, ...]] = {}

    def node_app(device_id: str) -> dict[str, object]:
        node = node_registry.get(device_id)
        app = node.get_feature_data("app") if node is not None else None
        return app if isinstance(app, dict) else {}

    def started_again(device_id: str, raw: Mapping[str, object]) -> bool:
        """The node, or its application, started again since the last poll.

        Either way the node has forgotten its refusals: a restart clears them
        with the core, and a new or restarted application re-arms its checks
        without them ("a new application may accept what the last refused",
        data_model.c), and without moving the sequence. Uptime going back
        catches a restart even where the new sequence has caught up with the
        last one seen; the application's version, hash and failure count
        catch the application starting again.
        """
        again = False
        node_props = raw.get(NODE_SET)
        uptime = node_props.get("uptime") if isinstance(node_props, dict) else None
        if isinstance(uptime, int):
            previous = last_uptime.get(device_id)
            last_uptime[device_id] = uptime
            again = previous is not None and uptime < previous
        if isinstance(raw.get("app"), dict):
            app = node_app(device_id)
            identity = (app.get("cur"), app.get("hash"), app.get("crashCnt"))
            previous_identity = last_app.get(device_id)
            last_app[device_id] = identity
            again = again or (previous_identity is not None and identity != previous_identity)
        return again

    def handler(_store: StorePort, result: PollResult) -> None:
        raw = result.raw_data or {}
        sync_manager = commands_manager.get_existing_sync_manager(result.device_id)
        again = started_again(result.device_id, raw)

        app_report = raw.get("app")
        value = app_report.get("wrRefused") if isinstance(app_report, dict) else None
        set_key = code = seq = 0
        previous: int | None = None
        if isinstance(value, int):
            set_key, code, seq = decode_wr_refused(value)
            previous = last_seq.get(result.device_id)
            last_seq[result.device_id] = seq
            if previous is not None and seq < previous and not _wrapped(previous, seq):
                again = True

        if sync_manager is None:
            return
        if again:
            forgotten = sync_manager.forget_app_refusals()
            if forgotten:
                log.info(
                    "%s: application refusals forgotten (the node or its application started again), %d sent again",
                    result.device_id,
                    forgotten,
                )
        if not isinstance(value, int):
            return  # the sequence can only have moved in a poll that carried it
        if seq == previous and not again:
            return  # no new refusal (a restarted node can reach the same number anew)
        if seq == 0 and (previous is None or again):
            return  # none since the node started

        pack = node_app(result.device_id).get("pack")
        feature = get_registry().set_for_key(set_key, pack if isinstance(pack, str) else None)
        if feature is None:
            log.warning(
                "%s: the application refused a write to set key %d, which this gateway does not know (code %d)",
                result.device_id,
                set_key,
                code,
            )
            return
        held = code not in UNREMEMBERED_CODES
        tagged = sync_manager.mark_app_refused(feature.name, code, held=held)
        log.warning(
            "%s: the application refused a write to %s (code %d)%s: %s",
            result.device_id,
            feature.name,
            code,
            "" if held else ", asking again",
            ", ".join(sorted(tagged)) or "no pending write",
        )

    return handler
