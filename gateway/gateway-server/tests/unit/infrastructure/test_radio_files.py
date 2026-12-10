# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""The radio files, as gateway-server reads and writes them for the radio services."""

from __future__ import annotations

import stat
from dataclasses import replace
from typing import TYPE_CHECKING
from unittest.mock import MagicMock

import pytest

from src.core.gateway.use_cases.schemas.mesh_config_schemas import RadioFile, ThreadSettings, WisunSettings
from src.infrastructure.radio.radio_files import RadioFileStore, SetupRadios, core_radio_protocols
from src.mesh.border_router.radios import (
    RadioConfig,
    RadioProtocol,
    RadioProtocols,
    read_radio_config,
    write_radio_config,
)

if TYPE_CHECKING:
    from pathlib import Path

pytestmark = pytest.mark.unit

KEY = "ffeeddccbbaa99887766554433221100"
CORE = tuple(core_radio_protocols(openthread_container="openthread"))
#: A made-up protocol the 2.4 GHz radio runs with no platform mesh, with a key of its own.
ACME = RadioProtocol(
    radio="2p4ghz", id="acme", label="Acme", container="acme", border_router=None, defaults={"ACME_CHANNEL": "25"}
)


def _store(radio_dir: Path, *extra: RadioProtocol) -> RadioFileStore:
    return RadioFileStore(radio_dir, RadioProtocols((*CORE, *extra)))


def test_a_wisun_file_reads_as_its_settings(tmp_path: Path) -> None:
    (tmp_path / "subghz.conf").write_text(
        "PROTOCOL=wisun\nNETWORK_NAME=Lab-Net-1\nDOMAIN=eu\nSIZE=S\nCHAN_PLAN_ID=32\nPHY_MODE_ID=0x05\n"
        "TX_POWER=10\nENABLE_LFN=false\n"
    )
    radio_file = _store(tmp_path).read("subghz")
    assert radio_file.protocol == "wisun"
    assert radio_file.wisun == WisunSettings(
        network_name="Lab-Net-1",
        domain="EU",
        size="SMALL",
        chan_plan_id=32,
        phy_mode_id=5,
        tx_power=10,
        enable_lfn=False,
    )
    assert radio_file.thread is None


def test_a_setting_a_file_leaves_out_is_the_radio_services_default(tmp_path: Path) -> None:
    (tmp_path / "subghz.conf").write_text("PROTOCOL=wisun\nNETWORK_NAME=Lab-Net-1\n")
    assert _store(tmp_path).read("subghz").wisun == WisunSettings(network_name="Lab-Net-1")


def test_one_bad_value_keeps_the_rest(tmp_path: Path) -> None:
    (tmp_path / "subghz.conf").write_text(
        "PROTOCOL=wisun\nNETWORK_NAME=n\nCHAN_PLAN_ID=lots\nDOMAIN=north\nTX_POWER=7\n"
    )
    wisun = _store(tmp_path).read("subghz").wisun
    assert wisun is not None
    assert (wisun.chan_plan_id, wisun.domain, wisun.tx_power) == (1, "NA", 7)


def test_a_thread_file_reads_as_its_settings_and_hides_its_key(tmp_path: Path) -> None:
    (tmp_path / "2p4ghz.conf").write_text(
        f"PROTOCOL=thread\nNETWORK_NAME=Lab-Net-1\nCHANNELS=11 26\nPANID=0x1234\nNETWORK_KEY={KEY}\n"
    )
    radio_file = _store(tmp_path).read("2p4ghz")
    assert radio_file.thread == ThreadSettings(
        network_name="Lab-Net-1", channels=[11, 26], pan_id=0x1234, network_key_set=True
    )
    assert radio_file.network_key == KEY
    assert KEY not in radio_file.thread.model_dump_json()


def test_no_file_and_no_name_is_a_radio_with_no_network(tmp_path: Path) -> None:
    store = _store(tmp_path)
    assert store.read("2p4ghz") == RadioFile(antenna="internal")
    (tmp_path / "2p4ghz.conf").write_text("PROTOCOL=thread\n")
    assert store.read("2p4ghz") == RadioFile(protocol="thread", antenna="internal")


def test_a_protocol_the_radio_cannot_run_reads_as_off(tmp_path: Path) -> None:
    (tmp_path / "subghz.conf").write_text("PROTOCOL=thread\nNETWORK_NAME=n\n")
    assert _store(tmp_path).read("subghz").protocol == "off"


def test_a_protocol_with_no_platform_mesh_is_read_and_written(tmp_path: Path) -> None:
    (tmp_path / "2p4ghz.conf").write_text("PROTOCOL=thread\nNETWORK_NAME=T\n")
    store = _store(tmp_path, ACME)
    store.write("2p4ghz", replace(store.read("2p4ghz"), protocol="acme"))
    config = read_radio_config(tmp_path, "2p4ghz")
    assert config.protocol == "acme"
    assert config.settings["ACME_CHANNEL"] == "25", "its default is written"
    assert config.settings["NETWORK_NAME"] == "T", "the Thread network is kept for when the radio runs it again"
    radio_file = store.read("2p4ghz")
    assert radio_file.protocol == "acme"
    assert radio_file.thread is not None

    (tmp_path / "2p4ghz.conf").write_text("PROTOCOL=acme\nACME_CHANNEL=11\n")
    store.write("2p4ghz", store.read("2p4ghz"))
    assert read_radio_config(tmp_path, "2p4ghz").settings["ACME_CHANNEL"] == "11", "a value it holds is kept"
    assert _store(tmp_path).read("2p4ghz").protocol == "off", "unregistered, it is a protocol the radio cannot run"


def test_a_write_without_thread_settings_keeps_the_tx_power_another_protocol_reads(tmp_path: Path) -> None:
    # A Zigbee gateway: it reads TX_POWER too, and its file holds no Thread network.
    (tmp_path / "2p4ghz.conf").write_text("PROTOCOL=acme\nACME_CHANNEL=25\nTX_POWER=8\nANTENNA=external\n")
    store = _store(tmp_path, ACME)
    radio_file = store.read("2p4ghz")
    assert radio_file.thread is None
    store.write("2p4ghz", replace(radio_file, antenna="internal"))
    assert read_radio_config(tmp_path, "2p4ghz").settings == {
        "ACME_CHANNEL": "25",
        "TX_POWER": "8",
        "ANTENNA": "internal",
    }


def test_a_written_file_is_what_the_radio_services_read(tmp_path: Path) -> None:
    store = _store(tmp_path)
    store.write(
        "subghz",
        RadioFile(protocol="wisun", wisun=WisunSettings(network_name="Lab Net", phy_mode_id=3, tx_power=-2)),
    )
    assert (tmp_path / "subghz.conf").read_text() == (
        "PROTOCOL=wisun\nNETWORK_NAME=Lab Net\nDOMAIN=NA\nSIZE=MEDIUM\nCHAN_PLAN_ID=1\nPHY_MODE_ID=0x03\n"
        "ENABLE_LFN=true\nTX_POWER=-2\n"
    )
    store.write(
        "2p4ghz",
        RadioFile(
            protocol="thread",
            thread=ThreadSettings(network_name="T", channels=[15, 20], pan_id=0xBEEF, network_key_set=True),
            network_key=KEY,
        ),
    )
    assert (tmp_path / "2p4ghz.conf").read_text() == (
        f"PROTOCOL=thread\nNETWORK_NAME=T\nCHANNELS=15 20\nPANID=0xbeef\nNETWORK_KEY={KEY}\n"
    )
    assert stat.S_IMODE((tmp_path / "2p4ghz.conf").stat().st_mode) == 0o600, "it can hold a network key"
    assert sorted(p.name for p in tmp_path.iterdir()) == ["2p4ghz.conf", "subghz.conf"], "no temporary file is left"


def test_a_setting_put_there_by_hand_is_kept(tmp_path: Path) -> None:
    (tmp_path / "2p4ghz.conf").write_text("# set by hand\nPROTOCOL=thread\nNETWORK_NAME=T\nCHANNEL=25\nPANID=0x1\n")
    store = _store(tmp_path)
    store.write("2p4ghz", RadioFile(protocol="off", thread=ThreadSettings(network_name="T")))
    config = read_radio_config(tmp_path, "2p4ghz")
    assert config.protocol == "off"
    assert config.settings == {"CHANNEL": "25", "NETWORK_NAME": "T", "CHANNELS": "15 20 25"}


def test_the_2p4ghz_radio_names_its_antenna_internal_unless_its_file_says_external(tmp_path: Path) -> None:
    store = _store(tmp_path)
    assert store.read("2p4ghz").antenna == "internal", "no file"
    (tmp_path / "2p4ghz.conf").write_text("PROTOCOL=thread\nNETWORK_NAME=T\n")
    assert store.read("2p4ghz").antenna == "internal", "no ANTENNA"
    (tmp_path / "2p4ghz.conf").write_text("PROTOCOL=thread\nNETWORK_NAME=T\nANTENNA=external\n")
    assert store.read("2p4ghz").antenna == "external"


def test_an_antenna_the_radio_service_does_not_know_is_internal(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    (tmp_path / "2p4ghz.conf").write_text("PROTOCOL=thread\nNETWORK_NAME=T\nANTENNA=U.FL\n")
    store = _store(tmp_path)
    assert store.read("2p4ghz").antenna == "internal"
    assert "ANTENNA='U.FL'" in caplog.text


def test_a_radio_with_no_antenna_switch_has_no_antenna(tmp_path: Path) -> None:
    (tmp_path / "subghz.conf").write_text("PROTOCOL=wisun\nNETWORK_NAME=n\nANTENNA=external\n")
    store = _store(tmp_path)
    assert store.read("subghz").antenna is None


def test_the_antenna_is_written_and_read_back(tmp_path: Path) -> None:
    store = _store(tmp_path)
    radio_file = RadioFile(protocol="thread", thread=ThreadSettings(network_name="T"), antenna="external")
    store.write("2p4ghz", radio_file)
    assert "ANTENNA=external\n" in (tmp_path / "2p4ghz.conf").read_text()
    assert store.read("2p4ghz") == radio_file


def test_the_antenna_is_the_radios_whatever_it_runs(tmp_path: Path) -> None:
    (tmp_path / "2p4ghz.conf").write_text("PROTOCOL=thread\nNETWORK_NAME=T\nANTENNA=external\n")
    store = _store(tmp_path)
    store.write("2p4ghz", RadioFile(protocol="off", thread=ThreadSettings(network_name="T")))
    assert read_radio_config(tmp_path, "2p4ghz").settings["ANTENNA"] == "external", "a file left without one keeps it"
    off = store.read("2p4ghz")
    assert (off.protocol, off.antenna) == ("off", "external")
    store.write("2p4ghz", RadioFile(protocol="off", antenna="internal"))
    assert store.read("2p4ghz").antenna == "internal"


def test_a_value_with_a_line_break_is_never_written(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="line break"):
        write_radio_config(tmp_path, RadioConfig(radio="subghz", protocol="wisun", settings={"NETWORK_NAME": "a\nB=c"}))
    assert not (tmp_path / "subghz.conf").exists()


def test_a_gateway_configured_at_setup_reports_its_running_mesh_read_only() -> None:
    mesh = MagicMock(radio="subghz", technology="wisun")
    radios = SetupRadios([mesh])
    assert not radios.configurable
    assert radios.radios() == ("subghz",)
    assert radios.read("subghz") == RadioFile(protocol="wisun")
    with pytest.raises(PermissionError):
        radios.write("subghz", RadioFile())


#: A single-radio gateway's wsbrd.conf (deploy/wsbrd/config/wsbrd.conf), naming a lab network.
SUBGHZ_WSBRD_CONF = """\
uart_device = /dev/ttyACM0
network_name = Lab-Net-1   # the lab's network
size = MEDIUM
domain = NA
chan_plan_id = 1
phy_mode_id = 0x03
tx_power = 20
"""


def test_a_wisun_radio_configured_at_setup_reports_the_network_wsbrd_conf_names() -> None:
    """The mesh card read an empty name while the Wi-SUN card, reading wsbrd.conf, read Lab-Net-1."""
    mesh = MagicMock(radio="subghz", technology="wisun")
    radios = SetupRadios([mesh], wisun_conf=lambda: SUBGHZ_WSBRD_CONF)
    assert radios.read("subghz") == RadioFile(
        protocol="wisun",
        wisun=WisunSettings(
            network_name="Lab-Net-1", size="MEDIUM", domain="NA", chan_plan_id=1, phy_mode_id=3, tx_power=20
        ),
    )


def test_a_wsbrd_conf_value_that_will_not_read_keeps_the_network_name() -> None:
    mesh = MagicMock(radio="subghz", technology="wisun")
    conf = "network_name = Lab-Net-1\nphy_mode_id = fast\ntx_power = 99\n"
    wisun = SetupRadios([mesh], wisun_conf=lambda: conf).read("subghz").wisun
    assert wisun is not None
    assert (wisun.network_name, wisun.phy_mode_id, wisun.tx_power) == ("Lab-Net-1", 3, None)


@pytest.mark.parametrize(("written", "size"), [("XLARGE", "XLARGE"), ("xl", "XLARGE"), ("CERT", "CERT"), ("A", "AUTO")])
def test_every_size_wsbrd_runs_reads_as_itself(written: str, size: str) -> None:
    """The mesh card shows the size the Wi-SUN card does, XLARGE and CERT included."""
    mesh = MagicMock(radio="subghz", technology="wisun")
    conf = f"network_name = Lab-Net-1\nsize = {written}\n"
    wisun = SetupRadios([mesh], wisun_conf=lambda: conf).read("subghz").wisun
    assert wisun is not None
    assert wisun.size == size


def test_a_radio_file_size_in_wsbrds_short_form_reads_as_wsbrd_reads_it(tmp_path: Path) -> None:
    (tmp_path / "subghz.conf").write_text("PROTOCOL=wisun\nNETWORK_NAME=Lab-Net-1\nSIZE=XL\n")
    store = RadioFileStore(tmp_path, RadioProtocols(CORE))
    wisun = store.read("subghz").wisun
    assert wisun is not None
    assert wisun.size == "XLARGE"


def test_the_mesh_settings_take_only_a_size_wsbrd_runs() -> None:
    assert WisunSettings(network_name="Lab-Net-1", size="XLARGE").size == "XLARGE"
    with pytest.raises(ValueError, match="size"):
        WisunSettings(network_name="Lab-Net-1", size="HUGE")  # type: ignore[arg-type]


def test_no_readable_wsbrd_conf_or_no_name_reports_the_protocol_alone() -> None:
    mesh = MagicMock(radio="subghz", technology="wisun")
    assert SetupRadios([mesh], wisun_conf=lambda: None).read("subghz") == RadioFile(protocol="wisun")
    assert SetupRadios([mesh], wisun_conf=lambda: "size = SMALL\n").read("subghz") == RadioFile(protocol="wisun")


def test_a_thread_radio_configured_at_setup_never_reads_wsbrd_conf() -> None:
    mesh = MagicMock(radio="2p4ghz", technology="thread")
    read = MagicMock(return_value=SUBGHZ_WSBRD_CONF)
    assert SetupRadios([mesh], wisun_conf=read).read("2p4ghz") == RadioFile(protocol="thread")
    read.assert_not_called()
