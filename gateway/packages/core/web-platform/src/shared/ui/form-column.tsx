// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * The column a page of cards and forms is laid out in: the cards stack with
 * the shell's gap and stop at 720 px, so a label and its value stay close
 * enough to read as a pair on a wide screen. Below that width the column
 * takes whatever the page has. Tables and the map run full width instead.
 */
import type { ReactElement, ReactNode } from 'react'
import { Stack } from '@mantine/core'

export const FORM_COLUMN_WIDTH = 720

export function FormColumn({
  children,
}: {
  readonly children: ReactNode
}): ReactElement {
  return (
    <Stack gap="lg" maw={FORM_COLUMN_WIDTH} data-form-column>
      {children}
    </Stack>
  )
}
