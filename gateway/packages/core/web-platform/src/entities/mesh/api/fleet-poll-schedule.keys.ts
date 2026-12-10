// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * Fleet poll-schedule query key.
 *
 * Its own root, like the per-node schedule and for the same reason: these
 * numbers move every cycle for a fleet whose state has not changed, so nothing
 * pushes them and the only way to observe them live is to ask. Filing them
 * under a patched root would claim the opposite of how they stay current.
 *
 * @see https://tkdodo.eu/blog/effective-react-query-keys
 */

export const fleetPollScheduleKeys = {
  all: ['fleet-poll-schedule'] as const,
}
