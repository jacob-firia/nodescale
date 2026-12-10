// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * useIsMobile Hook
 *
 * Returns true when viewport is mobile-sized (<=767px).
 * Uses Mantine's useMediaQuery for SSR-safe implementation.
 */

import { useMediaQuery } from '@mantine/hooks'

export function useIsMobile(): boolean {
  return useMediaQuery('(max-width: 767px)') ?? false
}
