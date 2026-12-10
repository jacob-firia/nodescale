# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""The host's radio firmware records, as gateway-server reads them."""

from __future__ import annotations

import json
from typing import TYPE_CHECKING

import pytest

from src.infrastructure.radio.radio_firmware import NoRadioFirmware, RadioFirmwareRecords

if TYPE_CHECKING:
    from pathlib import Path

pytestmark = pytest.mark.unit


def _record(tmp_path: Path, radio: str, body: object) -> None:
    (tmp_path / "state").mkdir(exist_ok=True)
    (tmp_path / "state" / f"{radio}.json").write_text(body if isinstance(body, str) else json.dumps(body))


def test_a_host_with_the_images_flashes_the_radios(tmp_path: Path) -> None:
    records = RadioFirmwareRecords(tmp_path)
    assert not records.managed, "an empty folder (compose made it) is a gateway set up before the images"
    (tmp_path / "images.conf").write_text("2p4ghz thread wp2_mg24_rcp_ot.gbl\n")
    assert records.managed


def test_a_record_reads_as_its_image_state_and_error(tmp_path: Path) -> None:
    _record(
        tmp_path,
        "2p4ghz",
        {
            "image": "wp2_mg24_ncp_zb.gbl",
            "sha256": None,
            "state": "failed",
            "error": "no bootloader menu",
            "at": "2026-11-07T14:00:00+00:00",
        },
    )
    record = RadioFirmwareRecords(tmp_path).record("2p4ghz")
    assert record is not None
    assert (record.image, record.state, record.error) == ("wp2_mg24_ncp_zb.gbl", "failed", "no bootloader menu")
    assert record.at is not None
    assert record.at.year == 2026


@pytest.mark.parametrize("body", ["{half", {"image": "x.gbl", "state": "sideways"}, ["a list"]])
def test_no_record_or_a_bad_one_is_none(tmp_path: Path, body: object) -> None:
    records = RadioFirmwareRecords(tmp_path)
    assert records.record("2p4ghz") is None
    _record(tmp_path, "2p4ghz", body)
    assert records.record("2p4ghz") is None


def test_a_gateway_with_no_firmware_folder_flashes_nothing() -> None:
    none = NoRadioFirmware()
    assert not none.managed
    assert none.record("2p4ghz") is None
