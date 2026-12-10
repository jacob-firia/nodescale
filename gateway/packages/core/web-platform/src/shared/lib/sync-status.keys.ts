// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * One query key for one endpoint.
 *
 * `GET /nodes/{id}/properties/sync` is read by two hooks with opposite
 * lifecycles — the one-shot hook polls it only while a command is in flight,
 * the NV hook polls it for as long as its surface is mounted — and a device
 * page can host both. Keyed separately they would run two polls against the
 * same endpoint and could, briefly, disagree about the same property. Keyed
 * together there is one request and one answer, which is the whole premise of
 * moving the judgment to the server.
 */

export const syncStatusKeys = {
  all: ['sync-status'] as const,
  detail: (nodeId: string) => ['sync-status', nodeId] as const,
  /**
   * Root for every fleet answer, whatever field selection produced it.
   *
   * Deliberately not nested under `detail`: a fleet answer is not one
   * node's answer, and nesting would make a single-device invalidation
   * sweep it by accident rather than by decision.
   *
   * A write to one node DOES invalidate this root on purpose. The fleet
   * answer describes which writes are outstanding across every node, so a new
   * write makes it wrong the instant it is accepted — leaving it to its own
   * poll is how one surface shows a command and another shows nothing for
   * several seconds. The cost is bounded: invalidation only refetches
   * queries that are currently mounted, so when nobody is looking at a fleet
   * table this costs zero requests, and when someone is it costs exactly one
   * (the endpoint answers for the whole fleet in a single call).
   */
  fleets: () => ['sync-status', 'fleet'] as const,
  /**
   * One fleet answer, keyed by the field selection that produced it. Two
   * tables asking about different properties are two different questions and
   * must not share a cache entry; two asking about the same ones must, or the
   * same screen polls the same URL twice.
   */
  fleet: (fields: string) => ['sync-status', 'fleet', fields] as const,
}
