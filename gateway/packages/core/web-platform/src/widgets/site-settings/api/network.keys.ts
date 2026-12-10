// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * Host Network Query Key Factory
 *
 * Keys for host networking and clock-sync state.
 *
 * @see https://tkdodo.eu/blog/effective-react-query-keys
 */

export const networkKeys = {
  all: ['host-network'] as const,
  host: () => [...networkKeys.all, 'host'] as const,
}
