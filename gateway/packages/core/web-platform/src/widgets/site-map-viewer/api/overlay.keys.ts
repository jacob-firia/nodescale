// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * Overlay Query Key Factory
 *
 * Keys for the saved site-plan overlay (one per gateway).
 *
 * @see https://tkdodo.eu/blog/effective-react-query-keys
 */

export const overlayKeys = {
  all: ['overlays'] as const,
  current: () => [...overlayKeys.all, 'current'] as const,
}
