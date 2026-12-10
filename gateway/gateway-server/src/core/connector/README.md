<!-- SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors -->
<!-- SPDX-License-Identifier: Apache-2.0 -->

# The outbound connector

The connector sends a heartbeat and every alarm transition to a receiver the gateway's owner
runs. What a receiver gets, the settings, and an example receiver are in the framework's
[`docs/connector/`](../../../../../docs/connector/README.md); this file maps the code.

The payload is **experimental**: schema `nodescale.connector/1`.

| File | What it holds |
|---|---|
| `payload.py` | The batch and its events as models. `connector-payload.schema.json` is generated from them, and a test fails when it is stale |
| `settings.py` | The settings and their checks; the settings file, written atomically at mode 0600 |
| `queue.py` | The event queue on disk, its limits, what it drops when full, and the events of another payload schema it discards at load |
| `service.py` | Makes the heartbeat, queues events, delivers batches with backoff, serves resync requests, reports health |
| `ports.py` | The transport the service posts through |

This package imports no other part of the gateway. `src/infrastructure/connector/wiring.py`
hands it what it reads: the gateway's identity, the heartbeat readings, the open alarms and each
alarm transition. An alarm's record comes from `alarm_record` in
`src/core/alarms/use_cases/alarm_record.py`, which the telemetry rail's `alarm_event` line starts
from too, under the connector's own field names. `src/infrastructure/connector/http_transport.py`
posts with httpx, and `tests/unit/core/connector/vectors/` holds one example batch of each kind.
