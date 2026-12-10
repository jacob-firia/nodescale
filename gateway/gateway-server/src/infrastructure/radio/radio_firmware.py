# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""What the host flashed each radio with (``RadioFirmwarePort``), read from its records.

A two-radio gateway set up with the radio images has them, their
``images.conf`` and the unit that flashes them in ``/opt/gateway/firmware/``,
mounted here read-only at ``RADIO_FIRMWARE_DIR``. The host's flashing unit
keeps one record per radio there, ``state/<radio>.json``: the image's name and sha256, its
state (``flashing``, ``ok`` or ``failed``), a failed flash's error, and when.
A record that does not parse reads as none: the next flash rewrites it.
"""

from __future__ import annotations

import json
import logging
from typing import TYPE_CHECKING

from pydantic import ValidationError

from src.core.gateway.use_cases.schemas.mesh_config_schemas import RadioFirmware

if TYPE_CHECKING:
    from pathlib import Path

log = logging.getLogger(__name__)


class RadioFirmwareRecords:
    """The host's radio firmware records under ``firmware_dir``."""

    def __init__(self, firmware_dir: Path) -> None:
        self._dir = firmware_dir

    @property
    def managed(self) -> bool:
        # Setup installs images.conf with the images and the unit; a gateway
        # set up before them has an empty folder, which compose made.
        return (self._dir / "images.conf").is_file()

    def record(self, radio: str) -> RadioFirmware | None:
        path = self._dir / "state" / f"{radio}.json"
        try:
            raw = json.loads(path.read_text())
        except FileNotFoundError:
            return None
        except (OSError, ValueError) as exc:
            log.warning("Radio %s: its firmware record %s is unreadable: %s", radio, path, exc)
            return None
        try:
            return RadioFirmware.model_validate(raw)
        except ValidationError as exc:
            log.warning("Radio %s: its firmware record %s is not one: %s", radio, path, exc)
            return None


class NoRadioFirmware:
    """A gateway whose host flashes no radio: a single-radio gateway, or a process with no firmware folder."""

    managed = False

    def record(self, radio: str) -> RadioFirmware | None:  # noqa: ARG002 - the port's signature
        return None
