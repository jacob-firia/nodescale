// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import { render, screen, cleanup } from '@testing-library/react'
import { MantineProvider } from '@mantine/core'
import { afterEach, describe, expect, test } from 'vitest'

import { Timestamp } from '../../../shared/lib/timestamp'
import { AttributionLine } from './AttributionLine'

function renderWithProvider(ui: React.ReactElement) {
  return render(<MantineProvider>{ui}</MantineProvider>)
}

afterEach(cleanup)

const TS = new Timestamp(Date.UTC(2026, 3, 28, 12, 0, 0))

describe('AttributionLine', () => {
  test('verb="Last changed" reproduces the AuditFooter wording (time then "by {actor}")', () => {
    renderWithProvider(
      <AttributionLine verb="Last changed" actor="admin" at={TS} withDivider />
    )
    expect(screen.getByText(/Last changed.*by admin/)).toBeTruthy()
    expect(screen.getByRole('separator')).toBeTruthy()
  })

  test('verb="Last changed" with a null timestamp keeps "Last changed … by {actor}"', () => {
    renderWithProvider(
      <AttributionLine verb="Last changed" actor="alice" at={null} />
    )
    expect(screen.getByText(/Last changed.*by alice/)).toBeTruthy()
  })

  test('verb="Set by" renders actor-first with a middot separator', () => {
    renderWithProvider(
      <AttributionLine verb="Set by" actor="Scheduler" at={TS} />
    )
    expect(screen.getByText(/Set by Scheduler/)).toBeTruthy()
  })

  test('actor null falls back to "system"', () => {
    renderWithProvider(<AttributionLine verb="Set by" actor={null} at={TS} />)
    expect(screen.getByText(/Set by system/)).toBeTruthy()
  })

  test('renders nothing when actor and at are both null', () => {
    renderWithProvider(<AttributionLine verb="Set by" actor={null} at={null} />)
    expect(screen.queryByText(/Set by|Last changed/)).toBeNull()
  })

  test('omits the leading divider when withDivider is not set', () => {
    renderWithProvider(
      <AttributionLine verb="Last changed" actor="admin" at={TS} />
    )
    expect(screen.queryByRole('separator')).toBeNull()
  })
})
