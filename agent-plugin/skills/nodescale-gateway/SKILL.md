---
name: nodescale-gateway
description: Use when the person asks about a site of mesh-connected devices behind a NodeScale gateway — what a node reads, whether a node is online or in service, which alarms are active, whether a firmware update or a written value reached the nodes — or asks to change a setting on a node, identify one, name one, bring one into service, or acknowledge its alarms. Works through the gateway's `nodescale` MCP tools.
---
<!-- SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors -->
<!-- SPDX-License-Identifier: Apache-2.0 -->

# Working with a NodeScale gateway

The `nodescale` MCP server is the gateway's own agent endpoint. Its tools read the site as the
gateway sees it and change it only through the gateway, which checks every call against the
token's role.

## Begin

1. Call `start` first. It says who you are (viewer or operator), the sites and gateways you
   can see, the operations you may run, and the guide topics.
2. Before something you have not done on this site, read the topic with `guide` (for example
   `guide` with `writing-and-landing` before a first write). A pack's topics are named
   `pack/topic`. Don't copy topics into your answer; read the one you need.

## Read before you write

- A person names a node by its name; the tools take its `id`. Call `nodes` without ids to
  find it, then pass the id.
- When you report on a node, give its name and its id together, for example
  `N-42 (node-aa:bb:cc:dd:ee:2a)`, so the person can find it by either.
- Read values with `nodes`. Each value comes with its label and unit; give both, and never
  work out a value, a unit or an alarm's severity the tools already give.
- Name a setting or threshold by its full key, feature set and property joined by a dot
  (`envsns.temp_high`), never by the property alone.
- `alarms` lists the active alarms, most severe first, in the gateway's words.
- `landed` says whether written values reached the nodes.
- `history` says what one node reported over time, as far back as the host keeps it: a gateway
  its last day, a cloud as long as it stores. Say how far back the answer goes.
- When `nodes` says its filters left nodes out, say so rather than answering for the whole site.

## Write only when asked

`set` and `invoke` change real devices.

- Use them only when the person asked for that change, on the nodes they named.
- Never choose a node's name or a setting's value yourself; ask the person. Before bringing
  a node into service, read the `commissioning` topic.
- Each lists what it did not do first. Report that before anything else.
- The gateway accepting a write is not the node taking it. Confirm with `landed` and report
  each node as landed, pending, stuck, offline or failed.

## When the gateway refuses

- **403**: the key's role does not allow the call. A viewer's key reads only. The person makes
  an operator key on the console's Connect an agent page, if their role allows it; don't retry
  and don't look for another way round.
- **401**: the key stopped working. The gateway's answer says why (expired, unused for 90 days,
  rotated or turned off, the person removed) and names an owner to ask; pass it on. The person
  makes a new key on the Connect an agent page, then updates the plugin's token.
- Any other refusal comes back in the gateway's words. Pass them on as they are.
