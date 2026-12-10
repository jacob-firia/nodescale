# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""A gateway's meshes as an operator configures them: one per radio.

A mesh is a radio running a protocol. Each radio has two kinds of setting, each
its own:

* its **protocol and that protocol's settings** (network name, domain, PHY,
  channels, keys), and its **antenna** where it has a switch, kept in the
  radio's file, which the radio service reads when it starts. On a gateway
  configured at setup (one radio, no radio files) they are read-only here.
* its **tuning**: how the gateway polls and advertises on it, kept per radio
  and applied to a running mesh at once.

Nothing is common to two meshes.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Literal, Optional

from pydantic import Field, field_validator

from src.core.gateway.rules.wsbrd_conf import NETWORK_NAME_PATTERN, is_valid_network_name
from src.core.gateway.use_cases.schemas.gateway_schemas import NETWORK_NAME_RULE_TEXT, WisunSize
from src.core.shared.schemas.camel_model import CamelModel

MeshProtocol = str
"""What a radio runs: ``off``, or the id of a protocol it can run (``RadioProtocols``)."""

# WisunSize (imported above) is wsbrd's own size table: CERT, SMALL, MEDIUM,
# LARGE, XLARGE, AUTO. It is the one the Wi-SUN card reads and writes, so the
# two cards agree on any size wsbrd runs, and the mesh card can save only a
# size wsbrd accepts.

#: The TX power, dBm, the settings take: Wi-SUN's border router goes down to
#: -10 and Thread's to -20, and either takes up to 20 (the radio holds a larger
#: request than its part delivers to that part's most).
WISUN_TX_POWER_LEAST = -10
THREAD_TX_POWER_LEAST = -20
TX_POWER_MOST_ASKED = 20

Antenna = Literal["internal", "external"]
"""Which antenna a radio with a switch uses: its on-board one, or one on its U.FL connector."""

#: Printable ASCII, no backslash: a radio file value is taken literally, and
#: wsbrd reads a backslash in a network name as an escape. A Thread name may be
#: any such name; a Wi-SUN name read from a radio file is shown when it is one,
#: and a Wi-SUN name an operator sets follows the stricter rule in
#: ``WisunSettingsUpdate``.
_NAME_PATTERN = r"^[\x20-\x5b\x5d-\x7e]+$"


class MeshTuning(CamelModel):
    """How the gateway polls and advertises on one mesh."""

    polling_interval: int = Field(
        5, ge=1, le=120, description="Seconds the gateway pauses after one poll cycle before starting the next"
    )
    advertisement_interval: int = Field(10, ge=5, le=60, description="Seconds between discovery advertisements")
    offline_timeout: int = Field(30, ge=5, le=600, description="Seconds before an offline node is tried again")
    rpc_timeout: int = Field(10, ge=4, le=30, description="CoAP request timeout in seconds")
    max_failed_polls: int = Field(3, ge=1, le=10, description="Failed polls before a node is offline")


class MeshTuningUpdate(CamelModel):
    """A change to one mesh's tuning; a field left out keeps its value."""

    polling_interval: Optional[int] = Field(None, ge=1, le=120)
    advertisement_interval: Optional[int] = Field(None, ge=5, le=60)
    offline_timeout: Optional[int] = Field(None, ge=5, le=600)
    rpc_timeout: Optional[int] = Field(None, ge=4, le=30)
    max_failed_polls: Optional[int] = Field(None, ge=1, le=10)


class WisunSettings(CamelModel):
    """A Wi-SUN network, as the radio's border router (wsbrd) runs it."""

    network_name: str = Field(
        min_length=1,
        max_length=32,
        pattern=_NAME_PATTERN,
        description="The name nodes join by. A new name is a new network: every node must be pointed at it",
    )
    domain: str = Field("NA", pattern=r"^[A-Z]{2}$", description="Regulatory domain, e.g. NA or EU")
    size: WisunSize = Field("MEDIUM", description="The network size wsbrd tunes its timings for")
    chan_plan_id: int = Field(1, ge=0, le=255, description="Wi-SUN FAN 1.1 channel plan ID")
    phy_mode_id: int = Field(3, ge=1, le=255, description="Wi-SUN PHY mode ID")
    tx_power: Optional[int] = Field(
        None,
        ge=WISUN_TX_POWER_LEAST,
        le=TX_POWER_MOST_ASKED,
        description="Maximum TX power, dBm; null: the radio's own",
    )
    enable_lfn: bool = Field(True, description="Whether limited-function nodes may join")


class WisunSettingsUpdate(WisunSettings):
    """A Wi-SUN network to run.

    Its name follows the rule a node and the rename routes hold: a node splits
    its ``wisun name`` command on whitespace, so a name with a space reaches the
    nodes as another network.
    """

    network_name: str = Field(
        pattern=NETWORK_NAME_PATTERN,
        description=(
            "The name nodes join by: 1 to 32 letters, digits, '.', '_' or '-'. Case matters. UNCONFIGURED is "
            "refused. A new name is a new network: every node must be pointed at it"
        ),
    )

    @field_validator("network_name")
    @classmethod
    def _name_rule(cls, value: str) -> str:
        if not is_valid_network_name(value):
            raise ValueError(NETWORK_NAME_RULE_TEXT)
        return value


class _ThreadNetwork(CamelModel):
    network_name: str = Field(
        min_length=1,
        max_length=16,
        pattern=_NAME_PATTERN,
        description="The name nodes join by. A new name is a new network: every node must be pointed at it",
    )
    channels: list[int] = Field(
        default_factory=lambda: [15, 20, 25],
        min_length=1,
        max_length=16,
        description="The channels the gateway chooses from, the quietest by an energy scan, when it forms the network",
    )
    pan_id: Optional[int] = Field(
        None,
        ge=0,
        le=0xFFFE,
        description="The PAN ID the network is formed with; null: a random one. A new value is a new network",
    )
    tx_power: Optional[int] = Field(
        None, ge=THREAD_TX_POWER_LEAST, le=TX_POWER_MOST_ASKED, description="TX power, dBm; null: the radio's own"
    )

    @field_validator("channels")
    @classmethod
    def _channels_are_2p4ghz(cls, channels: list[int]) -> list[int]:
        if any(not 11 <= c <= 26 for c in channels):
            raise ValueError("Thread channels are 11 to 26")
        if len(set(channels)) != len(channels):
            raise ValueError("a channel is listed twice")
        return channels


class ThreadSettings(_ThreadNetwork):
    """A Thread network, as the radio's service (ot-daemon) forms it. The network key is never shown."""

    network_key_set: bool = Field(
        False, description="Whether the network has a key of its own; false: the image's default network key"
    )


class ThreadSettingsUpdate(_ThreadNetwork):
    """A Thread network to run."""

    network_key: Optional[str] = Field(
        None,
        pattern=r"^([0-9a-f]{32})?$",
        description=(
            "A network key, 32 lowercase hex digits. Left out: the key is kept. An empty string: the image's "
            "default network key. A new key is a new network"
        ),
    )


class TxPowerGuide(CamelModel):
    """The TX power a protocol takes on a radio, dBm."""

    least: int = Field(description="The least a setting may ask for")
    default: int = Field(description="What the radio service asks for when no TX power is set")
    most: float = Field(
        description=(
            "The most the radio's part delivers. The radio holds a larger request to it and reports nothing back, "
            "so a setting above it is not what the radio transmits"
        )
    )


class NodeWisunPhy(CamelModel):
    """The Wi-SUN PHY the node firmware is built with.

    No setting changes it on a node: a border router set to another domain,
    channel plan or PHY mode strands every node until it gets firmware built
    for it. ``size`` is the node's own timing profile, which need not match
    the border router's.
    """

    domain: str = Field(description="Regulatory domain, e.g. NA")
    chan_plan_id: int = Field(description="Wi-SUN FAN 1.1 channel plan ID")
    phy_mode_id: int = Field(description="Wi-SUN PHY mode ID")
    size: WisunSize = Field(description="The network size the node tunes its own timings for")


class ProtocolOption(CamelModel):
    """A protocol a radio can run."""

    id: str = Field(description="The protocol, as ``protocol`` names it")
    label: str = Field(description="Its name for an operator, such as Wi-SUN")
    mesh: bool = Field(
        description=(
            "Whether running it builds a platform mesh (nodes, polling, tuning). False: the radio runs it and the "
            "gateway keeps no settings, nodes or tuning for it"
        )
    )
    tx_power: Optional[TxPowerGuide] = Field(
        None, description="The TX power it takes on this radio; null when the gateway does not know it"
    )
    node_wisun_phy: Optional[NodeWisunPhy] = Field(
        None,
        description=(
            "For Wi-SUN, the PHY the nodes' firmware is built with, which the border router's must match; null for "
            "another protocol, or when the gateway does not know it"
        ),
    )


class RadioFirmware(CamelModel):
    """What a radio was last flashed with, by the host (the host's record for the radio)."""

    image: str = Field(description="The firmware image, such as wp2_mg24_ncp_zb.gbl")
    state: Literal["flashing", "ok", "failed"] = Field(
        description=(
            "flashing: the host is writing it, and the radio's services are stopped; ok: the radio runs it; "
            "failed: two flashes failed, and the radio is left down until a flash succeeds"
        )
    )
    error: Optional[str] = Field(None, description="Why the last flash failed; null unless failed")
    at: Optional[datetime] = Field(None, description="When the record was written")


class MeshConfig(CamelModel):
    """One radio, and the mesh it runs."""

    radio: Literal["subghz", "2p4ghz"] = Field(description="The radio, by band")
    protocols: list[str] = Field(description="The protocols this radio can run")
    protocol_options: list[ProtocolOption] = Field(
        description="The protocols this radio can run, in the order of protocols, with their labels"
    )
    protocol: MeshProtocol = Field(description="What the radio runs: off, or one of protocols")
    configurable: bool = Field(
        description=(
            "Whether the gateway configures this radio. False on a gateway configured at setup: its protocol and "
            "settings are read-only here, and its tuning is not"
        )
    )
    wisun: Optional[WisunSettings] = Field(None, description="This radio's Wi-SUN network; null when it has none")
    thread: Optional[ThreadSettings] = Field(None, description="This radio's Thread network; null when it has none")
    antenna: Optional[Antenna] = Field(
        None,
        description=(
            "The antenna the radio uses, whatever it runs: internal (on board) or external (its U.FL connector); "
            "null on a radio with no antenna switch"
        ),
    )
    tuning: MeshTuning
    firmware: Optional[RadioFirmware] = Field(
        None,
        description=(
            "What the radio was last flashed with, on a gateway whose host flashes each radio with the image its "
            "protocol needs; null where it does not, or before the radio's first flash"
        ),
    )


class MeshConfigList(CamelModel):
    """Every radio the gateway has, in radio order, a radio that is off included."""

    meshes: list[MeshConfig]


class MeshConfigUpdate(CamelModel):
    """What a radio is to run.

    ``protocol`` is ``off`` or one the radio can run (``MeshConfig.protocols``);
    one that has settings needs them. A change that
    forms a new network (a new name; on Thread a new key or PAN ID) strands every
    node on the old one until each is pointed at the new, so it needs
    ``confirmNewNetwork``.
    """

    protocol: MeshProtocol = Field(description="off, or a protocol the radio can run")
    wisun: Optional[WisunSettingsUpdate] = None
    thread: Optional[ThreadSettingsUpdate] = None
    antenna: Optional[Antenna] = Field(
        None,
        description=(
            "The antenna the radio is to use. Left out: it is kept. Only a radio with an antenna switch takes one"
        ),
    )
    confirm_new_network: bool = Field(
        False, description="The operator accepts that the change forms a new network and strands its nodes"
    )


class MeshConfigUpdateResponse(CamelModel):
    """A radio's configuration after a change, and what the change restarted."""

    mesh: MeshConfig
    restarted: list[str] = Field(description="The radio services restarted to apply it")
    gateway_restarting: bool = Field(
        description="The gateway restarts to start or stop a mesh; its pages are back within a minute"
    )
    message: str


@dataclass(frozen=True)
class RadioFile:
    """What one radio's file holds: its protocol, its networks' settings and its antenna.

    Internal: it carries the Thread network key, so it never goes over HTTP.
    ``thread.network_key_set`` says whether ``network_key`` is set.

    Attributes:
        protocol: ``off`` or the protocol the radio runs.
        wisun: The radio's Wi-SUN network, or None when it has none.
        thread: The radio's Thread network, or None when it has none.
        network_key: The Thread network's own key; None: the image's default.
        antenna: The antenna the radio uses, or None when it has no switch.
    """

    protocol: str = "off"
    wisun: Optional[WisunSettings] = None
    thread: Optional[ThreadSettings] = None
    network_key: Optional[str] = None
    antenna: Optional[str] = None
