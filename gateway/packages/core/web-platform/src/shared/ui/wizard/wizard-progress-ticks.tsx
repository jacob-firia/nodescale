// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * WizardProgressTicks - Segmented per-step progress hairline.
 *
 * One discrete segment per step (done / current / remaining) — discrete
 * beats a continuous bar when steps are discrete. Static by design:
 * ISA-101 calm chrome. aria-hidden because position is already announced
 * as text by the steps chip ("2/7") and the desktop step meta — a second
 * progressbar would double-announce.
 */

import type React from 'react'
import { Box } from '@mantine/core'

const ROW_STYLE = { display: 'flex', gap: 2, height: 3 } as const

interface WizardProgressTicksProps {
  total: number
  current: number
}

export function WizardProgressTicks({
  total,
  current,
}: WizardProgressTicksProps): React.ReactElement | null {
  if (total <= 0) return null

  return (
    <Box style={ROW_STYLE} aria-hidden="true">
      {Array.from({ length: total }, (_, i) => {
        const step = i + 1
        const background =
          step < current
            ? 'var(--mantine-color-blue-8)'
            : step === current
              ? 'var(--mantine-color-blue-5)'
              : 'var(--mantine-color-default-border)'
        return <Box key={step} style={{ flex: 1, background }} />
      })}
    </Box>
  )
}
