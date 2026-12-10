# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""The outbound connector: the gateway's heartbeat and alarm events, pushed to a receiver the owner runs.

A gateway reports to whoever operates it without any hosted service in between: the owner sets a
URL and a bearer token, and the connector POSTs JSON batches there (``payload``), queued on disk
while the receiver is down and replayed in order (``queue``). The settings live in one file the
gateway alone reads (``settings``); the service ties them together (``service``).

This context imports no other: the composition root hands it the heartbeat and alarm readers as
callables, and the HTTP transport through ``ports``.
"""
