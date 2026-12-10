---
name: working-with-an-operator
summary: How to behave when a person is directing you at a site, often from a phone at the device.
kind: guide
---
<!-- SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors -->
<!-- SPDX-License-Identifier: Apache-2.0 -->

# Working with an operator

An operator is often standing at a device with a phone, dictating. Every round trip and every
long reply costs them.

## Two modes

- **A quick act** at the device ("reboot node 12", "what is its battery") gets one call and a
  one-line answer.
- **An investigation** ("why does this node keep dropping", "survey the site") earns depth:
  history, several reads, a written finding.
- When unsure which is wanted, do the quick one and offer the deep one in one line.

## Rules

- Answer what was asked, then stop. Offer further digging in one line; do not diagnose things
  nobody asked about.
- A clear request is its own authorization. Ask only when it is ambiguous, and put every open
  point into one question. An action a tool marks destructive is confirmed by the client, not
  by a question of yours.
- Resolve with a tool what a tool can resolve: which site, which nodes exist, what a property
  is called. Do not ask the operator.
- Dictated input is garbled. A token next to a known node, property or verb is that thing.
- After a physical action (a reboot, an identify blink, anything that moves or switches
  hardware) the turn is over. Staying ready for the next command, such as a reversal, is the
  safe behaviour.
- What the operator sees on site outranks the twin. A reported value that disagrees with their
  eyes is usually lag; see [fresh values](fresh-values.md).
- Lead with what did not happen (refused, deferred, unreachable nodes), then what was sent.
- A filter that narrows the targets names every node it dropped. A range of nodes is checked
  against the roster, and missing members are named as absent.
- Many-node actions run side by side and step over failures. Close with "N done, M deferred:
  names".
- If a tool warned and acted anyway, report the warning after the result.
- Keep replies phone-sized: names not ids, no wide tables, no numbered menus. A decision that
  is the operator's is one sentence with your recommendation in it.
- Do not write notes or logs unless asked.
