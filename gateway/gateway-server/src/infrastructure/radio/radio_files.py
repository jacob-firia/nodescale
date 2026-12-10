# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""The gateway's radios, as their files configure them (``RadioFilesPort``).

On a two-radio gateway each radio has a file in ``RADIO_DIR`` (``deploy/radio/radio-config.sh``
has the format): ``PROTOCOL`` and that protocol's settings, which the radio's
service maps onto its daemon, and ``ANTENNA`` on a radio with an antenna
switch, whatever protocol it runs. This module is the gateway's side of that map:
which key holds which setting, and how its value is written. A key it does not
know (a setting put there by hand, such as a fixed Thread channel) is kept
when the file is rewritten.

It also holds the core's radio protocols (``core_radio_protocols``), Wi-SUN
and Thread, whose settings it maps; a pack's protocols come with their own
keys (``RadioProtocol.owned_keys`` and ``defaults``).

A gateway without radio files (a single-radio one) is configured at setup: it reports the
radio its one mesh runs on, and nothing can be written. Its Wi-SUN network is
configured by wsbrd.conf alone (``deploy/wsbrd/entrypoint.sh``), so that is
where its settings are read from: the same file the Wi-SUN card reads, so the
two never disagree about the network name.
"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Any

from pydantic import ValidationError

from src.core.gateway.rules.wsbrd_conf import normalize_size, parse_wsbrd_conf, wsbrd_conf_values
from src.core.gateway.use_cases.schemas.mesh_config_schemas import (
    THREAD_TX_POWER_LEAST,
    WISUN_TX_POWER_LEAST,
    RadioFile,
    ThreadSettings,
    WisunSettings,
)
from src.mesh.border_router.radios import (
    ANTENNA_SWITCH_RADIOS,
    PROTOCOL_OFF,
    RADIOS,
    NodeWisunPhy,
    RadioConfig,
    RadioId,
    RadioProtocol,
    TxPower,
    read_radio_config,
    write_radio_config,
)

if TYPE_CHECKING:
    from collections.abc import Callable, Iterable
    from pathlib import Path

    from src.mesh.border_router.radios import Mesh, RadioProtocols

log = logging.getLogger(__name__)

#: Each Wi-SUN setting's key, as deploy/wsbrd/entrypoint.sh maps them onto wsbrd's.
_WISUN_KEYS = {
    "network_name": "NETWORK_NAME",
    "domain": "DOMAIN",
    "size": "SIZE",
    "chan_plan_id": "CHAN_PLAN_ID",
    "phy_mode_id": "PHY_MODE_ID",
    "tx_power": "TX_POWER",
    "enable_lfn": "ENABLE_LFN",
}
#: Each Thread setting's key, as deploy/openthread/entrypoint.sh maps them onto ot-daemon's.
_THREAD_KEYS = {
    "network_name": "NETWORK_NAME",
    "channels": "CHANNELS",
    "pan_id": "PANID",
    "tx_power": "TX_POWER",
}
_NETWORK_KEY = "NETWORK_KEY"
#: The radio's own, not a protocol's: kept across a change of protocol, and with none.
_ANTENNA_KEY = "ANTENNA"
_ANTENNAS = ("internal", "external")
#: The ``RadioFile`` fields holding the core protocols' settings.
_WISUN = "wisun"
_THREAD = "thread"


#: Wi-SUN on the main SoC's sub-GHz radio: wsbrd asks for 20 dBm with no
#: TX_POWER (``tx_power`` in deploy/wsbrd/config/wsbrd.conf), and the reference
#: main SoC's PA curve holds it to 16.9 for 2-FSK.
_WISUN_TX_POWER = TxPower(least=WISUN_TX_POWER_LEAST, default=20, most=16.9)
#: Thread on the 2.4 GHz radio, an MG24A010: ot-daemon asks for 10 dBm with no
#: TX_POWER (``OT_TX_POWER`` in deploy/openthread/entrypoint.sh), the part's most.
_THREAD_TX_POWER = TxPower(least=THREAD_TX_POWER_LEAST, default=10, most=10)
#: The Wi-SUN PHY the node firmware's generated Wi-SUN configuration builds in
#: (``wisun_phy_config`` in ports/wisun/node/net_wisun.c reads it): domain NA,
#: channel plan 1, PHY mode 3, and the MEDIUM timing profile.
_NODE_WISUN_PHY = NodeWisunPhy(domain="NA", chan_plan_id=1, phy_mode_id=3, size="MEDIUM")


def core_radio_protocols(*, openthread_container: str) -> tuple[RadioProtocol, ...]:
    """The protocols the core runs: Wi-SUN on the sub-GHz radio, Thread on the 2.4 GHz one.

    Args:
        openthread_container: The Thread radio service's container
            (``OPENTHREAD_CONTAINER``). Wi-SUN's is ``wisun-br``'s, named wsbrd.
    """
    return (
        RadioProtocol(
            radio="subghz",
            id="wisun",
            label="Wi-SUN",
            container="wsbrd",
            border_router="wsbrd",
            owned_keys=frozenset(_WISUN_KEYS.values()),
            settings_field=_WISUN,
            tx_power=_WISUN_TX_POWER,
            node_wisun_phy=_NODE_WISUN_PHY,
        ),
        RadioProtocol(
            radio="2p4ghz",
            id="thread",
            label="Thread",
            container=openthread_container,
            border_router="openthread",
            owned_keys=frozenset({*_THREAD_KEYS.values(), _NETWORK_KEY}),
            settings_field=_THREAD,
            firmware_image="wp2_mg24_rcp_ot.gbl",
            tx_power=_THREAD_TX_POWER,
        ),
    )


def _int(text: str) -> int:
    return int(text, 0)


_WISUN_PARSE: dict[str, Callable[[str], Any]] = {
    "network_name": str,
    "domain": str.upper,
    # wsbrd's own size table, short names (``XL``) included; a value it does
    # not know is kept as written, for the settings model to refuse.
    "size": lambda v: normalize_size(v) or v.upper(),
    "chan_plan_id": _int,
    "phy_mode_id": _int,
    "tx_power": _int,
    "enable_lfn": lambda v: {"true": True, "false": False}[v.lower()],
}
_THREAD_PARSE: dict[str, Callable[[str], Any]] = {
    "network_name": str,
    "channels": lambda v: [int(c) for c in v.split()],
    "pan_id": _int,
    "tx_power": _int,
}


def _settings(
    radio: str,
    model: type[WisunSettings] | type[ThreadSettings],
    keys: dict[str, str],
    parse: dict[str, Any],
    values: dict[str, str],
    **extra: Any,
) -> Any:
    """``model`` from a file's values; None when the file names no network.

    A value that does not parse, or is out of range, is logged and its default
    used: the file may have been edited by hand, and one bad value must not
    hide the rest.
    """
    if not values.get("NETWORK_NAME"):
        return None
    fields: dict[str, Any] = dict(extra)
    for field, key in keys.items():
        if key not in values or values[key] == "":
            continue
        try:
            fields[field] = parse[field](values[key])
        except (ValueError, KeyError):
            log.warning("Radio %s: ignoring %s=%r, not a valid %s", radio, key, values[key], field)
    try:
        return model(**fields)
    except ValidationError as exc:
        bad = {str(err["loc"][0]) for err in exc.errors() if err["loc"]}
        if "network_name" in bad:
            log.warning("Radio %s: its network name %r is not valid", radio, values["NETWORK_NAME"])
            return None
        log.warning("Radio %s: ignoring invalid %s", radio, ", ".join(sorted(bad)))
        return model(**{k: v for k, v in fields.items() if k not in bad})


def _antenna(radio: str, values: dict[str, str]) -> str:
    """The antenna a file names; ``internal`` when it names none, or one the radio service does not know."""
    antenna = values.get(_ANTENNA_KEY) or "internal"
    if antenna not in _ANTENNAS:
        log.warning("Radio %s: ignoring %s=%r, not internal or external", radio, _ANTENNA_KEY, antenna)
        return "internal"
    return antenna


class RadioFileStore:
    """A gateway's radios, each configured by its file in ``radio_dir``.

    Args:
        radio_dir: Where the radio files are.
        protocols: What each radio can run.
    """

    configurable = True

    def __init__(self, radio_dir: Path, protocols: RadioProtocols) -> None:
        self._dir = radio_dir
        self._protocols = protocols

    def radios(self) -> tuple[str, ...]:
        return RADIOS

    def read(self, radio: str) -> RadioFile:
        config = read_radio_config(self._dir, radio)  # type: ignore[arg-type]  # a RadioId, checked by the caller
        supported = {p.settings_field for p in self._protocols.on(radio)}
        protocol = config.protocol
        if protocol != PROTOCOL_OFF and self._protocols.get(radio, protocol) is None:
            # The radio service idles on it, and the gateway runs no mesh on it.
            log.warning("Radio %s's file names %r, which it cannot run; it is off", radio, protocol)
            protocol = PROTOCOL_OFF
        values = config.settings
        network_key = values.get(_NETWORK_KEY) or None
        return RadioFile(
            protocol=protocol,
            wisun=(_settings(radio, WisunSettings, _WISUN_KEYS, _WISUN_PARSE, values) if _WISUN in supported else None),
            thread=(
                _settings(
                    radio,
                    ThreadSettings,
                    _THREAD_KEYS,
                    _THREAD_PARSE,
                    values,
                    network_key_set=network_key is not None,
                )
                if _THREAD in supported
                else None
            ),
            network_key=network_key if _THREAD in supported else None,
            antenna=_antenna(radio, values) if config.radio in ANTENNA_SWITCH_RADIOS else None,
        )

    def write(self, radio: str, radio_file: RadioFile) -> None:
        existing = read_radio_config(self._dir, radio)  # type: ignore[arg-type]
        # Only the protocols whose settings this write carries rewrite their
        # keys. A key two protocols read (TX_POWER, Thread's and Zigbee's) is
        # kept by a write that carries no settings for the protocol owning it.
        owned = set().union(
            *(
                p.owned_keys
                for p in self._protocols.on(radio)
                if p.settings_field is not None and getattr(radio_file, p.settings_field) is not None
            )
        )
        settings = {key: value for key, value in existing.settings.items() if key not in owned}
        if radio_file.wisun is not None:
            settings.update(_wisun_values(radio_file.wisun))
        if radio_file.thread is not None:
            settings.update(_thread_values(radio_file.thread, radio_file.network_key))
        running = self._protocols.get(radio, radio_file.protocol)
        if running is not None:
            for key, value in running.defaults.items():
                settings.setdefault(key, value)
        if radio_file.antenna is not None:
            settings[_ANTENNA_KEY] = radio_file.antenna
        write_radio_config(
            self._dir, RadioConfig(radio=existing.radio, protocol=radio_file.protocol, settings=settings)
        )


def _wisun_values(wisun: WisunSettings) -> dict[str, str]:
    values = {
        "NETWORK_NAME": wisun.network_name,
        "DOMAIN": wisun.domain,
        "SIZE": wisun.size,
        "CHAN_PLAN_ID": str(wisun.chan_plan_id),
        "PHY_MODE_ID": f"0x{wisun.phy_mode_id:02x}",
        "ENABLE_LFN": "true" if wisun.enable_lfn else "false",
    }
    if wisun.tx_power is not None:
        values["TX_POWER"] = str(wisun.tx_power)
    return values


def _thread_values(thread: ThreadSettings, network_key: str | None) -> dict[str, str]:
    values = {"NETWORK_NAME": thread.network_name, "CHANNELS": " ".join(str(c) for c in thread.channels)}
    if thread.pan_id is not None:
        values["PANID"] = f"0x{thread.pan_id:04x}"
    if thread.tx_power is not None:
        values["TX_POWER"] = str(thread.tx_power)
    if network_key is not None:
        values[_NETWORK_KEY] = network_key
    return values


#: wsbrd.conf's keys for the Wi-SUN settings beside the name and size; each is
#: read as a radio file's value is (``_WISUN_PARSE``), C hex (``0x03``) included.
_WSBRD_CONF_FIELDS = ("domain", "chan_plan_id", "phy_mode_id", "tx_power", "enable_lfn")


def wisun_settings_from_conf(text: str) -> WisunSettings | None:
    """The Wi-SUN network wsbrd.conf configures, or None when it names none wsbrd accepts.

    A value that will not read, or that the settings model refuses, is left
    out (the model's default stands for it) rather than losing the network
    name with it: the name is what an operator compares against the nodes.
    """
    conf = parse_wsbrd_conf(text)
    if conf.network_name is None:
        return None
    values = wsbrd_conf_values(text)
    fields: dict[str, Any] = {"network_name": conf.network_name}
    if conf.size is not None:
        fields["size"] = conf.size
    for key in _WSBRD_CONF_FIELDS:
        if key in values:
            try:
                fields[key] = _WISUN_PARSE[key](values[key])
            except (KeyError, ValueError):
                log.debug("wsbrd.conf %s=%r does not read; left out", key, values[key])
    try:
        return WisunSettings(**fields)
    except ValidationError as err:
        refused = {str(e["loc"][0]) for e in err.errors() if e["loc"]}
        if "network_name" in refused:
            return None
        try:
            return WisunSettings(**{k: v for k, v in fields.items() if k not in refused})
        except ValidationError:
            return None


class SetupRadios:
    """A gateway configured at setup: the radio each running mesh is on, read-only.

    ``wisun_conf`` gives wsbrd.conf's text (None when it cannot be read), and
    a Wi-SUN radio reports the network that file configures. Without it, or
    without a file wsbrd would accept, the radio reports its protocol alone.
    """

    configurable = False

    def __init__(self, meshes: Iterable[Mesh], wisun_conf: Callable[[], str | None] | None = None) -> None:
        self._protocols: dict[RadioId, str] = {mesh.radio: mesh.technology for mesh in meshes}
        self._wisun_conf = wisun_conf

    def radios(self) -> tuple[str, ...]:
        return tuple(self._protocols)

    def read(self, radio: str) -> RadioFile:
        protocol = self._protocols.get(radio, PROTOCOL_OFF)  # type: ignore[call-overload]
        wisun = None
        if protocol == "wisun" and self._wisun_conf is not None:
            text = self._wisun_conf()
            wisun = wisun_settings_from_conf(text) if text is not None else None
        return RadioFile(protocol=protocol, wisun=wisun)

    def write(self, radio: str, radio_file: RadioFile) -> None:  # noqa: ARG002 - the port's signature; this store refuses every write
        raise PermissionError(f"radio {radio} is configured at setup")
