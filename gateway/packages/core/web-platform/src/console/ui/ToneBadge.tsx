// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import type { ReactElement } from 'react'
import { Badge } from '@mantine/core'
import type { Tone } from './tones'

/** Badge color per tone. `neutral` uses gray (Badge needs a concrete color). */
const BADGE_COLOR: Record<Tone, string> = {
  normal: 'green',
  warning: 'yellow',
  critical: 'red',
  neutral: 'gray',
}

/** ISA-101 status pill: color + label. Shared by the status/service cards. */
export function ToneBadge({
  tone,
  label,
}: {
  readonly tone: Tone
  readonly label: string
}): ReactElement {
  return (
    <Badge color={BADGE_COLOR[tone]} variant="light" radius="sm">
      {label}
    </Badge>
  )
}
