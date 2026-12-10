# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Port interfaces for the gateway bounded context.

GatewaySettingsRepoPort — read/write access to gateway-wide configuration.
RCPManagerPort — control of the radio co-processor (RCP) hardware.
RCPLogSourcePort — the border-router daemon's log stream, for the RCP health monitor.
RadioFilesPort, RadioServicesPort, MeshTuningStorePort — each radio's mesh, as configured.
WsbrdRadioPort — the state of the wsbrd (border router) container.
WsbrdRadioControlPort — that container's state plus stop, start and restart.
WsbrdFilesPort — read access to wsbrd's config file and the name it stored.
WsbrdConfigWriterPort — replacing wsbrd.conf, and its backups.
WsbrdStoragePort — wsbrd's storage folder, and the backup a name change takes of it.
SwitchJournalPort — the note a name change keeps of the step it is on.
RenameRecordPort — the saved record of a network rename.
RenameMeshPort — the mesh, as a network rename lists nodes and sends them a command.
RunningWisunValues — the name and size the running wsbrd reports.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import TYPE_CHECKING, Any, Literal, Optional, Protocol, runtime_checkable

if TYPE_CHECKING:
    from collections.abc import AsyncIterator, Sequence

    from src.core.gateway.use_cases.schemas.mesh_config_schemas import (
        MeshTuning,
        MeshTuningUpdate,
        RadioFile,
        RadioFirmware,
    )


@runtime_checkable
class GatewaySettingsRepoPort(Protocol):
    """Read/write access to GatewaySettingsModel-derived gateway-wide settings.

    ``get`` / ``update`` are the generic surface the application's gateway
    settings service consumes.

    Adapter: src/infrastructure/persistence/repositories/gateway_settings.py.
    Returns are typed ``Any`` because the concrete row is an ORM type owned
    by infrastructure; a core-owned ``GatewaySettings`` domain record would
    let these annotations tighten.
    """

    def get(self) -> Optional[Any]:
        """Return the singleton settings row, or None if uninitialized."""
        ...

    def update(self, **kwargs: Any) -> Any:
        """Sparse update of the settings row, returning the saved model.

        Creates the row if it does not yet exist; subsequent calls mutate
        the existing row. Caller is responsible for validating column names.
        """
        ...


@runtime_checkable
class RCPManagerPort(Protocol):
    """Control surface for the radio co-processor.

    Implemented by both src/infrastructure/rcp/systemd_rcp.py::RCPManager
    (bare-metal) and src/infrastructure/rcp/docker_rcp.py::RCPManagerContainer
    (Docker). The composition root selects the right concrete via
    src/infrastructure/rcp/factory.py::create_rcp_manager().

    The composition root builds one manager per radio at startup and the
    Gateway holds it, so its per-instance asyncio.Lock serializes
    concurrent resets.
    """

    async def reset_rcp(self) -> dict[str, Any]:
        """Trigger an RCP reset and return a status dict.

        Async because the underlying serial-port reset takes seconds and
        the bare-metal implementation awaits the device's "ready" signal.
        """
        ...

    async def reset_rcp_destructive(self) -> dict[str, Any]:
        """Destructive bare-metal path.

        Runs wsbrd -DD; all nodes re-EAPOL; minutes of disruption.
        OPERATOR ONLY.
        """
        ...

    def get_status(self) -> str:
        """Return a human-readable RCP status string.

        It may block on I/O (a Docker, systemd or ot-daemon query), so the
        gateway calls it from a worker thread, never on the event loop.
        """
        ...


LogLine = tuple[str, str, datetime | None]
"""``(stream_type, text_line, timestamp)`` triple yielded by RCPLogSourcePort.

* ``stream_type`` — ``"stdout"`` or ``"stderr"``.
* ``text_line``  — decoded UTF-8 line, newline stripped, with the Docker
  RFC3339Nano timestamp prefix removed (if present).
* ``timestamp``  — parsed timestamp from the prefix when available, else
  ``None``. Used by the monitor for dedup-on-reconnect.
"""


@runtime_checkable
class RCPLogSourcePort(Protocol):
    """Stream of decoded log lines from the wsbrd RCP-border-router daemon.

    Implementations open a single connection / subscription and yield
    each decoded log line until the upstream closes (HAProxy idle
    timeout, container restart, journal rotation, etc.). Reconnect and
    backoff are the **caller's** responsibility — each ``stream_lines``
    invocation is a single-shot stream.
    """

    def stream_lines(self) -> AsyncIterator[LogLine]: ...


class RadioFilesPort(Protocol):
    """The gateway's radios and what each one's file says it runs.

    Adapter: ``src/infrastructure/radio/radio_files.py``. On a gateway with
    radio files (two radios) the adapter reads and writes them; on one configured
    at setup (one radio, no files) it reports the radio its one mesh runs on, read-only.
    """

    @property
    def configurable(self) -> bool:
        """Whether the gateway writes its radios' files."""
        ...

    def radios(self) -> tuple[str, ...]:
        """The gateway's radios, in radio order, a radio that is off included."""
        ...

    def read(self, radio: str) -> RadioFile:
        """What ``radio``'s file says, the Thread network key included."""
        ...

    def write(self, radio: str, radio_file: RadioFile) -> None:
        """Replace ``radio``'s file. Takes effect when its radio service restarts."""
        ...


class RadioFirmwarePort(Protocol):
    """What the host flashed each radio with. Adapter: ``src/infrastructure/radio/radio_firmware.py``.

    On a two-radio gateway set up with the radio images, the host flashes each radio with
    the image its protocol needs (``RadioProtocol.firmware_image``) when its
    file changes, and keeps a record per radio (``state/<radio>.json`` under ``RADIO_FIRMWARE_DIR``).
    """

    @property
    def managed(self) -> bool:
        """Whether the host flashes the radios: it has the images and the unit."""
        ...

    def record(self, radio: str) -> RadioFirmware | None:
        """What ``radio`` was last flashed with; None before its first flash, or where unmanaged."""
        ...


class RadioServicesPort(Protocol):
    """The services that run the radios' protocols, and the gateway's own process."""

    async def restart(self, protocol: str) -> None:
        """Restart the radio service of ``protocol``, so it reads its radio's file again.

        Raises:
            RadioServiceRestartError: The service did not come back.
        """
        ...

    def restart_gateway(self) -> None:
        """Restart gateway-server shortly, after the reply that asked for it has gone."""
        ...


class MeshTuningStorePort(Protocol):
    """Each radio's tuning. Adapter: ``src/infrastructure/persistence/repositories/mesh_tuning_repository.py``."""

    def get(self, radio: str) -> MeshTuning:
        """``radio``'s tuning, a default for each value nobody stored."""
        ...

    def save(self, radio: str, update: MeshTuningUpdate) -> MeshTuning:
        """Store the fields ``update`` sets; returns the tuning now in force."""
        ...


@dataclass(frozen=True)
class RadioInspection:
    """What Docker reports about the wsbrd container right now.

    Attributes:
        status: Docker's ``State.Status``, lower case: ``created``,
            ``running``, ``paused``, ``restarting``, ``removing``, ``exited``
            or ``dead``. This, not ``State.Running``, is the field to judge
            by: Docker keeps ``Running`` true while a container is
            restarting, so a crash loop would read as running.
        restarting: Docker's ``State.Restarting``.
        restart_count: How many times Docker's restart policy has restarted
            the container since it was last started by hand.
        started_at: ``State.StartedAt`` as Docker writes it (RFC 3339, UTC).
        exit_code: ``State.ExitCode`` of the last run.
    """

    status: str
    restarting: bool
    restart_count: int
    started_at: Optional[str]
    exit_code: Optional[int]

    @property
    def running(self) -> bool:
        """Docker is running wsbrd, or trying to (a restart loop counts)."""
        return self.status in ("running", "restarting")


@runtime_checkable
class WsbrdRadioPort(Protocol):
    """The wsbrd container's state; the Wi-SUN card reads only this.

    Adapter: src/infrastructure/rcp/docker_wsbrd_radio.py (the docker-socket
    proxy); in mock mode, src/infrastructure/rcp/fake_wsbrd_radio.py.
    Separate from ``RCPManagerPort``, whose container check reads
    ``State.Running`` first and so reports a restart loop as running.
    """

    async def inspect(self) -> Optional[RadioInspection]:
        """The container's state, or None when it cannot be read.

        None covers an unreachable proxy, no such container and an
        unexpected reply; the caller shows the radio state as unknown.
        """
        ...


@runtime_checkable
class WsbrdRadioControlPort(WsbrdRadioPort, Protocol):
    """The wsbrd container, which runs the Wi-SUN mesh radio: read it and drive it.

    Same adapters as ``WsbrdRadioPort``. Separate from ``RCPManagerPort``,
    whose reset is one stop-then-start with its own checks; an operation
    that must act between the two (a rename clears wsbrd's storage while it
    is stopped) needs them apart.

    The three verbs are Docker's. Each returns once Docker has done it, and
    asking for the state the container is already in is done, not an error
    (Docker answers 304). None of them waits for wsbrd to come up: a start
    succeeds as soon as the process runs, even if it dies a second later,
    so the caller judges the outcome with ``inspect`` and wsbrd's D-Bus.
    Callers hold the wsbrd gate (``WsbrdGate``) around them.
    """

    async def stop(self) -> None:
        """Stop the container; already stopped is done.

        Raises:
            RadioControlError: Docker refused or could not be reached.
        """
        ...

    async def start(self) -> None:
        """Start the container; already running (or restarting) is done.

        Raises:
            RadioControlError: Docker refused or could not be reached.
        """
        ...

    async def restart(self) -> None:
        """Stop the container if it runs, then start it, in one Docker call.

        One call rather than stop then start, so a gateway-server crash
        between the two cannot leave the radio stopped.

        Raises:
            RadioControlError: Docker refused or could not be reached.
        """
        ...


WsbrdConfigReadStatus = Literal["ok", "not_mounted", "missing", "unreadable"]


@dataclass(frozen=True)
class WsbrdConfigRead:
    """The outcome of reading wsbrd.conf.

    Attributes:
        status: ``ok`` with ``text`` set; ``not_mounted`` when the config
            folder is not there at all (new code on a gateway whose compose
            file predates the mount); ``missing`` when the folder is there but
            the file is not; ``unreadable`` when the file cannot be read.
        text: The file's text when ``status`` is ``ok``, else None.
    """

    status: WsbrdConfigReadStatus
    text: Optional[str] = None


@runtime_checkable
class WsbrdFilesPort(Protocol):
    """wsbrd's config file and its storage folder, as gateway-server sees them.

    Adapter: src/infrastructure/providers/gateway/wsbrd_files.py. Read fresh on
    every call: the file is the truth, and a hand edit must show on the next
    page load.
    """

    def read_config(self) -> WsbrdConfigRead:
        """Read wsbrd.conf."""
        ...

    def read_br_info(self) -> Optional[str]:
        """The text of wsbrd's br-info file, or None when it cannot be read."""
        ...


#: A wsbrd folder gateway-server writes into: ``config`` holds wsbrd.conf,
#: ``backup`` the copies taken before each change, ``storage`` wsbrd's own
#: network data, which a change of network name clears.
WsbrdFolder = Literal["config", "backup", "storage"]


@runtime_checkable
class WsbrdConfigWriterPort(Protocol):
    """Replaces wsbrd.conf and keeps dated backups of it.

    Adapter: src/infrastructure/providers/gateway/wsbrd_config_writer.py.
    Text goes in and out as ``WsbrdFilesPort.read_config`` gives it, line
    endings and any byte that is not UTF-8 included, so a file written back
    unchanged is the same bytes.
    """

    def folders_not_writable(self) -> list[WsbrdFolder]:
        """The folders gateway-server cannot write into, config first; empty when both can be."""
        ...

    def back_up_config(self, text: str) -> str:
        """Save ``text`` as a new dated backup and return its file name.

        Keeps the newest few config backups and deletes older ones.

        Raises:
            WsbrdWriteError: The backup could not be written.
        """
        ...

    def read_backup(self, name: str) -> str:
        """The text of the backup ``back_up_config`` named ``name``.

        Raises:
            WsbrdWriteError: It could not be read.
        """
        ...

    def write_config(self, text: str) -> None:
        """Replace wsbrd.conf with ``text`` so that a power cut leaves the old file or the new one.

        Raises:
            WsbrdWriteError: The file is unchanged and could not be replaced.
        """
        ...


@dataclass(frozen=True)
class NetworkBackup:
    """Where a name change put its copy of wsbrd.conf and wsbrd's storage.

    Attributes:
        location: The backup folder, as gateway-server sees it, for an
            engineer who has to put things back by hand.
        files: How many storage files it holds.
    """

    location: str
    files: int


@runtime_checkable
class WsbrdStoragePort(Protocol):
    """wsbrd's storage folder, and the one backup a change of network name keeps.

    Adapter: src/infrastructure/providers/gateway/wsbrd_storage.py. wsbrd
    refuses to start on storage saved under another network name, so a
    rename clears it; the backup (wsbrd.conf and every storage file, each
    with its sha256) is what an undo puts back. Only one is kept: the next
    change replaces it. Call every method with wsbrd stopped -- it rewrites
    its keys file as it runs, so a copy taken then is not consistent.
    """

    def storage_writable(self) -> bool:
        """Whether gateway-server can delete and create files in the storage folder."""
        ...

    def backup_location(self) -> str:
        """The backup folder, as gateway-server sees it."""
        ...

    def back_up(self, config_text: str) -> NetworkBackup:
        """Copy ``config_text`` and every storage file into a new backup, replacing the last one.

        Raises:
            WsbrdWriteError: The backup could not be made; the last one is kept.
        """
        ...

    def backed_up_config(self) -> str:
        """The text of wsbrd.conf in the backup, checked against its sha256.

        Raises:
            WsbrdWriteError: There is no backup, or it does not match its sha256.
        """
        ...

    def clear(self) -> None:
        """Delete every entry in the storage folder.

        Raises:
            WsbrdWriteError: Something could not be deleted.
        """
        ...

    def restore(self) -> None:
        """Make the storage folder exactly what the backup holds.

        The backup is checked against its sha256 first, so a damaged one
        changes nothing.

        Raises:
            WsbrdWriteError: There is no usable backup (storage unchanged), or
                writing it back failed partway.
        """
        ...


@runtime_checkable
class SwitchJournalPort(Protocol):
    """A note of which step a change of network name is on, kept on disk.

    Adapter: src/infrastructure/providers/gateway/switch_journal_file.py.
    Written before each step and removed when the change ends, so one found
    at start-up means gateway-server stopped in the middle of a change.
    """

    def load(self) -> Optional[dict[str, Any]]:
        """The note, or None when no change is in progress.

        Raises:
            OSError: It is there but cannot be read.
            ValueError: It is there but is not JSON.
            TypeError: It is JSON but not an object.
        """
        ...

    def save(self, entry: dict[str, Any]) -> None:
        """Replace the note so that a power cut leaves the old one or the new one.

        Raises:
            WsbrdWriteError: It could not be written.
        """
        ...

    def clear(self) -> None:
        """Remove the note; no note is done."""
        ...


class RunningWisunValues(Protocol):
    """The Wi-SUN network name and size the running wsbrd reports over D-Bus.

    Satisfied by ``src.mesh.border_router.wsbrd_dbus.WisunRunningValues``.
    Either may be None when that wsbrd does not expose the property.
    """

    @property
    def network_name(self) -> Optional[str]: ...

    @property
    def size(self) -> Optional[str]: ...


@runtime_checkable
class RenameRecordPort(Protocol):
    """The saved record of the network rename running now, or the last one.

    Adapter: src/infrastructure/providers/gateway/rename_record_file.py. A
    rename is written after every change, so a gateway-server restart picks
    it up where it was and a cancel still reaches every node that was sent
    the new name.
    """

    def load(self) -> Optional[dict[str, Any]]:
        """The record, or None when no rename has been recorded.

        Raises:
            OSError: The record is there but cannot be read.
            ValueError: The record is there but is not JSON.
            TypeError: The record is JSON but not an object.
        """
        ...

    def save(self, record: dict[str, Any]) -> None:
        """Replace the record so that a power cut leaves the old one or the new one.

        Raises:
            WsbrdWriteError: The record is unchanged and could not be replaced.
        """
        ...


class RenameMeshNode(Protocol):
    """What a network rename reads of a mesh node."""

    @property
    def mac(self) -> str: ...

    @property
    def online(self) -> bool: ...

    @property
    def last_response_time(self) -> Optional[float]: ...

    @property
    def mesh_id(self) -> Optional[str]:
        """The mesh the node is on (its radio's id); None while the gateway does not know."""
        ...


class RenameMeshPort(Protocol):
    """The mesh, as a network rename uses it.

    Satisfied by ``src.mesh.service.MeshService``. Narrower than the devices
    context's ``MeshServicePort``: a rename only lists the nodes, checks one
    is online, and sends it a command line.
    """

    def get_discovered_nodes(self) -> Sequence[RenameMeshNode]:
        """Every node the gateway knows, online or not."""
        ...

    def get_node(self, device_id: str) -> Optional[RenameMeshNode]:
        """One node by MAC, or None when the gateway does not know it (yet)."""
        ...

    async def send_command_in_poll_slot(self, device_id: str, command: str) -> str:
        """Run a firmware command line on the node between its polls and return the reply.

        Raises:
            MeshNodeNotFoundError, MeshNodeOfflineError: Not sent.
            MeshServiceUnavailableError: The mesh is not running; not sent.
            MeshCommandTimeoutError, MeshTransportError: Sent, or perhaps sent; no reply.
            MeshNodeRpcError: The node answered with an error code.
        """
        ...
