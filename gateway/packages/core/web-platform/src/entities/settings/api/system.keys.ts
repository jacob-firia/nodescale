// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * System Query Key Factory
 *
 * Keys for system version and update checks.
 *
 * @see https://tkdodo.eu/blog/effective-react-query-keys
 */

export const systemKeys = {
  all: ['system'] as const,
  version: () => [...systemKeys.all, 'version'] as const,
  updates: () => [...systemKeys.all, 'updates'] as const,
}
