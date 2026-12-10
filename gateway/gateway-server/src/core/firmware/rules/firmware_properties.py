# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""The ``node`` set's properties for one image target, by role.

Each target's properties come from the product's image-target table
(``src.core.firmware.rules.image_targets``): its current version, its goal, its
download progress, its reported state and error, and, for the chip the node's
core runs on, the version it holds armed and the commit word.
"""

from src.core.firmware.rules.image_targets import IMAGE_TARGETS, ImageTargetProperties


class FirmwareProperties:
    """One target's property names."""

    def __init__(self, processor: str):
        target = IMAGE_TARGETS.get(processor)
        if target is None:
            raise ValueError(f"Unknown processor '{processor}'. Valid options: {list(IMAGE_TARGETS.ids())}")
        self.processor = processor
        self._props: ImageTargetProperties = target.properties

    @property
    def current(self) -> str:
        """Property name for current firmware version."""
        return self._props.current

    @property
    def target(self) -> str:
        """Property name for target firmware version."""
        return self._props.goal

    @property
    def progress(self) -> str:
        """Property name for download progress."""
        return self._props.progress

    @property
    def commit(self) -> str | None:
        """Property name for the commit signal, or None for a target with no
        commit (a fed chip applies its image at once)."""
        return self._props.commit

    @property
    def state(self) -> str:
        """Property name for the reported OTA state (fw_ota_state_t)."""
        return self._props.state

    @property
    def error(self) -> str:
        """Property name for the reported OTA failure reason (fw_ota_err_t)."""
        return self._props.error

    @property
    def armed(self) -> str | None:
        """Property name for the armed-image version, or None for a target with
        no armed hold (a fed chip)."""
        return self._props.armed


def get_firmware_properties(processor: str) -> FirmwareProperties:
    """Get firmware property names for an image target.

    Raises:
        ValueError: If no installed image target has this id.
    """
    return FirmwareProperties(processor)
