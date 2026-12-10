// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import { afterEach, describe, expect, it } from 'vitest'
import { cleanup, screen, within } from '@testing-library/react'
import type { ChecklistItem } from '../../shared/api/generated/types.gen'
import { renderWithApp } from '../test-utils/render'
import { SetupChip, SetupStrip, setupSummary, TodoRow, TodoTag } from './setup-status'

afterEach(cleanup)

function item(kind: ChecklistItem['kind'], label: string, state: ChecklistItem['state']): ChecklistItem {
  return { kind, label, state, featureSet: null, propertyName: null, action: null }
}

/** Shipping Office in the setup fleet: named, its sample interval and service still to do. */
const OFFICE: ChecklistItem[] = [
  item('name', 'Name', 'done'),
  item('setting', 'Sample interval', 'missing'),
  item('in_service', 'In service', 'missing'),
]

describe('setupSummary', () => {
  it('counts what is left against the whole list, in the checklist order', () => {
    const summary = setupSummary(OFFICE)
    expect(summary.total).toBe(3)
    expect(summary.left.map(i => i.label)).toEqual(['Sample interval', 'In service'])
    expect(summary.text).toBe('2 of 3 left: Sample interval · In service')
  })

  it('counts a write still waiting for the node as left', () => {
    const summary = setupSummary([item('name', 'Name', 'done'), item('setting', 'Sample interval', 'pending')])
    expect(summary.text).toBe('1 of 2 left: Sample interval')
  })

  it('says nothing when every item is done', () => {
    expect(setupSummary(OFFICE.map(i => ({ ...i, state: 'done' as const }))).text).toBe('')
  })
})

describe('SetupChip', () => {
  it('reads Setup', () => {
    renderWithApp(<SetupChip />)
    expect(screen.getByText('Setup')).toBeTruthy()
  })
})

describe('SetupStrip', () => {
  it('is a region named Setup with the heading, what is left and a link to Settings', () => {
    renderWithApp(<SetupStrip items={OFFICE} to="/devices/node-env-office/settings" />)
    const strip = screen.getByRole('region', { name: 'Setup' })
    expect(within(strip).getByText('Setup')).toBeTruthy()
    expect(within(strip).getByRole('heading', { level: 3, name: 'Not in service yet' })).toBeTruthy()
    expect(within(strip).getByText('2 of 3 left: Sample interval · In service')).toBeTruthy()
    const link = within(strip).getByRole('link', { name: 'Finish in Settings' })
    expect(link.getAttribute('href')).toBe('/devices/node-env-office/settings')
  })

  it('draws nothing for a finished node', () => {
    renderWithApp(<SetupStrip items={OFFICE.map(i => ({ ...i, state: 'done' as const }))} to="/x" />)
    expect(screen.queryByRole('region', { name: 'Setup' })).toBeNull()
  })
})

describe('TodoTag and TodoRow', () => {
  it('tags an item To do or Done', () => {
    renderWithApp(
      <>
        <TodoTag done={false} />
        <TodoTag done />
      </>
    )
    expect(screen.getByText('To do')).toBeTruthy()
    expect(screen.getByText('Done')).toBeTruthy()
  })

  it('marks only a row still to do', () => {
    renderWithApp(
      <>
        <TodoRow todo>Sample interval</TodoRow>
        <TodoRow todo={false} className="row">
          Heater
        </TodoRow>
      </>
    )
    const todo = screen.getByText('Sample interval')
    const plain = screen.getByText('Heater')
    expect(todo.getAttribute('data-todo')).toBe('true')
    expect(todo.className).not.toBe('')
    expect(plain.hasAttribute('data-todo')).toBe(false)
    expect(plain.className).toBe('row')
  })
})
