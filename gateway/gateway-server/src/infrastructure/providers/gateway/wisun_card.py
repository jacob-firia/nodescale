# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""The Wi-SUN card's wiring: its fact sources, size change, network rename and switch.

The card edits wsbrd.conf, so it exists only where that file configures the
mesh: a single-radio gateway without radio files whose mesh runs wsbrd, or, with
dev endpoints, a mock Wi-SUN mesh, where ``FakeWsbrdRadio`` plays wsbrd. On a
two-radio gateway with radio files the radio file owns the Wi-SUN name and size,
and wsbrd's start overrides would undo an edit to wsbrd.conf. Where the card
does not exist ``build_wisun_card`` returns None and its routes answer as not
initialized.

Every service here drives the same radio the card reads (the docker-socket
proxy, or the mock-mode fake), writes wsbrd.conf and its backups into the
folders the device compose file mounts, and takes the process's one wsbrd gate.
The composition root builds the card once, hands its rename to the command
service (a rename runs as a NETWORK_RENAME command), and calls ``start``.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from src.infrastructure.errors.error_reporting import ErrorStoreReporter

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable, Sequence

    from src.core.gateway.ports import WsbrdRadioControlPort
    from src.core.gateway.use_cases.queries.get_wisun_network import WisunNetworkSources
    from src.core.gateway.use_cases.services.network_rename import NetworkRename
    from src.core.gateway.use_cases.services.network_switch import NetworkSwitch
    from src.core.gateway.use_cases.services.wisun_operations import WisunOperations
    from src.core.gateway.use_cases.services.wsbrd_gate import WsbrdGate
    from src.mesh.border_router.radios import Mesh

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class WisunCard:
    """The Wi-SUN card's services, built over one radio and one wsbrd gate.

    Attributes:
        sources: What the card reads: wsbrd.conf, br-info, the container and
            the running name and size.
        fake_radio: In mock mode, the ``FakeWsbrdRadio`` that plays wsbrd, which
            the dev endpoints drive; else None.
        operations: The size change, radio start and radio restart runner.
        rename: The network rename: it sends nodes the new name, then waits
            for the switch.
        switch: The switch of the mesh radio to a rename's new name.
    """

    sources: WisunNetworkSources
    fake_radio: WsbrdRadioControlPort | None
    operations: WisunOperations
    rename: NetworkRename
    switch: NetworkSwitch

    async def start(self, register: Callable[[str, Callable[[], Awaitable[None]]], None]) -> None:
        """Carry on with what the last run left, and register each service's stop with ``register``.

        A rename that was running when gateway-server stopped carries on,
        taking the wsbrd gate again before anything else can; its own stop
        leaves the record as things stand, so the next start resumes it. A
        switch cut off by the last shutdown left its journal, and its rename
        switching and holding the gate: it is ended, saying so.
        """
        try:
            await self.rename.restore()
        except Exception:
            log.exception("The network rename's record could not be restored")
        register("network-rename", self.rename.stop)
        # Cancels a running change at shutdown; the job releases the gate.
        register("wisun-operations", self.operations.stop)
        try:
            await self.switch.resolve_interrupted()
        except Exception:
            log.exception("An interrupted network switch could not be resolved")


def build_wisun_card(
    *,
    settings: Any,
    meshes: Sequence[Mesh],
    gate: WsbrdGate,
    mesh_service: Any,
    store: Any,
    node_registry: Any,
    error_store: Any,
) -> WisunCard | None:
    """Build the Wi-SUN card where it runs (see the module docstring), else None.

    On a gateway the running name and size come from the wsbrd adapter's own
    reader of them (``BorderRouterAdapter.running_values``). The rename
    renames only the Wi-SUN mesh's nodes.
    """
    wsbrd_mesh = next((m for m in meshes if m.adapter.running_values is not None), None)
    runs = not settings.RADIO_DIR and (
        wsbrd_mesh is not None or (settings.DEV_ENABLE_DEV_ENDPOINTS and any(m.technology == "wisun" for m in meshes))
    )
    if not runs:
        return None
    sources, radio = _build_sources(settings, wsbrd_mesh.adapter.running_values if wsbrd_mesh else None)
    reporter = ErrorStoreReporter(error_store)
    rename = _build_rename(
        settings,
        sources,
        gate,
        mesh_service,
        store,
        node_registry,
        reporter,
        mesh_id=next((m.id for m in meshes if m.technology == "wisun"), None),
    )
    operations = _build_operations(settings, sources, radio, gate, reporter)
    switch = _build_switch(settings, sources, radio, gate, rename, operations, reporter)
    rename.attach_switch(switch)
    fake_radio = radio if settings.DEV_ENABLE_DEV_ENDPOINTS else None
    return WisunCard(sources=sources, fake_radio=fake_radio, operations=operations, rename=rename, switch=switch)


def _build_sources(settings: Any, read_running: Any) -> tuple[WisunNetworkSources, WsbrdRadioControlPort]:
    """The card's fact sources, and the radio they read, which the card's operations drive.

    wsbrd.conf and br-info come from the folders the device compose file
    mounts. On a gateway the container state comes through the docker-socket
    proxy and the running name and size from wsbrd's D-Bus, through
    ``read_running``. With dev endpoints enabled there is neither, so one
    ``FakeWsbrdRadio`` plays both, started on the config the way wsbrd starts,
    and is returned as well for ``POST /api/v1/dev/wsbrd`` to drive.
    """
    from src.core.gateway.use_cases.queries.get_wisun_network import WisunNetworkSources
    from src.infrastructure.providers.gateway.wsbrd_files import WsbrdFileReader

    files = WsbrdFileReader(settings.WSBRD_CONFIG_DIR, settings.WSBRD_STORAGE_DIR)
    if settings.DEV_ENABLE_DEV_ENDPOINTS:
        from src.infrastructure.rcp.fake_wsbrd_radio import FakeWsbrdRadio

        fake = FakeWsbrdRadio(files, settings.WSBRD_STORAGE_DIR)
        fake.start_from_config()
        return WisunNetworkSources(files=files, radio=fake, read_running=fake.read_running), fake

    from src.infrastructure.rcp.docker_wsbrd_radio import DockerWsbrdRadio

    radio = DockerWsbrdRadio()
    return WisunNetworkSources(files=files, radio=radio, read_running=read_running), radio


def _build_operations(
    settings: Any,
    sources: WisunNetworkSources,
    radio: WsbrdRadioControlPort,
    gate: WsbrdGate,
    reporter: ErrorStoreReporter,
) -> WisunOperations:
    """The card's size change, radio start and radio restart runner."""
    from src.core.gateway.use_cases.services.wisun_operations import WisunOperations
    from src.infrastructure.providers.gateway.wsbrd_config_writer import WsbrdConfigWriter
    from src.infrastructure.tasks.supervised_task import SupervisedTaskSpawner

    return WisunOperations(
        gate=gate,
        files=sources.files,
        writer=WsbrdConfigWriter(settings.WSBRD_CONFIG_DIR, settings.WSBRD_BACKUP_DIR),
        radio=radio,
        read_running=sources.read_running,
        spawner=SupervisedTaskSpawner(component="wisun"),
        error_reporter=reporter,
    )


def _build_rename(
    settings: Any,
    sources: WisunNetworkSources,
    gate: WsbrdGate,
    mesh_service: Any,
    store: Any,
    node_registry: Any,
    reporter: ErrorStoreReporter,
    mesh_id: str | None,
) -> NetworkRename:
    """The network rename: it sends nodes the new name, then waits for the switch.

    It sends through the mesh between polls, keeps its record in wsbrd's
    backup folder, and holds the gate from its first send until it is switched
    or cancelled. ``mesh_id`` is the Wi-SUN mesh's: only its nodes are renamed.
    """
    from src.core.devices.node_queries import resolve_device_identity
    from src.core.gateway.use_cases.services.network_rename import NetworkRename
    from src.infrastructure.providers.gateway.rename_record_file import RenameRecordFile
    from src.infrastructure.providers.gateway.wsbrd_config_writer import WsbrdConfigWriter
    from src.infrastructure.tasks.supervised_task import SupervisedTaskSpawner

    def describe(mac: str) -> tuple[str | None, str | None]:
        _, name = resolve_device_identity(store, mac)
        node = node_registry.get(mac) if node_registry is not None else None
        return name, getattr(node, "device_type", None)

    def runs_apps(mac: str) -> bool:
        node = node_registry.get(mac) if node_registry is not None else None
        return node is not None and node.get_feature_data("app") is not None

    return NetworkRename(
        gate=gate,
        mesh=mesh_service,
        describe=describe,
        radio=sources.radio,
        read_running=sources.read_running,
        writer=WsbrdConfigWriter(settings.WSBRD_CONFIG_DIR, settings.WSBRD_BACKUP_DIR),
        records=RenameRecordFile(settings.WSBRD_BACKUP_DIR),
        spawner=SupervisedTaskSpawner(component="wisun"),
        error_reporter=reporter,
        mesh_id=mesh_id,
        runs_apps=runs_apps,
    )


def _build_switch(
    settings: Any,
    sources: WisunNetworkSources,
    radio: WsbrdRadioControlPort,
    gate: WsbrdGate,
    rename: NetworkRename,
    operations: WisunOperations,
    reporter: ErrorStoreReporter,
) -> NetworkSwitch:
    """The switch of the mesh radio to a rename's new network name.

    It clears and restores wsbrd's storage folder, keeps its backup and journal
    in the backup folder, and runs as one of the card's operations under the
    rename's hold on the gate.
    """
    from src.core.gateway.use_cases.services.network_switch import NetworkSwitch
    from src.infrastructure.providers.gateway.switch_journal_file import SwitchJournalFile
    from src.infrastructure.providers.gateway.wsbrd_config_writer import WsbrdConfigWriter
    from src.infrastructure.providers.gateway.wsbrd_storage import WsbrdStorage

    return NetworkSwitch(
        gate=gate,
        files=sources.files,
        writer=WsbrdConfigWriter(settings.WSBRD_CONFIG_DIR, settings.WSBRD_BACKUP_DIR),
        storage=WsbrdStorage(settings.WSBRD_STORAGE_DIR, settings.WSBRD_BACKUP_DIR),
        journal=SwitchJournalFile(settings.WSBRD_BACKUP_DIR),
        radio=radio,
        read_running=sources.read_running,
        rename=rename,
        operations=operations,
        error_reporter=reporter,
    )
