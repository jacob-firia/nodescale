// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import { afterEach, describe, expect, it } from 'vitest'
import { cleanup, render, screen } from '@testing-library/react'
import { MantineProvider } from '@mantine/core'
import type { AlarmType } from '../../../shared/api/generated/types.gen'
import { AlarmTypeBadge } from './alarm-type-badge'

function renderBadge(type: string) {
  render(
    <MantineProvider>
      <AlarmTypeBadge type={type as AlarmType} />
    </MantineProvider>
  )
}

afterEach(cleanup)

describe('AlarmTypeBadge', () => {
  it('names a type a pack adds in its own words', () => {
    renderBadge('door_ajar')
    expect(screen.getByRole('status')).toHaveAccessibleName(
      'Alarm type: Door Ajar'
    )
  })

  it('keeps the table label for a core type', () => {
    renderBadge('low_battery')
    expect(screen.getByRole('status')).toHaveAccessibleName(
      'Alarm type: Low Battery'
    )
  })
})
