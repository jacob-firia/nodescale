---
name: fresh-values
summary: Why a reported value may be old, how to tell, and the three ways to make a node report now.
kind: guide
---
<!-- SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors -->
<!-- SPDX-License-Identifier: Apache-2.0 -->

# Fresh values

## Why a value can be old

- Nodes report through a deadband: a value that has not changed enough is not sent again. An
  unchanged reading across polls looks the same as a node that stopped reporting.
- `reportedAt` means "last changed", not "last confirmed", and it cannot be older than the
  gateway's uptime. Never use it to judge freshness.
- The values answer (`GET /api/v1/nodes/{id}/advanced/values`) states one `quality` for the
  whole node: `good` when it was heard within a poll interval, `stale` when it is online but
  quiet, `bad` when it is offline or never heard.
- Parts of a node with their own deadbands go stale separately. Do not compute across them from
  the twin: the combination may never have existed at one moment.
- A small change can be swallowed by the deadband, so to check that a small write landed, make
  the node report first.

## Making a node report

From lightest to heaviest:

1. **Force-read** (`POST /api/v1/nodes/{id}/force-read` with `targets`): queued for the
   node's next poll.
2. **Targeted refresh** (`POST /api/v1/nodes/{id}/advanced/refresh` with
   `{"targets": {"<set>": ["<property>"]}}`): the node answers exactly those properties now, in
   one round trip. The answer is the whole twin, and only the named properties are fresh. An
   unknown set or property is a 404 before anything is sent; it does not mean the node is
   missing.
3. **Whole refresh** (the same route with no body): every property, the heaviest read, and the
   worst on a node many hops deep. Avoid it.

Targets use the data model's property names, as the schema gives them.

## When not to go to the node

- Read the twin when it can answer: the sync state of a write, a value that only needs to be
  roughly current.
- Go to the node only when the value must be current, or several values must come from one
  moment.
- Repeated identical readings suggest a settled value; four in a row are a fair sign, two are
  not. Confirm with a refresh before relying on it.
