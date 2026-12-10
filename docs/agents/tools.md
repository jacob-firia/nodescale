<!-- SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors -->
<!-- SPDX-License-Identifier: Apache-2.0 -->

# The agent tools

Every agent host builds the same MCP server from the agent core
(`gateway/packages/core/agent`, `createAgentServer`). That includes the gateway's own agent host
at `/mcp`, a cloud, and a developer's stdio process (`nodescale-agent`). The server's instructions
tell an assistant to begin with `start`, list the guide topics, and give the rules for writes.

Read tools are annotated read-only. Write tools are annotated destructive, so a client asks the
person before running one. A host can run read-only and register the write tools not at all.
Otherwise the gateway decides: a viewer token's write comes back as a 403 tool error, and the
tools never decide permissions themselves.

`src/docs.test.ts` in the agent core checks that this page names every tool and every operation
the core has, and nothing else. A tool or operation added without a row here fails it.

## Tools

| Tool | Kind | What it does |
|---|---|---|
| `start` | read | Call first. Who you are and your role, the sites and gateways you can see with their versions and packs, the operations you can run, the guide topics and the tools. |
| `guide` | read | Reads one guide topic or one section of it, or searches the topics. A pack's topic is named `pack/topic`. |
| `nodes` | read | The site's nodes: each value with its label and unit, writes still in flight, active alarms, and what a node still needs before it is in service. The header says how many nodes your filters left out. |
| `landed` | read | Whether written values reached the nodes: per node and property, landed, pending, stuck, offline or failed, with what has not landed listed first. |
| `alarms` | read | The site's active alarms, most severe first, each with its node, severity and message as the gateway words them. |
| `history` | read | What one node reported over time, from the host's history store: a gateway on its own answers from its own memory (its last 24 hours of reports and the alarms it has archived), a cloud from the store it keeps. For what a node reports now, use `nodes`. |
| `set` | write | Writes property values to one or more nodes. Lists what was not done first; confirm with `landed`. |
| `invoke` | write | Runs one of the operations below on one or more nodes. Lists what was not done first. |

## Operations

`invoke` runs these, each on one node at a time through the gateway route that performs it. A
pack adds operations as guide topics of kind `operation`, recipes an agent follows with `set`
and `landed`, not as entries here.

| Operation | What it does |
|---|---|
| `identify` | Blinks a node's light so a person can find it; `active: false` stops it. |
| `acknowledge-alarms` | Acknowledges every active alarm on a node: a person has seen them. It does not clear the cause. |
| `clear-returned-alarms` | Removes the alarms on a node that have returned to normal from its active list. |
| `rename` | Gives a node the name the person chose. With no `name`, the tool tells the assistant to ask the person; it never picks one. |
| `put-in-service` | Sets a node's in-service flag once the rest of its checklist is done, where the node's kind lets an agent do it. Otherwise it says what is still needed, or that the flag is a person's to set at the device. |

## Guide topics

The topics are the framework's operating knowledge, in `gateway/packages/core/agent/guide/`.
They are not copied here. An assistant reads them with `guide`; a person can read the files.

| Topic | Read it before |
|---|---|
| `reading-a-site` | answering any question about a whole site |
| `fresh-values` | trusting a value that may be old |
| `writing-and-landing` | a first write |
| `alarms` | explaining or clearing alarms |
| `commissioning` | bringing a node into service with a person |
| `firmware-updates` | reading versions or a rollout |
| `mesh-health` | blaming the mesh, or using a node's console |
| `working-with-an-operator` | working for a person at the site |

A pack's own topics live in its `packs/<id>/agent/` folder and are listed by `start` on a gateway
that runs the pack.
