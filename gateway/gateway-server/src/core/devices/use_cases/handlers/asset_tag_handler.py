# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Handler: ingest TAGCTL sighting reports into the AssetTagRegistry.

Triggered for every poll response. If the responding device exposes the
``tagctl`` feature set, the parallel ``tag_mac`` / ``tag_rssi`` arrays are
folded into the registry's per-MAC AssetTag records. Devices without
``tagctl`` (devices that do not scan for tags) fall through silently.

Reads accumulated feature data from the NodeRegistry aggregate rather than
``PollResult.raw_data`` (which is only the differential), matching the
pattern established by ``temp_trends_handler``.

When a ``TagIdentifyOrchestrator`` is provided, ``reconcile()`` is called
immediately after ingest so identify-LED state tracks tag proximity with
sub-second latency (eager triggering, no periodic sweep).

The handler runs ahead of the packs' ingestion handlers
(``PackServices.ingestion_handlers``), so a pack that acts on the tags near a
device reads this poll's sightings.

When ``tag_demo_sightings`` is provided (TAG_DEMO_MODE on), simulated
sightings for the polled device are merged into the tagctl payload *before*
``AssetTagRegistry.ingest`` so they flow through identically to real tags.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from src.core.shared.clock import now

if TYPE_CHECKING:
    from collections.abc import Callable

    from src.core.asset_tags.use_cases.asset_tag import AssetTagRegistry
    from src.core.asset_tags.use_cases.services.tag_demo_sightings import TagDemoSightings
    from src.core.asset_tags.use_cases.services.tag_identify_orchestrator import TagIdentifyOrchestrator
    from src.core.devices.node_domain import NodeRegistry
    from src.core.devices.poll_result import PollResult
    from src.core.devices.ports import StorePort


def make_asset_tag_handler(
    registry: AssetTagRegistry,
    node_registry: NodeRegistry,
    tag_identify_orchestrator: TagIdentifyOrchestrator | None = None,
    tag_demo_sightings: TagDemoSightings | None = None,
) -> Callable[[StorePort, PollResult], None]:
    """Return a handler that ingests TAGCTL data into the asset-tag registry.

    If ``tag_identify_orchestrator`` is provided, its ``reconcile()`` method is
    invoked after each successful ingest so identify-LED assignments react
    immediately to RSSI changes. The orchestrator is itself a no-op when
    disabled by config, so passing one in is always safe.

    If ``tag_demo_sightings`` is provided, its ``merge_into`` is called before
    ingest to inject any active simulated sightings for this device into the
    tagctl payload. The merge is wrapped in TagDemoSightings and is safe to
    call even with an empty store.
    """

    def handler(_store: StorePort, result: PollResult) -> None:
        if not result.raw_data:
            return

        node = node_registry.get(result.device_id)
        if node is None:
            return

        tagctl = node.get_feature_data("tagctl")
        if tagctl is None:
            return

        # Merge simulated sightings when TAG_DEMO_MODE is on.
        if tag_demo_sightings is not None:
            tagctl = tag_demo_sightings.merge_into(result.device_id, tagctl)

        registry.ingest(result.device_id, tagctl, now())

        if tag_identify_orchestrator is not None:
            tag_identify_orchestrator.reconcile()

    return handler
