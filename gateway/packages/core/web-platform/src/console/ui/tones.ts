// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * Shared status tone → Mantine color token, used by every dashboard tile so the
 * KPI values, health bars, and status badges read as one system (ISA-101:
 * color + icon + label). `neutral` maps to `undefined` (default text color) for
 * informational, non-alarm states.
 */
import type { MantineColor } from '@mantine/core'

export type Tone = 'normal' | 'warning' | 'critical' | 'neutral'

export const TONE_COLOR: Record<Tone, MantineColor | undefined> = {
  normal: 'green',
  warning: 'yellow',
  critical: 'red',
  neutral: undefined,
}
