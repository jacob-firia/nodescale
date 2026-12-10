# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Non-invasive observability decorators for mesh network logging.

This module provides decorator-based logging that doesn't require modifying
core business logic. Loggers are attached as attributes and checked by decorators.

Usage:
    class CoAPRPC:
        def __init__(self):
            self.traffic_logger = CoAPTrafficLogger(...)

        @log_coap_rpc
        async def send_rpc(self, destination_uri, func_name, args, ...):
            # Clean business logic with NO logging calls
            ...
"""

import logging
import time
from functools import wraps
from typing import Any

import cbor2

log = logging.getLogger(__name__)


def log_coap_rpc(func: Any) -> Any:
    """Decorator to log CoAP RPC calls without modifying method body.

    Expects self to have a 'traffic_logger' attribute (or None).
    If traffic_logger exists and is enabled, logs request/response/timeout/error.

    Args:
        func: Async method to wrap (should be CoAPRPC.send_rpc or similar)

    Returns:
        Wrapped async method with automatic logging
    """

    @wraps(func)
    async def wrapper(
        self: Any, destination_uri: str, func_name: str, args: list[Any], *extra_args: Any, **kwargs: Any
    ) -> Any:
        # Check if traffic logging is enabled
        traffic_logger = getattr(self, "traffic_logger", None)
        enabled = traffic_logger and getattr(traffic_logger, "enabled", False)

        # Pre-call logging
        if enabled:
            assert traffic_logger is not None
            # Estimate payload size for request logging

            payload = cbor2.dumps([func_name, args])

            has_desired = False
            if args and len(args) > 0 and isinstance(args[0], dict):
                has_desired = True

            traffic_logger.log_request(
                uri=destination_uri,
                func_name=func_name,
                args=args,
                args_size=len(payload),
                has_desired_props=has_desired,
            )

        # Execute wrapped method with timing
        start_time = time.time()

        try:
            result = await func(self, destination_uri, func_name, args, *extra_args, **kwargs)
        except Exception as e:
            # Post-call logging (error)
            if enabled:
                error_str = str(e)

                # Check if this is a timeout
                assert traffic_logger is not None
                if "TimeoutError" in str(type(e)):
                    latency_ms = (time.time() - start_time) * 1000
                    traffic_logger.log_timeout(uri=destination_uri, func_name=func_name, timeout_ms=latency_ms)
                else:
                    # Other network error
                    traffic_logger.log_error(
                        uri=destination_uri,
                        func_name=func_name,
                        error_type="network_error",
                        error_message=error_str,
                    )

            # Re-raise the exception
            raise
        else:
            # Post-call logging (success)
            if enabled:
                assert traffic_logger is not None
                latency_ms = (time.time() - start_time) * 1000

                # Estimate response size
                response_size = 0
                if result is not None:
                    response_size = len(cbor2.dumps(result))

                traffic_logger.log_response(
                    uri=destination_uri,
                    func_name=func_name,
                    response_code="CONTENT" if result else "NO_CONTENT",
                    payload_size=response_size,
                    latency_ms=latency_ms,
                    decoded_response=result if isinstance(result, dict) else None,
                )

            return result

    return wrapper


def track_poll_performance(func: Any) -> Any:
    """Decorator to track mesh polling performance metrics and command lifecycle.

    Expects self to have 'performance_monitor' and 'traffic_logger' attributes (or None).
    If enabled, records poll metrics and command lifecycle (send → ack).

    Command lifecycle tracking:
    - log_command_sent: When command is included in poll (before RPC call)
    - log_command_ack: When node acknowledges command (after successful response)
    - Measures queue-to-ack latency using node_twin._command_queue_time

    Note: Command queueing happens outside the poll cycle (in business layer),
    so we can't log it here without invasive changes. Instead, the 'has_desired'
    flag in request logs indicates when commands are queued.

    Args:
        func: Async method to wrap (should be MeshGateway.poll_node)

    Returns:
        Wrapped async method with automatic performance tracking and command logging
    """

    @wraps(func)
    async def wrapper(self: Any, node_twin: Any, **kwargs: Any) -> Any:
        # Check if performance tracking is enabled
        perf_monitor = getattr(self, "performance_monitor", None)
        perf_enabled = perf_monitor and getattr(perf_monitor, "enabled", False)

        # Check if traffic logging is enabled (for command lifecycle)
        traffic_logger = getattr(self, "traffic_logger", None)
        traffic_enabled = traffic_logger and getattr(traffic_logger, "enabled", False)

        # Track command lifecycle for logging (using Digital Twin sync manager)
        pending_data = node_twin._sync_manager.get_pending_desired_data()
        has_pending_command = bool(pending_data)
        command_queue_time = node_twin._sync_manager.get_earliest_queue_time() if has_pending_command else None
        desired_data = pending_data if has_pending_command else None

        # Estimate request size if command is pending
        request_size = 0
        if has_pending_command:
            request_size = len(cbor2.dumps(["get", [desired_data]]))

        # Log command being sent (if traffic logging enabled)
        if traffic_enabled and has_pending_command and desired_data:
            assert traffic_logger is not None
            for feature_set, properties in desired_data.items():
                traffic_logger.log_command_sent(
                    uri=node_twin.uri,
                    node_id=node_twin.mac,
                    feature_set=feature_set,
                    properties=properties,
                )

        # Execute wrapped method with timing
        start_time = time.time()
        success = False
        result = None

        try:
            result = await func(self, node_twin, **kwargs)
            # `poll_node` handles its own failures: a timeout or a transport
            # error is logged, recorded on the node, and returned as None —
            # only CancelledError is allowed to propagate. So "did not raise"
            # is not the same as "the poll worked", and reading it that way
            # made three numbers lie at once: success_rate sat at 100% by
            # construction, NodeMetrics.timeouts was permanently 0, and —
            # because the latency sample below is taken whenever `success` is
            # true — every timeout contributed its full rpc_timeout wall time
            # to p50/p95/p99, inflating the percentiles by exactly the
            # failures they should exclude. The returned payload is the
            # honest signal: a poll that brought nothing back did not succeed.
            success = result is not None

        except Exception:
            success = False
            raise

        finally:
            # Post-call performance tracking
            if perf_enabled:
                assert perf_monitor is not None
                latency_ms = (time.time() - start_time) * 1000 if success else None

                # Estimate response size
                response_size = 0
                if success and result is not None and isinstance(result, dict):
                    response_size = len(cbor2.dumps(result))

                # Record poll metrics
                perf_monitor.record_poll(
                    node_uri=node_twin.uri,
                    success=success,
                    latency_ms=latency_ms,
                    request_size=request_size if request_size > 0 else None,
                    response_size=response_size if response_size > 0 else None,
                )

                # Track command lifecycle if applicable
                if success and has_pending_command and command_queue_time:
                    queue_to_ack_ms = (time.time() - command_queue_time) * 1000
                    perf_monitor.record_command(
                        node_uri=node_twin.uri,
                        queue_to_ack_ms=queue_to_ack_ms,
                    )

            # Log command acknowledgment (if traffic logging enabled)
            if traffic_enabled and success and has_pending_command and command_queue_time and desired_data:
                assert traffic_logger is not None
                queue_to_ack_ms = (time.time() - command_queue_time) * 1000
                for feature_set, properties in desired_data.items():
                    # Extract acknowledged state from result if available
                    ack_state = result.get(feature_set, {}) if isinstance(result, dict) else None

                    traffic_logger.log_command_ack(
                        uri=node_twin.uri,
                        node_id=node_twin.mac,
                        feature_set=feature_set,
                        latency_ms=queue_to_ack_ms,
                        properties_sent=properties,
                        acknowledged_state=ack_state,
                    )

        # Return result or re-raise exception
        if success:
            return result
        return None

    return wrapper
