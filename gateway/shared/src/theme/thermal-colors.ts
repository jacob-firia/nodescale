// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import type { MantineColorsTuple } from '@mantine/core'

/**
 * Thermal colours: the alarm-state palette.
 *
 * Each colour carries meaning (it names a temperature alarm state), so a change
 * here changes what an operator reads off the screen, not just how it looks.
 */

/**
 * Critical (Red) - Active alarms
 * Base color: #DC2626
 */
export const thermalCritical: MantineColorsTuple = [
  '#FEE2E2', // 0 - lightest
  '#FECACA', // 1
  '#FCA5A5', // 2
  '#F87171', // 3
  '#EF4444', // 4
  '#DC2626', // 5 - BASE (#DC2626)
  '#B91C1C', // 6
  '#991B1B', // 7
  '#7F1D1D', // 8
  '#450A0A', // 9 - darkest
]

/**
 * Warning (Orange) - Acknowledged alarms
 * Base color: #F59E0B
 */
export const thermalWarning: MantineColorsTuple = [
  '#FEF3C7', // 0
  '#FDE68A', // 1
  '#FCD34D', // 2
  '#FBBF24', // 3
  '#F59E0B', // 4
  '#F59E0B', // 5 - BASE (#F59E0B)
  '#D97706', // 6
  '#B45309', // 7
  '#92400E', // 8
  '#78350F', // 9
]

/**
 * Caution (Yellow) - RTN pending
 * Base color: #FBBF24
 */
export const thermalCaution: MantineColorsTuple = [
  '#FEF9C3', // 0
  '#FEF08A', // 1
  '#FDE047', // 2
  '#FACC15', // 3
  '#EAB308', // 4
  '#FBBF24', // 5 - BASE (#FBBF24)
  '#CA8A04', // 6
  '#A16207', // 7
  '#854D0E', // 8
  '#713F12', // 9
]

/**
 * Normal (Green) - Safe operation
 * Base color: #10B981
 */
export const thermalNormal: MantineColorsTuple = [
  '#D1FAE5', // 0
  '#A7F3D0', // 1
  '#6EE7B7', // 2
  '#34D399', // 3
  '#10B981', // 4
  '#10B981', // 5 - BASE (#10B981)
  '#059669', // 6
  '#047857', // 7
  '#065F46', // 8
  '#064E3B', // 9
]

/**
 * Offline (Gray) - No communication
 * Base color: #6B7280
 */
export const thermalOffline: MantineColorsTuple = [
  '#F3F4F6', // 0
  '#E5E7EB', // 1
  '#D1D5DB', // 2
  '#9CA3AF', // 3
  '#6B7280', // 4
  '#6B7280', // 5 - BASE (#6B7280)
  '#4B5563', // 6
  '#374151', // 7
  '#1F2937', // 8
  '#111827', // 9
]
