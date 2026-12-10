// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * The site list hands its state forward on drill-in.
 *
 * The persistence machinery is shared and generic — list state lives in the URL
 * query string, and `withListState` stamps it onto the deepest breadcrumb so
 * the detail page's Back button returns to the list as-left. The site list was
 * the only one of nine `DeviceNameLink` consumers that never passed a
 * `navContext`, so its links navigated with no state at all and Back landed on
 * a bare `/assets`.
 *
 * The pre-existing unit tests could not catch that: they exercise
 * `withListState` as a pure function, which was never the broken part. This
 * test asserts the wiring instead — it clicks the real column cell and reads
 * what the destination route actually received.
 */

import { describe, it, expect, afterEach } from 'vitest'
import userEvent from '@testing-library/user-event'
import { MemoryRouter, Routes, Route, useLocation } from 'react-router-dom'
import { renderWithProviders, screen, cleanup } from '@iot/web-platform/shared/test-utils'
import type { NodeSummary } from '@iot/web-platform/shared/api'
import type { NavigationContext } from '@iot/web-platform/shared/lib'
import { makeDeviceColumns } from './asset-list-assets-data-grid'

afterEach(cleanup)

const LIST_URL = '/assets?search=R1&status=alarm&page=2'

function makeDevice(): NodeSummary {
  return {
    id: 'wp-1',
    name: 'R1-3',
    online: true,
    nodeStatus: 'online',
    activeAlarmCount: 0,
    hasUnacknowledged: false,
    doId: false,
  } as NodeSummary
}

/** Renders whatever navigation state the detail route was handed. */
function DetailProbe() {
  const location = useLocation()
  return (
    <div data-testid="nav-state">{JSON.stringify(location.state ?? null)}</div>
  )
}

/** Render the real `name` column cell at a list URL that carries state. */
function renderNameCell(kind: 'row' | 'card') {
  const columns = makeDeviceColumns(new Map<string, unknown>())
  const nameColumn = columns.find(c => c.id === 'name')
  if (!nameColumn) throw new Error('the name column disappeared')

  const device = makeDevice()
  const cell =
    kind === 'card'
      ? nameColumn.cardCell?.(device)
      : // The TanStack cell contract, narrowed to what this cell reads.
        nameColumn.cell?.({ row: { original: device } } as never)

  return renderWithProviders(
    <MemoryRouter initialEntries={[LIST_URL]}>
      <Routes>
        <Route path="/assets" element={<>{cell}</>} />
        <Route path="/assets/devices/:id" element={<DetailProbe />} />
      </Routes>
    </MemoryRouter>
  )
}

async function clickThroughAndReadState(
  kind: 'row' | 'card'
): Promise<NavigationContext | null> {
  renderNameCell(kind)
  await userEvent.click(screen.getByRole('link', { name: /R1-3/ }))
  const raw = screen.getByTestId('nav-state').textContent
  return JSON.parse(raw ?? 'null') as NavigationContext | null
}

describe.each(['row', 'card'] as const)(
  'site list %s name link',
  (kind: 'row' | 'card') => {
    it('hands the detail page a navigation context', async () => {
      const state = await clickThroughAndReadState(kind)

      expect(state).not.toBeNull()
      expect(state?.fromSection).toBe('/assets')
    })

    it('carries the list query string on the Back target', async () => {
      const state = await clickThroughAndReadState(kind)

      // The deepest crumb is what `deriveBackTarget` returns, so this is
      // literally where Back will go.
      const crumbs = state?.breadcrumbs ?? []
      expect(crumbs.at(-1)?.to).toBe(LIST_URL)
      expect(crumbs.at(-1)?.label).toBe('Site List')
    })
  }
)
