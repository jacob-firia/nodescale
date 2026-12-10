# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Tracks decoded CoAP fget payload sizes per node against the
firmware's 1024-byte CBOR encoder buffer ceiling.

firmware/core/rpc_reply.h defines COAP_RPC_RESPONSE_BUFFER_SIZE, the
reply body limit, as 1024 bytes; responses larger than this produce 5.00
INTERNAL_SERVER_ERROR on the wire. This monitor catches the trend
before it triggers actual failures by recording the maximum observed
payload per node over a sliding 24-hour window.
"""
from collections import defaultdict

from src.core.observability.error_record import ErrorRecord
from src.core.observability.ports import ErrorStorePort
from src.core.observability.severity import Severity
from src.core.shared.clock import epoch

FIRMWARE_BUFFER_BYTES = 1024
WARN_THRESHOLD_BYTES = 819    # 80% of buffer
ALERT_THRESHOLD_BYTES = 972   # 95% of buffer
WINDOW_SEC = 86400.0          # 24-hour sliding window


class FgetPayloadMonitor:
    """Records per-node fget payload sizes; emits ErrorStore alerts
    when a node approaches the firmware CBOR encoder limit."""

    def __init__(self, error_store: ErrorStorePort) -> None:
        self._error_store = error_store
        # device_id → (max_bytes_observed, observed_at_epoch)
        self._observations: dict[str, tuple[int, float]] = {}
        # Tracks the last threshold reported per node to avoid spam.
        # Each value is "", "warn" or "alert".
        self._reported: dict[str, str] = defaultdict(str)

    def on_payload_decoded(self, device_id: str, payload_bytes: int) -> None:
        """Called after each successful fget decode with the raw payload size.

        Updates per-node maximum. Emits ErrorStore records on first
        threshold crossing within the rolling window.
        """
        now = epoch()
        prior = self._observations.get(device_id)
        if prior is None or payload_bytes > prior[0] or (now - prior[1]) > WINDOW_SEC:
            self._observations[device_id] = (payload_bytes, now)

        max_bytes = self._observations[device_id][0]
        prior_state = self._reported[device_id]

        if max_bytes >= ALERT_THRESHOLD_BYTES and prior_state != "alert":
            self._error_store.record(
                ErrorRecord(
                    timestamp=now,
                    error_code="fget_payload_near_limit",
                    severity=Severity.MEDIUM,
                    component="mesh.codec",
                    message=(
                        f"node={device_id} fget payload={max_bytes}B is >=95% of "
                        f"firmware {FIRMWARE_BUFFER_BYTES}B CBOR buffer; "
                        f"encoder overflow imminent"
                    ),
                )
            )
            self._reported[device_id] = "alert"
        elif max_bytes >= WARN_THRESHOLD_BYTES and prior_state == "":
            self._error_store.record(
                ErrorRecord(
                    timestamp=now,
                    error_code="fget_payload_growing",
                    severity=Severity.LOW,
                    component="mesh.codec",
                    message=(
                        f"node={device_id} fget payload={max_bytes}B is >=80% of "
                        f"firmware {FIRMWARE_BUFFER_BYTES}B CBOR buffer"
                    ),
                )
            )
            self._reported[device_id] = "warn"

    def stats(self) -> dict:
        """Return current state for the diag endpoint."""
        return {
            "firmware_buffer_bytes": FIRMWARE_BUFFER_BYTES,
            "warn_threshold_bytes": WARN_THRESHOLD_BYTES,
            "alert_threshold_bytes": ALERT_THRESHOLD_BYTES,
            "max_observed_payload_per_node": [
                {"device_id": nid, "bytes": b, "observed_at": ts}
                for nid, (b, ts) in self._observations.items()
            ],
        }
