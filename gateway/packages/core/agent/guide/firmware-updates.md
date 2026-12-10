---
name: firmware-updates
summary: Checking a node's firmware version and reading a rollout or a multicast campaign without misreading it.
kind: guide
---
<!-- SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors -->
<!-- SPDX-License-Identifier: Apache-2.0 -->

# Firmware updates

## Versions

- Judge a node's firmware by the version it reports, never by the version it was asked to run.
- `-101` means the version could not be read, and a node that never reported is its own bucket.
  Neither is a version.

## Rollouts

- A rollout (`/api/v1/firmware/rollouts`) updates nodes one by one, in stages.
- Rollout progress is held in the gateway's memory. An empty list after a gateway restart does
  not mean nothing happened.
- A node that goes quiet during an update is usually still working. Wait well past three hours
  before calling it lost.
- Starting, pausing or stopping an update is a site-wide radio action. Only the operator
  decides it.

## Multicast campaigns

- A campaign (`/api/v1/firmware/multicast`) sends one image to many nodes at once over the
  mesh's broadcast, then each node stages it.
- Setting a node's target version to a negative number enrolls it in a campaign for that
  version; 0 takes it out. An enrolled node is idle, then downloading (its percentage holds at
  99 until the image is verified), then armed (staged).
- Staged is not applied. Applying is an ordinary update to the positive version, and nodes that
  missed the broadcast fetch the image one by one inside it.
- `SLOT_BUSY` is a refusal (the node is already busy with another image), not a corrupt image.
- A running campaign slows all other traffic. Check whether one is running before blaming a
  slow read or a node that looks offline.
