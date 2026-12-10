# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""The in-memory firmware library holds each composed pack's mock firmware."""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from src.app import _init_firmware
from src.composition.demo import demo_registration


@pytest.mark.unit
async def test_the_library_holds_each_packs_mock_firmware(tmp_path) -> None:
    settings = MagicMock(DEV_USE_MOCK_FIRMWARE=True, FIRMWARE_TFTP_ROOT=str(tmp_path))
    board = SimpleNamespace(mock_firmware=(("chipa", "1.0", 65536), ("chipa", "1.1", 66000)), install_feature_set=None)
    pack = SimpleNamespace(
        mock_firmware=(("app", "buoy@1.2.0", 9000), ("chipa", "1.0", 1)),
        install_feature_set=None,
    )
    provider, *_ = await _init_firmware(
        MagicMock(), MagicMock(), MagicMock(), settings, MagicMock(), packs=[board, pack]
    )
    assert set(provider.get_available_versions("app")) == {"buoy@1.2.0"}
    # An entry the library already holds keeps the first pack's.
    assert provider._versions["chipa"]["1.0"]["size_bytes"] == 65536
    assert set(provider.get_available_versions("chipa")) == {"1.0", "1.1"}
    # The core seeds no board of its own.
    assert provider.get_available_versions("main") == []


@pytest.mark.unit
def test_the_reference_application_declares_its_board_images_and_sensor_bundle() -> None:
    from src.packs.demo.image_targets import WP2_MOCK_FIRMWARE

    assert demo_registration().mock_firmware == (*WP2_MOCK_FIRMWARE, ("app", "envsensor@0.3.0", 24000))
