<!-- SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors -->
<!-- SPDX-License-Identifier: Apache-2.0 -->

# Reporting to a receiver of your own

> **Experimental.** The payload is schema `nodescale.connector/1`, and its fields may still
> change. A change that would break a reader changes the batch's `schema` value.

A gateway can report to whoever operates it, with no hosted service in between. You run a
receiver: any HTTPS endpoint that accepts a JSON POST. You give the gateway its URL and a bearer
token, and the gateway sends it a heartbeat and every alarm transition, queued on the gateway
while the receiver is down. A cloud that serves several sites is one such receiver, with a token
per gateway. [`receiver.py`](receiver.py) beside this page is a minimal one.

## Turn it on

An owner sets the receiver with the gateway's API. The connector is off until then.

```bash
curl -X PUT https://<gateway>/api/v1/connector/settings -H 'Content-Type: application/json' \
  -b <owner session> -d '{"enabled": true, "url": "https://receiver.example/gateway", "token": "<token>"}'
```

| Route | Role | What it does |
|---|---|---|
| `GET /api/v1/connector/settings` | owner | `enabled`, `url`, `token_set`, `heartbeat_interval_s` (the token is never returned) |
| `PUT /api/v1/connector/settings` | owner | Changes the fields it names. A missing or empty `token` keeps the stored one; `clear_token: true` removes it. 422 when the result cannot be used, 507 when it cannot be stored |
| `GET /api/v1/connector/status` | owner | `queued`, `dropped`, `last_attempt_at`, `last_delivered_at`, `failing_since`, `last_error` |

| Setting | Default | What it is |
|---|---|---|
| `enabled` | `false` | Whether the gateway queues and sends anything |
| `url` | none | The receiver. `https://`, with no user name or password in it |
| `token` | none | Sent as `Authorization: Bearer <token>` on every POST; with none, no `Authorization` header is sent. One line, at most 4096 characters |
| `heartbeat_interval_s` | 60 | Seconds between heartbeats, 10 to 3600 |

Two settings of the gateway itself, set in its environment (`.env` on a gateway installed with
`deploy/install.sh`):

- `CONNECTOR_ALLOW_HTTP=true` accepts an `http://` receiver URL, for a development receiver
  only: plain HTTP hands the token to the network.
- `CONNECTOR_SETTINGS_PATH` is the settings file, `/data/connector.json` in the image (on the
  gateway's data volume). The queue sits beside it, as `connector-queue.jsonl` and
  `connector-queue.state`.

**The token is stored unencrypted** in that settings file, at mode 0600, readable by the
gateway server's user and root. Anyone who can read the gateway's data volume, or a backup of it,
can send as that gateway. Give each gateway a token of its own, so the receiver can refuse one
gateway without the rest, and replace a token by setting a new one.

## What the receiver gets

One POST per batch of up to 100 events and 1 MiB (an event larger than that goes alone),
`Content-Type: application/json`, `Authorization: Bearer <token>`:

```json
{"schema": "nodescale.connector/1", "stability": "experimental",
 "gateway": {"id": "…", "name": "North field", "product": "demo", "version": "1.4.0"},
 "sent_at": "2026-11-12T10:07:01+00:00",
 "events": [{"seq": 42, "session": "5f0c…", "at": "2026-11-12T10:00:00+00:00",
             "kind": "alarm", "data": {"transition": "raise", "alarm": {…}}}]}
```

Each event is one of three kinds:

- `heartbeat`, every `heartbeat_interval_s`: uptime, node counts, the alarm counts, the health
  roll-up with its non-OK components, and the queue's depth and drops. A reading the gateway
  could not take is `null`, never 0.
- `alarm`, at every alarm transition: `raise`, `clear` (returned to normal) or `ack`, with the
  alarm's identity (`node_id`, `feature_set`, `alarm_id`, `uuid`), the device's name, label,
  severity (`critical`, `warning` or `info`, or `null` when the gateway could not work it out),
  occurrence count, state and times. The severity is the tier of the alarm's current
  occurrence, the same on its raise, clear and ack.
  `acknowledged: true` on a `clear` is a clear the gateway made itself (reconciliation with the
  node, or the offline alarm's auto-clear): the alarm is gone, and no `ack` follows.
- `alarm_state`: every alarm that has not returned to normal. Sent when the gateway starts
  (alarms live in memory, so this is how a receiver learns what is still open), when the
  connector is turned on or pointed at a new URL, and when the receiver asks for it (below).

The JSON Schema of a batch is
[`connector-payload.schema.json`](../../gateway/gateway-server/src/core/connector/connector-payload.schema.json),
and [`vectors/`](../../gateway/gateway-server/tests/unit/core/connector/vectors/) holds one
example batch of each kind.

## What the receiver answers

Any 2xx status accepts the whole batch. Anything else, or no answer within 15 s, and the gateway
keeps the batch at the head of its queue and sends it again after 5 s, then 10 s, doubling to
5 min, so later events never overtake it. Redirects are not followed.

A 2xx reply may be a JSON object with `"resync_request": {"id": "<1-64 chars>"}`: the gateway
then sends an `alarm_state` carrying that `resync_id`. Each id is served once, and resyncs are
at least 5 min apart.

## Order, repeats and gaps

`seq` rises by one per event, across restarts; `session` changes at every start. Events arrive
in `seq` order. An event can arrive twice if the gateway restarts after sending a batch and
before reading the reply, so a receiver that stores the last `seq` it kept can drop a repeat.
The queue holds at most 10,000 events or 16 MiB. When it is full, the oldest heartbeat is
dropped first, then the oldest event, and the next heartbeat's `queue.dropped` says how many.
A jump in `seq` is that loss; ask for an `alarm_state` to learn the open alarms again.

## A minimal receiver

[`receiver.py`](receiver.py) needs only Python 3. It checks the token, refuses a batch of
another schema, skips an event whose `seq` it has already printed, and prints each event as one
JSON line with the gateway's id:

```bash
CONNECTOR_TOKEN=<token> python3 receiver.py --port 8443 --cert cert.pem --key key.pem
```

The gateway checks the receiver's certificate against the public certificate authorities, so
serve it with a certificate one of them issued, or put the receiver behind a proxy that has
one. On a bench, run it without `--cert` and start the gateway with `CONNECTOR_ALLOW_HTTP=true`.
It keeps nothing on disk and asks for no resync; a receiver that stores events would keep the
last `seq` per gateway, and answer with a `resync_request` when it sees a gap.

## On the gateway

A receiver that stops accepting records `connector.delivery_failed` once, not once per retry,
and component `connector` reports DEGRADED until a batch is accepted. While the connector is
off, the component is UNKNOWN and nothing is queued.
