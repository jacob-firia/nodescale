// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * Each radio's mesh configuration: its query key.
 *
 * Under the gateway settings root: it is gateway configuration, read on the
 * settings page and by the mesh badge, and changes only when someone saves.
 *
 * @see https://tkdodo.eu/blog/effective-react-query-keys
 */

export const meshConfigKeys = {
  all: ['gateway', 'meshes'] as const,
}
