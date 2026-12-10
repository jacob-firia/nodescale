// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import { Text } from '@mantine/core'
import type { ReactNode } from 'react'
import classes from './DataField.module.css'

export interface DataFieldProps {
  label: ReactNode
  value: ReactNode
  mono?: boolean
}

export function DataField({
  label,
  value,
  mono,
}: DataFieldProps): React.ReactElement {
  return (
    <div className={classes['root']}>
      {typeof label === 'string' ? (
        <Text size="sm" c="dimmed">
          {label}
        </Text>
      ) : (
        label
      )}
      {typeof value === 'string' || typeof value === 'number' ? (
        <Text
          size="sm"
          fw={500}
          {...(mono && { ff: 'var(--mantine-font-family-monospace)' })}
        >
          {value}
        </Text>
      ) : (
        value
      )}
    </div>
  )
}
