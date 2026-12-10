// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * Poll-schedule query keys.
 *
 * A separate root from `nodeKeys` on purpose. The node family is
 * patched — an event carries its payload — and this one deliberately is not:
 * the next-poll anchor is excluded from the view-model diff, so no event can
 * deliver it and the only way to observe it live is to ask. Filing it under the
 * patched root would inherit a claim about how it stays current that is the
 * opposite of the truth, and the tier registry would have no way to say so.
 *
 * @see https://tkdodo.eu/blog/effective-react-query-keys
 */

export const pollScheduleKeys = {
  all: ['node-poll-schedule'] as const,
  detail: (nodeId: string) =>
    [...pollScheduleKeys.all, nodeId] as const,
}
