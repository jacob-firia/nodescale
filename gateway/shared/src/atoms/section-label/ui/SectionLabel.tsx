// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import { Text } from '@mantine/core'

interface SectionLabelProps {
  children: string
  align?: 'left' | 'center'
}

export function SectionLabel({
  children,
  align = 'left',
}: SectionLabelProps): React.ReactElement {
  return (
    <Text size="xs" c="dimmed" tt="uppercase" ta={align} style={{ letterSpacing: '0.05em' }}>
      {children}
    </Text>
  )
}
