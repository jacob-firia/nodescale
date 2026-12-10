// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import { afterEach, describe, expect, it } from 'vitest'
import { cleanup, render, screen } from '@testing-library/react'
import { MantineProvider } from '@mantine/core'
import { TagPresenceCard } from './TagPresenceCard'
import { toTagPresenceViewModel } from './tag-presence.vm'

afterEach(cleanup)

type Tag = Parameters<typeof toTagPresenceViewModel>[0][number]
const tag = (label: string): Tag => ({
  freshness: 'live',
  commissionedType: null,
  label,
  mac: label,
  observingNodeCount: 1,
})

function renderCard(names: string[]) {
  render(
    <MantineProvider env="test">
      <TagPresenceCard vm={toTagPresenceViewModel(names.map(tag), [])} />
    </MantineProvider>
  )
}

describe('TagPresenceCard', () => {
  it('lists all six tags with no count of more', () => {
    renderCard(['A', 'B', 'C', 'D', 'E', 'F'])
    for (const n of ['A', 'B', 'C', 'D', 'E', 'F'])
      expect(screen.getByText(n)).toBeInTheDocument()
    expect(screen.queryByText(/more/)).toBeNull()
  })

  it('over six, lists five and counts the rest', () => {
    renderCard(['A', 'B', 'C', 'D', 'E', 'F', 'G'])
    expect(screen.queryByText('F')).toBeNull()
    expect(screen.getByText('+2 more')).toBeInTheDocument()
    expect(screen.queryByRole('link')).toBeNull()
  })
})
