# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Multicast FOTA composition: the campaign service, wired from the composition root."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from src.core.mfota.use_cases.campaign_service import MfotaCampaignService
from src.core.mfota.use_cases.update_service import ApplyPacing, MulticastUpdateService

if TYPE_CHECKING:
    from collections.abc import Callable

    from src.core.mfota.ports import (
        CampaignRepoPort,
        ImageLibraryPort,
        LinkHealthPort,
        MfotaTransportPort,
        RolloutMembershipPort,
        UpdateRepoPort,
    )
    from src.core.mfota.rules.eligibility import ReceiverRoles
    from src.core.mfota.rules.pacing import MeshPacing
    from src.core.shared.ports import TaskSpawnerPort


def build_mfota(
    *,
    repo: CampaignRepoPort,
    transport: MfotaTransportPort,
    images: ImageLibraryPort,
    rollouts: RolloutMembershipPort,
    link_health: LinkHealthPort,
    spawner: TaskSpawnerPort,
    store: Any,
    node_registry: Any,
    mesh_service: Any,
    receiver_roles: ReceiverRoles,
    pacing: Callable[[str], MeshPacing] | None = None,
    signs_bundles: Callable[[], bool] | None = None,
) -> MfotaCampaignService:
    """Construct the campaign service and restore the latest campaign (paused if it was running).

    ``pacing`` gives a mesh technology's rate and fragment as the firmware
    settings set them; without it a campaign sends at the defaults. ``signs_bundles``
    says whether the gateway holds a site key; with one, a bundle goes out only in its
    signed form.
    """
    service = MfotaCampaignService(
        repo=repo,
        transport=transport,
        images=images,
        rollouts=rollouts,
        link_health=link_health,
        spawner=spawner,
        store=store,
        node_registry=node_registry,
        mesh_service=mesh_service,
        receiver_roles=receiver_roles,
        **({"pacing": pacing} if pacing is not None else {}),
        **({"signs_bundles": signs_bundles} if signs_bundles is not None else {}),
    )
    service.start()
    return service


def build_mfota_update(
    *,
    repo: UpdateRepoPort,
    campaigns: MfotaCampaignService,
    rollouts: RolloutMembershipPort,
    spawner: TaskSpawnerPort,
    store: Any,
    node_registry: Any,
    mesh_service: Any,
    receiver_roles: ReceiverRoles,
    apply_pacing: Callable[[], ApplyPacing] | None = None,
) -> MulticastUpdateService:
    """Construct the multicast update service over the campaign service, and restore the
    latest update (paused if it was running, holding the sender if it is not over)."""
    service = MulticastUpdateService(
        repo=repo,
        campaigns=campaigns,
        rollouts=rollouts,
        spawner=spawner,
        store=store,
        node_registry=node_registry,
        mesh_service=mesh_service,
        receiver_roles=receiver_roles,
        **({"apply_pacing": apply_pacing} if apply_pacing is not None else {}),
    )
    service.start()
    return service
