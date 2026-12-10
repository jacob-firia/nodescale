---
name: mesh-health
summary: Telling a mesh problem from a node problem, what never to restart, and using a node's console safely.
kind: guide
---
<!-- SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors -->
<!-- SPDX-License-Identifier: Apache-2.0 -->

# Mesh health

## Scale first

One transport problem looks like many node problems. Find the scale before the cause.

- **Every node**: read `GET /api/v1/gateway/status` (mesh and poller health, poll success,
  connection resets) and expect the mesh to recover on its own.
- **A cluster**: look for a shared parent in the mesh, or a shared physical cause.
- **One node**: a low battery voltage is a flat battery even when its charge reads fine; a good
  voltage with a short uptime that keeps resetting is a power-dip restart loop; a long uptime
  and silence is a link problem (read its neighbours with the console's `nb`).
- Nodes the gateway has never heard from are roster entries with nothing behind them.
- One or two nodes losing every poll is a node problem. Many nodes losing some polls is a mesh
  event.

## Never do

- Do not restart the border router. It drops every node's mesh session and deepens an outage.
  It is a last resort, and the operator's call. Nothing restarts it automatically.
- A radio that looks wedged is not, alone, a reason: a real wedge is a transmit counter frozen
  for minutes, no inbound traffic and a dark mesh, all at once.
- A mesh outage cannot be reconstructed afterwards from the API: the reset record lives in the
  gateway process and goes when it restarts. Read it while the outage is live.

## Reading the mesh

- A monitor that has stopped looks like a quiet mesh. A census older than expected is itself a
  finding.
- Known is not routed. Nodes that are known but have no route mean the mesh has split; say so
  first.
- A large subtree hanging under one parent is a risk: that parent carries all of it.
- Deleted nodes the gateway still polls are not nodes; do not report them as failing.
- Latency on a page includes time spent waiting in the poll queue. For true round trips use the
  traffic log (`GET /api/v1/observability/traffic`).

## The node console

`POST /api/v1/nodes/{id}/cmd` sends a text command to the node's console.

- Prefer properties. Console answers are untyped text with no sync state.
- On a dev build every command answers. Name a destructive command before you send it.
- A secure build answers only status reads over the mesh (`dm`, one property's `dm <set>
  <prop>`, `app`, `log`). Anything else, writes, `py` and an app's own commands included,
  answers `refused: USB only in a secure build`. That is the build, not your role: read the
  value from the node's properties instead.
- Never set a persistent property through the console: the gateway owns it and puts its own
  value back on the next sync.
- The console answers from the node, not the twin, so it helps when a deadband has frozen the
  twin.
- Changing which feature sets a node runs changes what the node is. Never routine.
- Console errors arrive inside HTTP 200. Report them word for word.
