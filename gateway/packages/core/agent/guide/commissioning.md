---
name: commissioning
summary: How to bring a node into service with a person. Find it, name it, write its commission settings and confirm they landed.
kind: guide
---
<!-- SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors -->
<!-- SPDX-License-Identifier: Apache-2.0 -->

# Commissioning

A node is in service when its checklist is complete. The gateway keeps that list, and the
console reads the same one: a name a person chose, and each setting the node's spec marks
for commissioning, written and landed. Never decide for yourself that a node is done.

## Steps

1. `nodes` with `needsCommissioning: true` lists the nodes not yet in service. Each one's
   `checklist.missing` says what it still needs: its name, or a setting with its feature set
   and property.
2. If the person is at the site, `invoke identify` on the node so they can see which device
   it is, and ask them to say when they have found it. Stop it with `active: false` after.
3. `invoke rename` on that one node. Leave `name` out: the person is asked for it. If the
   tool says to ask the person, ask them, then call it again with their words as `name`.
   Never make up a name, and never reuse one from another node.
4. For each missing setting, ask the person for the value unless they already gave it, then
   `set` it. Check the range first if you are unsure (the gateway refuses a value outside
   it, or the node keeps its old one).
5. `landed` for the node until every setting you wrote shows landed. Pending is not done.
6. Some kinds have an in-service flag: their checklist ends with an `In service` item. Once
   everything else is done, `invoke put-in-service` sets it where the gateway lets an agent
   (the item has an `action`); where it does not, the flag is a person's to set at the device,
   so tell them it is ready for them.
7. `nodes` again: the node is in service when `checklist.complete` is true. Tell the person,
   in one line, what you wrote.

## When a step is refused

- A 403 means the agent's key cannot write: it looks only. Say so; the person can make an
  operator key on Connect an agent, if their role allows it.
- A 409 on rename means another node already has that name. Ask the person for another.
- A setting that stays pending on an online node for two poll cycles is stuck: report it
  with the node and the property, and do not write it again.
