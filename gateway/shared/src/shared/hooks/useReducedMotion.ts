// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * useReducedMotion Hook
 *
 * Checks if the user has requested reduced motion via OS/browser settings.
 * Returns true if animations should be disabled or simplified.
 *
 * @returns {boolean} True if user prefers reduced motion
 */

import { useMediaQuery } from '@mantine/hooks'

export function useReducedMotion(): boolean {
  return useMediaQuery('(prefers-reduced-motion: reduce)') ?? false
}
