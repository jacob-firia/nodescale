# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Configuring a radio's mesh: what is written, what restarts, and what is refused."""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from typing import Any

import pytest

from src.core.gateway.exceptions.gateway_exceptions import (
    MeshNotConfigurableError,
    MeshNotFoundError,
    MeshUpdateInvalidError,
    NewNetworkNeedsConfirmationError,
    RadioServiceRestartError,
    WsbrdBusyError,
)
from src.core.gateway.use_cases.commands.configure_mesh import configure_mesh, update_mesh_tuning
from src.core.gateway.use_cases.queries.list_meshes import list_meshes
from src.core.gateway.use_cases.schemas.mesh_config_schemas import (
    MeshConfigUpdate,
    MeshTuning,
    MeshTuningUpdate,
    RadioFile,
    RadioFirmware,
    ThreadSettings,
    ThreadSettingsUpdate,
    WisunSettingsUpdate,
)
from src.core.gateway.use_cases.services.wsbrd_gate import WsbrdGate
from src.infrastructure.radio.radio_files import core_radio_protocols
from src.mesh.border_router.radios import RadioProtocol, RadioProtocols

pytestmark = pytest.mark.unit

KEY = "ffeeddccbbaa99887766554433221100"
CORE = RadioProtocols(core_radio_protocols(openthread_container="openthread"))
#: A made-up protocol the 2.4 GHz radio runs with no platform mesh.
ACME = RadioProtocol(radio="2p4ghz", id="acme", label="Acme", container="acme-svc", border_router=None)
WITH_ACME = RadioProtocols((*CORE, ACME))


@dataclass
class Files:
    files: dict[str, RadioFile] = field(default_factory=lambda: {"subghz": RadioFile(), "2p4ghz": RadioFile()})
    configurable: bool = True
    writes: int = 0

    def radios(self) -> tuple[str, ...]:
        return tuple(self.files)

    def read(self, radio: str) -> RadioFile:
        return self.files[radio]

    def write(self, radio: str, radio_file: RadioFile) -> None:
        self.files[radio] = radio_file
        self.writes += 1


@dataclass
class Services:
    restarted: list[str] = field(default_factory=list)
    gateway_restarts: int = 0
    fail: bool = False

    async def restart(self, protocol: str) -> None:
        if self.fail:
            raise RadioServiceRestartError("did not come back")
        self.restarted.append(protocol)

    def restart_gateway(self) -> None:
        self.gateway_restarts += 1


@dataclass
class Tuning:
    rows: dict[str, MeshTuning] = field(default_factory=dict)

    def get(self, radio: str) -> MeshTuning:
        return self.rows.get(radio, MeshTuning())

    def save(self, radio: str, update: MeshTuningUpdate) -> MeshTuning:
        self.rows[radio] = self.get(radio).model_copy(update=update.model_dump(by_alias=False, exclude_none=True))
        return self.rows[radio]


def _wisun(name: str = "Lab-Net-1", **kw: Any) -> WisunSettingsUpdate:
    return WisunSettingsUpdate(network_name=name, **kw)


def _thread(name: str = "Lab-Net-1", **kw: Any) -> ThreadSettingsUpdate:
    return ThreadSettingsUpdate(network_name=name, **kw)


async def _configure(
    files: Files, services: Services, radio: str, protocols: RadioProtocols = CORE, **body: Any
) -> Any:
    return await configure_mesh(
        radio, MeshConfigUpdate(**body), files=files, services=services, tuning=Tuning(), protocols=protocols
    )


def _running_wisun(name: str = "Lab-Net-1") -> Files:
    files = Files()
    files.files["subghz"] = RadioFile(protocol="wisun", wisun=_wisun(name))
    return files


def _running_thread(**kw: Any) -> Files:
    files = Files()
    files.files["2p4ghz"] = RadioFile(
        protocol="thread", thread=ThreadSettings(network_name="Lab-Net-1", **kw), network_key=None
    )
    return files


async def test_turning_a_radio_on_restarts_its_service_and_the_gateway() -> None:
    files, services = Files(), Services()
    result = await _configure(files, services, "2p4ghz", protocol="thread", thread=_thread())
    assert files.files["2p4ghz"].protocol == "thread"
    assert services.restarted == ["thread"]
    assert services.gateway_restarts == 1
    assert result.gateway_restarting
    assert result.mesh.protocol == "thread"


async def test_turning_a_radio_off_stops_its_service_and_keeps_its_settings() -> None:
    files, services = _running_wisun(), Services()
    result = await _configure(files, services, "subghz", protocol="off")
    assert files.files["subghz"] == RadioFile(protocol="off", wisun=_wisun())
    assert services.restarted == ["wisun"]
    assert services.gateway_restarts == 1
    assert result.mesh.wisun == _wisun()


async def test_a_setting_on_a_running_mesh_restarts_only_its_service() -> None:
    files, services = _running_wisun(), Services()
    result = await _configure(files, services, "subghz", protocol="wisun", wisun=_wisun(tx_power=10))
    assert services.restarted == ["wisun"]
    assert services.gateway_restarts == 0
    assert not result.gateway_restarting
    assert files.files["subghz"].wisun == _wisun(tx_power=10)


async def test_nothing_changed_restarts_nothing() -> None:
    files, services = _running_wisun(), Services()
    result = await _configure(files, services, "subghz", protocol="wisun", wisun=_wisun())
    assert files.writes == 0
    assert services.restarted == []
    assert result.message == "Nothing changed."


async def test_settings_for_a_radio_that_is_off_wait_for_it() -> None:
    files, services = Files(), Services()
    await _configure(files, services, "subghz", protocol="off", wisun=_wisun())
    assert files.files["subghz"].wisun == _wisun()
    assert services.restarted == []
    assert services.gateway_restarts == 0


@pytest.mark.parametrize(
    ("files", "radio", "body", "changes"),
    [
        (_running_wisun, "subghz", {"protocol": "wisun", "wisun": _wisun("Lab-Net-2")}, ["Wi-SUN network name"]),
        (_running_thread, "2p4ghz", {"protocol": "thread", "thread": _thread("Other")}, ["Thread network name"]),
        (_running_thread, "2p4ghz", {"protocol": "thread", "thread": _thread(network_key=KEY)}, ["Thread network key"]),
        (_running_thread, "2p4ghz", {"protocol": "thread", "thread": _thread(pan_id=0x1234)}, ["Thread PAN ID"]),
    ],
)
async def test_a_new_network_needs_confirming(files: Any, radio: str, body: dict[str, Any], changes: list[str]) -> None:
    store, services = files(), Services()
    with pytest.raises(NewNetworkNeedsConfirmationError) as caught:
        await _configure(store, services, radio, **body)
    assert caught.value.changes == changes
    assert store.writes == 0
    assert services.restarted == []

    await _configure(store, services, radio, **body, confirm_new_network=True)
    assert store.writes == 1


def _key_set(thread: ThreadSettings | None) -> bool:
    assert thread is not None
    return thread.network_key_set


async def test_a_thread_key_left_out_is_kept_and_an_empty_one_is_the_default() -> None:
    files, services = _running_thread(), Services()
    await _configure(
        files, services, "2p4ghz", protocol="thread", thread=_thread(network_key=KEY), confirm_new_network=True
    )
    assert files.files["2p4ghz"].network_key == KEY
    assert _key_set(files.files["2p4ghz"].thread)

    result = await _configure(files, services, "2p4ghz", protocol="thread", thread=_thread(tx_power=5))
    assert files.files["2p4ghz"].network_key == KEY
    assert _key_set(result.mesh.thread)

    await _configure(
        files, services, "2p4ghz", protocol="thread", thread=_thread(network_key=""), confirm_new_network=True
    )
    assert files.files["2p4ghz"].network_key is None
    assert not _key_set(files.files["2p4ghz"].thread)


async def test_a_first_network_needs_no_confirming() -> None:
    files, services = Files(), Services()
    await _configure(files, services, "subghz", protocol="wisun", wisun=_wisun("Brand-New"))
    assert files.writes == 1


@pytest.mark.parametrize(
    ("radio", "body"),
    [
        ("subghz", {"protocol": "thread", "thread": _thread()}),
        ("2p4ghz", {"protocol": "wisun", "wisun": _wisun()}),
        ("subghz", {"protocol": "wisun"}),
        ("2p4ghz", {"protocol": "off", "wisun": _wisun()}),
    ],
)
async def test_a_protocol_the_radio_cannot_run_or_one_without_settings_is_refused(
    radio: str, body: dict[str, Any]
) -> None:
    files = Files()
    with pytest.raises(MeshUpdateInvalidError):
        await _configure(files, Services(), radio, **body)
    assert files.writes == 0


async def test_an_antenna_alone_is_a_change_that_restarts_the_radio_service() -> None:
    files, services = _running_thread(), Services()
    files.files["2p4ghz"] = replace(files.files["2p4ghz"], antenna="internal")
    result = await _configure(files, services, "2p4ghz", protocol="thread", thread=_thread(), antenna="external")
    assert files.writes == 1
    assert files.files["2p4ghz"].antenna == "external"
    assert services.restarted == ["thread"]
    assert services.gateway_restarts == 0
    assert result.mesh.antenna == "external"


async def test_the_antenna_is_kept_when_left_out_and_across_a_change_of_protocol() -> None:
    files, services = _running_thread(), Services()
    files.files["2p4ghz"] = replace(files.files["2p4ghz"], antenna="external")
    await _configure(files, services, "2p4ghz", protocol="off")
    assert files.files["2p4ghz"].antenna == "external"
    await _configure(files, services, "2p4ghz", protocol="thread", thread=_thread())
    assert files.files["2p4ghz"].antenna == "external"


async def test_an_antenna_for_a_radio_that_is_off_waits_for_it() -> None:
    files, services = Files(), Services()
    await _configure(files, services, "2p4ghz", protocol="off", antenna="external")
    assert files.files["2p4ghz"] == RadioFile(protocol="off", antenna="external")
    assert services.restarted == []


async def test_an_antenna_for_a_radio_with_no_switch_is_refused() -> None:
    files = _running_wisun()
    with pytest.raises(MeshUpdateInvalidError, match="no antenna switch"):
        await _configure(files, Services(), "subghz", protocol="wisun", wisun=_wisun(), antenna="internal")
    assert files.writes == 0


async def test_an_unknown_radio_is_not_found() -> None:
    with pytest.raises(MeshNotFoundError):
        await _configure(Files(), Services(), "5ghz", protocol="off")


async def test_a_radio_configured_at_setup_is_not_written() -> None:
    files = _running_wisun()
    files.configurable = False
    with pytest.raises(MeshNotConfigurableError):
        await _configure(files, Services(), "subghz", protocol="off")
    assert files.writes == 0


async def test_a_service_that_does_not_restart_leaves_the_gateway_running() -> None:
    files, services = Files(), Services(fail=True)
    with pytest.raises(RadioServiceRestartError):
        await _configure(files, services, "2p4ghz", protocol="thread", thread=_thread())
    assert files.files["2p4ghz"].protocol == "thread", "the file is written before the restart"
    assert services.gateway_restarts == 0


async def test_a_wisun_restart_holds_the_wsbrd_gate_until_the_service_is_back() -> None:
    gate = WsbrdGate()
    holders: list[str | None] = []

    class Watching(Services):
        async def restart(self, protocol: str) -> None:
            holders.append(gate.holder)
            await super().restart(protocol)

    files = _running_wisun()
    await configure_mesh(
        "subghz",
        MeshConfigUpdate(protocol="wisun", wisun=_wisun(tx_power=10)),
        files=files,
        services=Watching(),
        tuning=Tuning(),
        protocols=CORE,
        gate=gate,
    )
    assert holders == ["a mesh radio change"]
    assert not gate.is_held()


async def test_a_wisun_change_is_refused_while_another_wsbrd_operation_runs() -> None:
    gate = WsbrdGate()
    await gate.acquire("an RCP network reset")
    files, services = _running_wisun(), Services()
    with pytest.raises(WsbrdBusyError, match="an RCP network reset"):
        await configure_mesh(
            "subghz",
            MeshConfigUpdate(protocol="wisun", wisun=_wisun(tx_power=10)),
            files=files,
            services=services,
            tuning=Tuning(),
            protocols=CORE,
            gate=gate,
        )
    assert files.writes == 0
    assert services.restarted == []


async def test_a_thread_change_does_not_take_the_wsbrd_gate() -> None:
    gate = WsbrdGate()
    await gate.acquire("an RCP network reset")
    files, services = Files(), Services()
    await configure_mesh(
        "2p4ghz",
        MeshConfigUpdate(protocol="thread", thread=_thread()),
        files=files,
        services=services,
        tuning=Tuning(),
        protocols=CORE,
        gate=gate,
    )
    assert services.restarted == ["thread"]


async def test_the_gate_is_given_back_when_the_service_does_not_restart() -> None:
    gate = WsbrdGate()
    with pytest.raises(RadioServiceRestartError):
        await configure_mesh(
            "subghz",
            MeshConfigUpdate(protocol="wisun", wisun=_wisun(tx_power=10)),
            files=_running_wisun(),
            services=Services(fail=True),
            tuning=Tuning(),
            protocols=CORE,
            gate=gate,
        )
    assert not gate.is_held()


def test_the_list_has_every_radio_with_its_tuning() -> None:
    files, tuning = _running_wisun(), Tuning({"2p4ghz": MeshTuning(polling_interval=9)})
    meshes = list_meshes(files=files, tuning=tuning, protocols=CORE).meshes
    assert [(m.radio, m.protocol, m.protocols) for m in meshes] == [
        ("subghz", "wisun", ["wisun"]),
        ("2p4ghz", "off", ["thread"]),
    ]
    assert [(o.id, o.label, o.mesh) for o in meshes[0].protocol_options] == [("wisun", "Wi-SUN", True)]
    assert meshes[1].tuning.polling_interval == 9
    assert all(m.configurable for m in meshes)


def test_each_protocol_option_carries_its_tx_power_and_the_nodes_wisun_phy() -> None:
    (subghz, ghz24) = list_meshes(files=_running_wisun(), tuning=Tuning(), protocols=CORE).meshes
    (wisun,) = subghz.protocol_options
    (thread,) = ghz24.protocol_options

    assert wisun.tx_power is not None
    assert (wisun.tx_power.least, wisun.tx_power.default, wisun.tx_power.most) == (-10, 20, 16.9)
    assert wisun.node_wisun_phy is not None
    assert wisun.node_wisun_phy.model_dump(by_alias=True) == {
        "domain": "NA",
        "chanPlanId": 1,
        "phyModeId": 3,
        "size": "MEDIUM",
    }
    assert thread.tx_power is not None
    assert (thread.tx_power.least, thread.tx_power.default, thread.tx_power.most) == (-20, 10, 10)
    assert thread.node_wisun_phy is None


def test_a_protocol_that_names_no_tx_power_is_listed_with_none() -> None:
    (_, radio) = list_meshes(files=_running_thread(), tuning=Tuning(), protocols=WITH_ACME).meshes
    acme = radio.protocol_options[1]
    assert (acme.id, acme.tx_power, acme.node_wisun_phy) == ("acme", None, None)


# ── A protocol with no platform mesh ───────────────────────────────────


async def test_a_protocol_with_no_platform_mesh_is_listed_and_selected() -> None:
    files, services = _running_thread(), Services()
    (_, radio) = list_meshes(files=files, tuning=Tuning(), protocols=WITH_ACME).meshes
    assert radio.protocols == ["thread", "acme"]
    assert [(o.id, o.label, o.mesh) for o in radio.protocol_options] == [
        ("thread", "Thread", True),
        ("acme", "Acme", False),
    ]

    result = await _configure(files, services, "2p4ghz", WITH_ACME, protocol="acme")
    assert files.files["2p4ghz"].protocol == "acme"
    assert files.files["2p4ghz"].thread is not None, "the Thread network is kept"
    assert services.restarted == ["thread", "acme"], "the old protocol's service stops driving the radio first"
    assert services.gateway_restarts == 1, "the gateway stops the Thread mesh"
    assert result.mesh.protocol == "acme"
    assert "Acme" in result.message

    services.restarted.clear()
    await _configure(files, services, "2p4ghz", WITH_ACME, protocol="thread", thread=_thread())
    assert services.restarted == ["acme", "thread"]


async def test_a_protocol_nobody_registered_is_refused() -> None:
    files = Files()
    with pytest.raises(MeshUpdateInvalidError, match="cannot run acme"):
        await _configure(files, Services(), "2p4ghz", protocol="acme")
    assert files.writes == 0


async def test_a_restart_of_a_protocol_with_no_border_router_does_not_take_the_wsbrd_gate() -> None:
    gate = WsbrdGate()
    await gate.acquire("an RCP network reset")
    files, services = Files(), Services()
    await configure_mesh(
        "2p4ghz",
        MeshConfigUpdate(protocol="acme"),
        files=files,
        services=services,
        tuning=Tuning(),
        protocols=WITH_ACME,
        gate=gate,
    )
    assert services.restarted == ["acme"]


def test_tuning_is_saved_and_applied_to_the_running_mesh() -> None:
    applied: list[tuple[str, dict[str, Any]]] = []
    tuning = Tuning()
    saved = update_mesh_tuning(
        "2p4ghz",
        MeshTuningUpdate(polling_interval=20),
        radios=("subghz", "2p4ghz"),
        tuning=tuning,
        apply_live=lambda radio, values: applied.append((radio, values)),
    )
    assert saved.polling_interval == 20
    assert applied == [("2p4ghz", saved.model_dump(by_alias=False))]
    with pytest.raises(MeshNotFoundError):
        update_mesh_tuning("5ghz", MeshTuningUpdate(), radios=("subghz",), tuning=tuning, apply_live=lambda *_: None)


# ── A protocol that needs another firmware image ─────────────────────────────

#: A made-up protocol on the 2.4 GHz radio that needs its own image, as Zigbee does.
NCP = RadioProtocol(
    radio="2p4ghz", id="ncp", label="NCP", container="ncp-svc", border_router=None, firmware_image="ncp.gbl"
)
WITH_NCP = RadioProtocols((*CORE, NCP))


@dataclass
class Firmware:
    records: dict[str, RadioFirmware] = field(default_factory=dict)
    managed: bool = True

    def record(self, radio: str) -> RadioFirmware | None:
        return self.records.get(radio)


def _flashed(image: str, state: str = "ok") -> RadioFirmware:
    return RadioFirmware(image=image, state=state)  # type: ignore[arg-type]


async def _configure_with(files: Files, services: Services, firmware: Firmware, **body: Any) -> Any:
    return await configure_mesh(
        "2p4ghz",
        MeshConfigUpdate(**body),
        files=files,
        services=services,
        tuning=Tuning(),
        protocols=WITH_NCP,
        firmware=firmware,
    )


async def test_a_protocol_needing_another_image_leaves_the_services_to_the_host() -> None:
    files, services = _running_thread(), Services()
    firmware = Firmware({"2p4ghz": _flashed("wp2_mg24_rcp_ot.gbl")})
    result = await _configure_with(files, services, firmware, protocol="ncp")
    assert files.files["2p4ghz"].protocol == "ncp"
    assert services.restarted == []
    assert result.restarted == []
    assert services.gateway_restarts == 1
    assert "flashed with its NCP firmware" in result.message
    assert result.mesh.firmware == _flashed("wp2_mg24_rcp_ot.gbl")


async def test_a_radio_that_runs_the_image_already_restarts_as_before() -> None:
    files, services = _running_thread(), Services()
    firmware = Firmware({"2p4ghz": _flashed("ncp.gbl")})
    await _configure_with(files, services, firmware, protocol="ncp")
    assert services.restarted == ["thread", "ncp"]


@pytest.mark.parametrize(
    "record", [None, _flashed("ncp.gbl", "failed"), _flashed("ncp.gbl", "flashing")], ids=["none", "failed", "flashing"]
)
async def test_no_record_or_an_unfinished_flash_is_left_to_the_host(record: RadioFirmware | None) -> None:
    files, services = _running_thread(), Services()
    firmware = Firmware({"2p4ghz": record} if record is not None else {})
    await _configure_with(files, services, firmware, protocol="ncp")
    assert services.restarted == []


async def test_a_host_that_flashes_nothing_leaves_the_restarts_to_the_gateway() -> None:
    files, services = _running_thread(), Services()
    await _configure_with(files, services, Firmware(managed=False), protocol="ncp")
    assert services.restarted == ["thread", "ncp"]


async def test_turning_the_radio_off_or_changing_a_setting_flashes_nothing() -> None:
    files = Files()
    files.files["2p4ghz"] = RadioFile(protocol="ncp")
    firmware = Firmware()
    services = Services()
    await _configure_with(files, services, firmware, protocol="off")
    assert services.restarted == ["ncp"]
    services = Services()
    await _configure_with(files, services, firmware, protocol="off", antenna="external")
    assert services.restarted == []
    assert files.files["2p4ghz"].antenna == "external"


def test_the_list_carries_each_radios_firmware_where_the_host_flashes_it() -> None:
    files = Files()
    record = _flashed("ncp.gbl")
    managed = list_meshes(files=files, tuning=Tuning(), protocols=WITH_NCP, firmware=Firmware({"2p4ghz": record}))
    assert [m.firmware for m in managed.meshes] == [None, record]
    unmanaged = list_meshes(
        files=files, tuning=Tuning(), protocols=WITH_NCP, firmware=Firmware({"2p4ghz": record}, managed=False)
    )
    assert [m.firmware for m in unmanaged.meshes] == [None, None]
