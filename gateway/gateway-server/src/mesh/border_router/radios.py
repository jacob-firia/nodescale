# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""The gateway's radios, and the mesh each one runs.

A mesh is a radio running a protocol. A two-radio gateway's radios are named by band:
``subghz`` and ``2p4ghz``. Each has a file,
``<radio dir>/<radio>.conf``, naming the protocol it runs and that protocol's
settings; the radio services read the same files (``deploy/radio/radio-config.sh``
documents the format, and this module reads and writes it by the same rules).
The gateway writes them when an operator configures a mesh; a radio service
reads its file when it starts. A single-radio gateway has no files: its one mesh
is the ``BORDER_ROUTER`` setting's.

Nothing here keys on a radio's protocol. What a radio can run is a set of
``RadioProtocol`` entries (``RadioProtocols``), built once by the composition
root from the core's (``wisun``, ``thread``) and every pack's, and handed to
what needs it. An entry names its radio service's container and its border
router, or no border router for a protocol the radio runs with no platform
mesh: the gateway builds no mesh, twins or CoAP for it. A radio that gains a
protocol, Thread on sub-GHz say, is one more entry.
"""

from __future__ import annotations

import contextlib
import logging
import os
import re
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Literal, get_args

if TYPE_CHECKING:
    from collections.abc import Iterable, Iterator, Mapping

    from src.mesh.border_router.contract import BorderRouterAdapter, BorderRouterKind, MeshTechnology

log = logging.getLogger(__name__)

RadioId = Literal["subghz", "2p4ghz"]
RADIOS: tuple[RadioId, ...] = get_args(RadioId)

#: The radios with an antenna switch: the 2.4 GHz radio picks its on-board antenna or the
#: U.FL connector, whatever protocol it runs. The sub-GHz radio has one antenna.
ANTENNA_SWITCH_RADIOS: frozenset[RadioId] = frozenset({"2p4ghz"})

#: The radio a single-mesh gateway's mesh is on, by technology: a single-radio
#: gateway's Wi-SUN radio is sub-GHz, and a mock Thread mesh stands in for the 2.4 GHz one.
RADIO_OF_TECHNOLOGY: dict[MeshTechnology, RadioId] = {"wisun": "subghz", "thread": "2p4ghz"}

#: A radio file that names no protocol, or does not exist, is off.
PROTOCOL_OFF = "off"

_KEY = re.compile(r"[A-Z][A-Z0-9_]*")


@dataclass(frozen=True)
class TxPower:
    """The TX power a protocol takes on its radio, dBm.

    Attributes:
        least: The least a setting may ask for.
        default: What the radio service asks for when no TX power is set.
        most: The most the radio's part delivers; the radio holds a larger
            request to it, and reports nothing back, so a request above it is
            not what it transmits.
    """

    least: int
    default: int
    most: float


@dataclass(frozen=True)
class NodeWisunPhy:
    """The Wi-SUN PHY the framework's node firmware is built with.

    No CLI, NV or CoAP path changes them on a node, so a border router set to
    another domain, channel plan or PHY mode strands every node until it gets
    firmware built for it. The size is the node's own timing profile, which
    need not match the border router's.
    """

    domain: str
    chan_plan_id: int
    phy_mode_id: int
    size: str


@dataclass(frozen=True)
class RadioProtocol:
    """A protocol a radio can run, as its file names it.

    Attributes:
        radio: The radio that runs it.
        id: Its name in the radio file (``PROTOCOL=<id>``) and over HTTP.
        label: Its name for an operator, such as ``Wi-SUN``.
        container: The compose service that runs it: restarted when its
            radio's file changes, and idle while the file names another.
        border_router: The border router of the platform mesh it carries, or
            None for a protocol with no platform mesh: the radio runs it, and
            the gateway builds no mesh, twins or CoAP for it.
        owned_keys: The radio file keys the gateway writes from this
            protocol's settings (``RadioFile``), dropped and rewritten on every
            write. Every other key is kept.
        settings_field: The ``RadioFile`` field holding its settings, which
            running it needs; None for a protocol the gateway keeps no
            settings for.
        defaults: Keys written to the radio file when it is set to run this
            protocol, each one the file holds no value for.
        firmware_image: The radio firmware image it needs, or None when it
            names none.
        tx_power: The TX power it takes on this radio, or None when the
            gateway does not know it.
        node_wisun_phy: For Wi-SUN, the PHY its nodes' firmware is built with;
            None for another protocol, or when the gateway does not know it.
    """

    radio: RadioId
    id: str
    label: str
    container: str
    border_router: BorderRouterKind | None
    owned_keys: frozenset[str] = frozenset()
    settings_field: str | None = None
    defaults: Mapping[str, str] = field(default_factory=dict)
    firmware_image: str | None = None
    tx_power: TxPower | None = None
    node_wisun_phy: NodeWisunPhy | None = None

    @property
    def mesh(self) -> bool:
        """Whether running it builds a platform mesh."""
        return self.border_router is not None


class RadioProtocols:
    """Every protocol each radio can run, in the order given; immutable.

    Raises:
        ValueError: An entry named ``off``, one whose radio does not exist, or
            two for the same radio and protocol.
    """

    def __init__(self, entries: Iterable[RadioProtocol]) -> None:
        self._entries = tuple(entries)
        seen: set[tuple[str, str]] = set()
        for entry in self._entries:
            if entry.id == PROTOCOL_OFF:
                raise ValueError(f"{PROTOCOL_OFF!r} is not a protocol: it is a radio running none")
            if entry.radio not in RADIOS:
                raise ValueError(f"radio protocol {entry.id!r} is on {entry.radio!r}, not a radio")
            if (entry.radio, entry.id) in seen:
                raise ValueError(f"radio {entry.radio} has two {entry.id!r} protocols")
            seen.add((entry.radio, entry.id))

    def __iter__(self) -> Iterator[RadioProtocol]:
        return iter(self._entries)

    def on(self, radio: str) -> tuple[RadioProtocol, ...]:
        """The protocols ``radio`` can run; none for a radio that does not exist."""
        return tuple(entry for entry in self._entries if entry.radio == radio)

    def get(self, radio: str, protocol: str) -> RadioProtocol | None:
        """``radio``'s ``protocol``, or None when it cannot run it (``off`` included)."""
        return next((entry for entry in self.on(radio) if entry.id == protocol), None)

    def containers(self) -> dict[str, str]:
        """Each protocol's radio service container: its first entry's, should two radios run it."""
        containers: dict[str, str] = {}
        for entry in self._entries:
            containers.setdefault(entry.id, entry.container)
        return containers


@dataclass(frozen=True)
class RadioConfig:
    """One radio's file: the protocol it runs and that protocol's settings.

    Attributes:
        radio: Which radio.
        protocol: ``off``, or a protocol the file names.
        settings: Every other key in the file, verbatim.
    """

    radio: RadioId
    protocol: str = PROTOCOL_OFF
    settings: dict[str, str] = field(default_factory=dict)


def read_radio_config(radio_dir: Path, radio: RadioId) -> RadioConfig:
    """Read ``<radio_dir>/<radio>.conf``: one ``KEY=VALUE`` per line, ``#`` comments.

    Values are taken literally. A malformed line is logged and skipped, and a
    missing file is a radio that is off, as the radio services read them.
    """
    path = radio_dir / f"{radio}.conf"
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return RadioConfig(radio=radio)
    values: dict[str, str] = {}
    for raw in text.splitlines():
        line = raw.rstrip("\r")
        if not line or line.startswith("#"):
            continue
        key, sep, value = line.partition("=")
        if not sep or not _KEY.fullmatch(key):
            log.warning("Ignoring malformed line in %s: %s", path, line)
            continue
        values[key] = value
    protocol = values.pop("PROTOCOL", PROTOCOL_OFF) or PROTOCOL_OFF
    return RadioConfig(radio=radio, protocol=protocol, settings=values)


def write_radio_config(radio_dir: Path, config: RadioConfig) -> None:
    """Write ``<radio_dir>/<radio>.conf``: ``PROTOCOL`` first, then each setting in order.

    The file is replaced whole, never left half written: a radio service that
    starts while it is written reads the old file or the new one. It is
    readable by its owner only, as it can hold a network key.

    Raises:
        ValueError: A key that is not ``KEY`` form, or a value holding a line break.
    """
    lines = [f"PROTOCOL={config.protocol}"]
    for key, value in config.settings.items():
        if not _KEY.fullmatch(key) or key == "PROTOCOL":
            raise ValueError(f"not a radio file key: {key!r}")
        if "\n" in value or "\r" in value:
            raise ValueError(f"{key} holds a line break")
        lines.append(f"{key}={value}")
    path = radio_dir / f"{config.radio}.conf"
    fd, temp_name = tempfile.mkstemp(dir=radio_dir, prefix=f".{config.radio}.", suffix=".conf")
    temp = Path(temp_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as file:
            file.write("\n".join(lines) + "\n")
            file.flush()
            os.fsync(file.fileno())
        temp.replace(path)
    except BaseException:
        with contextlib.suppress(FileNotFoundError):
            temp.unlink()
        raise


@dataclass(frozen=True)
class Mesh:
    """One mesh the gateway runs: a radio and the border router of its protocol.

    Attributes:
        radio: The radio it runs on, which is also the mesh's id: a radio runs
            one protocol at a time.
        adapter: The protocol's border router.
    """

    radio: RadioId
    adapter: BorderRouterAdapter

    @property
    def id(self) -> RadioId:
        return self.radio

    @property
    def technology(self) -> MeshTechnology:
        return self.adapter.capabilities.technology
