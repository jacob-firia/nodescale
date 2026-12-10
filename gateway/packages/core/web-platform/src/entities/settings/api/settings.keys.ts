// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * Gateway/Settings Query Key Factory
 *
 * Keys for gateway settings and for one radio's mesh network: its name, its
 * size, and a rename in progress. Each radio's mesh is `entities/mesh`'s.
 *
 * @see https://tkdodo.eu/blog/effective-react-query-keys
 */

export const gatewayKeys = {
  all: ['gateway'] as const,
  info: () => [...gatewayKeys.all, 'info'] as const,
  settings: () => [...gatewayKeys.all, 'settings'] as const,
  // Under the gateway root so that restarting the mesh radio, which
  // invalidates every gateway key, also re-reads the network name and size.
  network: (radio: string) =>
    [...gatewayKeys.all, 'meshes', radio, 'network'] as const,
  // Under the network key, so that refreshing the card also re-reads the
  // network rename, whose state decides which buttons the card offers.
  networkRename: (radio: string) =>
    [...gatewayKeys.network(radio), 'rename'] as const,
  networkRenameDevices: (radio: string) =>
    [...gatewayKeys.networkRename(radio), 'devices'] as const,
}
