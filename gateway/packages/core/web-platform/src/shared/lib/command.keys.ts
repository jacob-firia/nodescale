// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * Command Query Key Factory
 *
 * Used by useCommandStatus and useCommandEvents shared hooks.
 * @see https://tkdodo.eu/blog/effective-react-query-keys
 */

export const commandKeys = {
  all: ['commands'] as const,
  detail: (id: string | null) => [...commandKeys.all, id] as const,
  events: (id: string | null, limit?: number) =>
    [...commandKeys.detail(id), 'events', limit] as const,
}
