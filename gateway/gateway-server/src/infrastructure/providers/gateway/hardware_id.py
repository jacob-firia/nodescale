# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Hardware-based gateway identification."""

import logging

import machineid

log = logging.getLogger(__name__)


def get_hardware_id() -> str:
    """Get the machine's unique identifier.

    Uses py-machineid which reads /etc/machine-id on Linux.
    This value is stable across reboots and container restarts.

    Returns:
        Machine ID string (typically 32-char hex on Linux).
    """
    raw_id = machineid.id()
    log.debug("Hardware ID: %s", raw_id)
    return raw_id


def get_gateway_serial(dev_override: str | None = None) -> str:
    """Get gateway serial number.

    Priority:
    1. dev_override if provided (non-empty string)
    2. Auto-generated hardware ID

    Args:
        dev_override: Optional development override (DEV_GATEWAY_SITE_NAME).

    Returns:
        Gateway serial number for cloud registration.
    """
    if dev_override:
        log.info("Using dev override for gateway serial: %s", dev_override)
        return dev_override

    hardware_id = get_hardware_id()
    log.info("Using hardware-based gateway serial: %s", hardware_id)
    return hardware_id
