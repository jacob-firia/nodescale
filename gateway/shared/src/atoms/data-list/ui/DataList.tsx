// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import type { MantineSize } from '@mantine/core'
import { Divider, Stack } from '@mantine/core'
import { Children, type ReactNode } from 'react'

export interface DataListProps {
  children: ReactNode
  dividers?: boolean
  gap?: MantineSize | number
}

export function DataList({
  children,
  dividers,
  gap = 4,
}: DataListProps): React.ReactElement {
  if (!dividers) {
    return <Stack gap={gap}>{children}</Stack>
  }

  const items = Children.toArray(children)
  return (
    <Stack gap={gap}>
      {items.length > 0 &&
        items.map((child, i) => (
          <div key={i}>
            {i > 0 && <Divider mb={gap} />}
            {child}
          </div>
        ))}
    </Stack>
  )
}
