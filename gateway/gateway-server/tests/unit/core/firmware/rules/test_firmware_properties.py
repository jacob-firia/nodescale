# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Tests for firmware property accessor and validation."""

import pytest


@pytest.mark.unit
def test_firmware_properties_main() -> None:
    """Verify the main (main SoC) firmware property accessors."""
    from src.core.firmware.rules.firmware_properties import get_firmware_properties

    fw_props = get_firmware_properties("main")
    assert fw_props.current == "fwMainCur"
    assert fw_props.target == "fwMainSet"
    assert fw_props.progress == "fwMainPct"


@pytest.mark.unit
def test_firmware_properties_coproc() -> None:
    """Verify coproc firmware property accessors."""
    from src.core.firmware.rules.firmware_properties import get_firmware_properties

    fw_props = get_firmware_properties("coproc")
    assert fw_props.current == "fwCoprocCur"
    assert fw_props.target == "fwCoprocSet"
    assert fw_props.progress == "fwCoprocPct"


@pytest.mark.unit
def test_firmware_properties_unknown_processor() -> None:
    """Verify proper error for unknown processor."""
    from src.core.firmware.rules.firmware_properties import get_firmware_properties

    with pytest.raises(ValueError, match="Unknown processor"):
        get_firmware_properties("unknown")
