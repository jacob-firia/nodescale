# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Tests for firmware update Pydantic schemas."""

import pytest
from pydantic import ValidationError


@pytest.mark.unit
class TestFirmwareSchemas:
    """Tests for firmware Pydantic schemas."""

    def test_firmware_info_response(self) -> None:
        """Test FirmwareInfo schema."""
        from src.core.firmware.use_cases.schemas.firmware_responses import FirmwareInfo

        info = FirmwareInfo(
            processor="main",
            version="1.1",
            filename="main-v1_1.gbl",
            size_bytes=412000,
        )
        assert info.processor == "main"
        assert info.version == "1.1"
        assert info.filename == "main-v1_1.gbl"
        assert info.size_bytes == 412000

    def test_firmware_info_optional_size(self) -> None:
        """Test FirmwareInfo allows optional size_bytes."""
        from src.core.firmware.use_cases.schemas.firmware_responses import FirmwareInfo

        info = FirmwareInfo(
            processor="coproc",
            version="2.0",
            filename="coproc-v2_0.gbl",
        )
        assert info.size_bytes is None

    def test_available_firmware_response(self) -> None:
        """Test AvailableFirmwareResponse schema."""
        from src.core.firmware.use_cases.schemas.firmware_responses import (
            AvailableFirmwareResponse,
            FirmwareInfo,
        )

        response = AvailableFirmwareResponse(
            firmware=[
                FirmwareInfo(
                    processor="main",
                    version="1.0",
                    filename="main-v1_0.gbl",
                ),
                FirmwareInfo(
                    processor="main",
                    version="1.1",
                    filename="main-v1_1.gbl",
                    size_bytes=412000,
                ),
            ]
        )
        assert len(response.firmware) == 2

    def test_create_rollout_request_validation(self) -> None:
        """Test CreateRolloutRequest validation."""
        from src.api.schemas import CreateRolloutRequest

        request = CreateRolloutRequest(
            node_ids=["node-001", "node-002"],
            firmware_targets={"main": "1.5"},
        )
        assert len(request.node_ids) == 2
        assert request.firmware_targets == {"main": "1.5"}

    def test_create_rollout_request_empty_node_list(self) -> None:
        """Test CreateRolloutRequest rejects empty node list."""
        from src.api.schemas import CreateRolloutRequest

        with pytest.raises(ValidationError):
            CreateRolloutRequest(
                node_ids=[],
                firmware_targets={"main": "1.5"},
            )
