# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""ProcessorState reboot/retry-transparency fields default to 'inactive'."""

import pytest

from src.core.firmware.firmware_state import ProcessorState, ProcessorStatus
from src.core.firmware.use_cases.rollout_constants import (
    REBOOT_GRACE_SEC,
    REBOOT_HIGH_PROGRESS_THRESHOLD,
)


@pytest.mark.unit
def test_reboot_fields_default_inactive() -> None:
    proc = ProcessorState(processor="main", target_version="1.5", status=ProcessorStatus.PENDING)
    assert proc.is_rebooting is False
    assert proc.reboot_grace_entered_at is None
    assert proc.next_retry_at is None


@pytest.mark.unit
def test_reboot_constants() -> None:
    assert REBOOT_GRACE_SEC == 300
    assert REBOOT_HIGH_PROGRESS_THRESHOLD == 80
