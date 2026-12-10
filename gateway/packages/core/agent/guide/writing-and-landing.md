---
name: writing-and-landing
summary: How a write travels to a node, what each sync state means, and what counts as proof that it landed.
kind: guide
---
<!-- SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors -->
<!-- SPDX-License-Identifier: Apache-2.0 -->

# Writing and landing

## Kinds of property

- `READ`: reported only.
- `RW`: volatile. Marked synced on the node's first acknowledgement, and lost when it reboots.
- `RW_NV`: persistent. A standing instruction: the desired value rides every poll until the
  node reports it back, and survives the node's reboot.

## Sync states

`synced`, `pending`, `sent`, `error`, `offline`.

- A persistent write is `pending` until the node echoes the value, then `synced`; `offline`
  while there is no node to send to. There is no give-up state: the gateway cannot tell a lost
  write from a lost answer from a node that changed the value itself, and all three need the
  same next step.
- `sent` and `error` belong to volatile writes, which succeed or fail at once.
- A write still pending on an online node after about two poll cycles is stuck. Report it with
  the node, the property and how long; do not write it again, because a second write hides the
  fault.
- A pending persistent write to an offline node is the model working. A volatile write to an
  offline node is refused when you make it.

## Accepted is not landed

- `queued` means the gateway accepted the write. On a many-node job, `completed` means sent.
  The outcome words are `confirmed` (the node reported the value), `awaiting_echo` (in flight),
  `queued_offline` (waiting for the node, not a failure), `diverged` (the node reported a
  different value) and `reconstructed` (the job was rebuilt after a gateway restart).
- A `confirmed` on a node that has never reported is bookkeeping. Name the targets that were
  unreachable when the job was sent.
- To check an outcome, read the property that shows the outcome, not only the one you wrote.
- A write that timed out on your side may still have landed. Report it as unknown, never as
  failed.
- A 504 means the node did not answer. Check whether it is online before trying again; every
  retry spends the node's poll budget.

## Refusals

- A write the gateway refuses (unknown property, read-only, wrong type) is a 422, and nothing
  is queued. A refusal from the node arrives inside HTTP 200, as `status: failed` or `partial`
  with `failedProperties`.
- A value outside the range the schema gives for a property is refused by the node: the write
  stays pending and the node keeps reporting its old value. Check the range in
  `GET /api/v1/nodes/{id}/advanced/schema` before you write.
- The many-node write (`POST /api/v1/nodes/bulk/properties`) takes persistent properties
  only, and refuses properties another part of the gateway owns. That refusal is correct.
- `node.commissioned` says whether a node is in service. Never write it directly (409); use
  the commissioning routes. Withdrawing it removes nothing from the node.

## Habits

- Write through the gateway's routes, never into its storage: the routes carry the safety
  checks.
- A reboot drops every volatile value; persistent ones survive.
- Nothing pushes a site's defaults to its nodes. They match only when someone writes one into
  the other.
