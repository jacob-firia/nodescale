# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""ConnectivityEntity — transport metadata for a device.

Wraps connection-level stats (online/offline, poll counts, RSSI) into
a frozen value object.  Unlike other entities in this package, this does
not map to a firmware feature set — it represents Gateway-side transport
state collected during CoAP polling.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class ConnectivityEntity:
    """Immutable snapshot of a device's transport-level state."""

    status: str  # "online" | "offline" | "unknown"
    poll_count: int
    response_count: int
    failed_polls: int
    last_seen: float | None
    uri: str | None
    rssi: int

    @property
    def is_online(self) -> bool:
        return self.status == "online"

    @property
    def is_offline(self) -> bool:
        return self.status == "offline"

    @property
    def poll_success_rate(self) -> float:
        if self.poll_count == 0:
            return 0.0
        return self.response_count / self.poll_count

    @classmethod
    def from_raw(
        cls,
        *,
        status: str,
        poll_count: int,
        response_count: int,
        failed_polls: int,
        last_seen: float | None,
        uri: str | None,
        rssi: int,
    ) -> ConnectivityEntity:
        return cls(
            status=status,
            poll_count=poll_count,
            response_count=response_count,
            failed_polls=failed_polls,
            last_seen=last_seen,
            uri=uri,
            rssi=rssi,
        )
