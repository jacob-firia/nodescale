// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * useIsTablet Hook
 *
 * Returns true when viewport is tablet-sized (768px - 1199px).
 * Uses Mantine's useMediaQuery for SSR-safe implementation.
 */

import { useMediaQuery } from '@mantine/hooks'

export function useIsTablet(): boolean {
  return useMediaQuery('(min-width: 768px) and (max-width: 1199px)') ?? false
}
