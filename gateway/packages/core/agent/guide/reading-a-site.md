---
name: reading-a-site
summary: Getting a correct answer about a site's nodes, and the traps that make a read look complete when it is not.
kind: guide
---
<!-- SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors -->
<!-- SPDX-License-Identifier: Apache-2.0 -->

# Reading a site

## Where the truth is

- The data model (each feature set, its properties and their types) is the source of truth for
  what a node can report. A document that disagrees with it is wrong.
- Every decision reads a property. Never infer a device's state from a label on a page.
- The twin (each node's reported and desired values) lives in the gateway's memory, not in its
  database, so the database cannot answer a question about reported values.
- Prefer the gateway's derived answer (a view model, a summary) over re-deriving it from raw
  properties. Go to the raw properties only when the derived view has no record.

## Which list is complete

- `GET /api/v1/nodes` pages, 25 at a time by default. Read every page.
- The roster (`/api/v1/nodes`), the fleet read (`/api/v1/nodes/properties`) and the
  view models (`/api/v1/devices/view-models`) each see a different set of nodes, and each looks
  complete. Use their union. The view models leave out nodes that have never reported.
- A node's role is held in memory: after a gateway restart every node reads `unknown` until its
  first poll.
- The node count moves as nodes power up and come back. Re-read the roster before acting on a
  plan built from an older read, and say how old a count is.

## Empty is not zero

- "Never read" is its own bucket, never "clear". A gateway that restarted recently has many.
- An unset tri-state is not false: a value that has never reported has no opinion.
- A misspelled property in a fleet read returns empty values with HTTP 200. Check that the
  property you asked for is in the answer.
- A call without valid credentials can answer 200 with an empty list. Check sign-in before you
  believe a zero.
- A proxy's maintenance page can arrive as HTTP 200 HTML. Refuse an HTML body where JSON was
  expected.
- Before reporting that nothing matched, confirm the property exists and holds the kind of
  values you expected. Match text on its text form and numbers on their typed form; a type
  mismatch returns no rows rather than an error.

## Now or over time

- `nodes` answers what a node reports now; `history` answers what it reported over time, as far
  back as the host keeps it. A gateway on its own keeps its last 24 hours; a cloud may keep
  longer. Say which you read, and from when.

## Reading values

- Decode bit masks and enums with the schema (`GET /api/v1/nodes/{id}/advanced/schema`
  gives labels, units and ranges). Never report a raw integer.
- Floats carry about 8 significant figures. A difference under 1% is not a finding.
- For an audit, take one fresh read and run every question against it, so the answers describe
  one moment.
- A whole column of empty values may only mean the field is absent right now. Check one node's
  raw answer.
