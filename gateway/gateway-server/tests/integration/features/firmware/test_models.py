# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Tests for firmware update database models.

Per-device tasks are tracked in memory only, so there is no task model; a
FirmwareRollout orchestrates an update across processors.

The tests are in focused modules:
- test_models_batch.py: FirmwareUpdateBatch tests
- test_models_rollout.py: FirmwareRollout tests
- test_models_relationships.py: Rollout/Batch relationship tests
"""

# Re-export the test classes so this module still collects them.
from tests.integration.features.firmware.test_models_batch import TestFirmwareUpdateBatchModel
from tests.integration.features.firmware.test_models_relationships import TestRolloutBatchRelationship
from tests.integration.features.firmware.test_models_rollout import TestFirmwareRolloutModel

__all__ = [
    "TestFirmwareRolloutModel",
    "TestFirmwareUpdateBatchModel",
    "TestRolloutBatchRelationship",
]
