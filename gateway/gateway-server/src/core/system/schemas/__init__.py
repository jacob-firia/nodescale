# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""System schemas package."""

from .host_network import (
    DnsConfig,
    HostNetworkConfig,
    HostNetworkInfo,
    NetworkInterface,
    TimeSyncStatus,
)

__all__ = [
    "DnsConfig",
    "HostNetworkConfig",
    "HostNetworkInfo",
    "NetworkInterface",
    "TimeSyncStatus",
]
