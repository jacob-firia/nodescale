// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * DataTable — how the desktop table lays out in a real browser.
 *
 * Layout depends on CSS that jsdom never applies, so these run in Chromium.
 * The browser setup loads only Mantine's own stylesheet: whatever else the
 * table needs to look right, the table has to bring with it, exactly as it
 * must in an app that never heard of mantine-datatable.
 */

import { test, expect, beforeAll } from 'vitest'
import { page } from 'vitest/browser'
import { render } from 'vitest-browser-react'
import { Badge } from '@mantine/core'
import { TestProviders } from '../../../shared/test-utils/browser-test-utils'
import { DataTable } from './DataTable'
import type { DataTableColumn } from '../domain/data-table.types'

type Row = { id: string; name: string }
type Alarm = { id: string; message: string; kind: string; when: string }

const noop = () => {}

// A desktop screen: the default browser viewport is a phone's, where the
// table renders cards instead.
beforeAll(async () => {
  await page.viewport(1280, 900)
})

test('a table with a row does not also show its "no records" placeholder', async () => {
  const columns: DataTableColumn<Row>[] = [
    { accessorKey: 'id', header: 'ID' },
    { accessorKey: 'name', header: 'Name' },
  ]
  const screen = await render(
    <div style={{ width: '800px', height: '400px', display: 'flex' }}>
      <DataTable<Row>
        data={[{ id: '1', name: 'Cold Storage A' }]}
        columns={columns}
        getRowId={row => row.id}
        pagination={{ page: 1, pageSize: 25, totalItems: 1, totalPages: 1 }}
        onPageChange={noop}
        onPageSizeChange={noop}
      />
    </div>,
    { wrapper: TestProviders }
  )
  await expect.element(screen.getByText('Cold Storage A')).toBeVisible()

  // mantine-datatable always renders its empty state and hides it with its
  // own stylesheet until the table has no records.
  const placeholder = screen.container.querySelector(
    '.mantine-datatable-empty-state'
  )
  expect(placeholder).not.toBeNull()
  expect(getComputedStyle(placeholder!).opacity).toBe('0')
})

/**
 * A table shaped like an alarm list: a fixed time column, a long message that
 * fills, a pill whose `size` is narrower than the pill, and a fixed value
 * column. The fixed sizes alone are wider than the container.
 */
function AlarmLike({ width }: { width: number }) {
  const columns: DataTableColumn<Alarm>[] = [
    { accessorKey: 'when', header: 'Time', size: 180 },
    {
      accessorKey: 'message',
      header: 'Message',
      size: 300,
      fit: 'fill',
      truncate: true,
    },
    {
      accessorKey: 'kind',
      header: 'Type',
      size: 60,
      fit: 'content',
      cell: ({ getValue }) => (
        <Badge color="red" leftSection={<span>!</span>}>
          {getValue() as string}
        </Badge>
      ),
    },
    { accessorKey: 'id', header: 'Value', size: 80 },
  ]
  return (
    <div
      data-testid="frame"
      style={{ width: `${width}px`, height: '300px', display: 'flex' }}
    >
      <DataTable<Alarm>
        data={[
          {
            id: 'a1',
            when: 'Nov 16, 2026, 5:22:48 PM',
            message:
              'Temperature above temp_high threshold, and has stayed above it for longer than the hold-off allows',
            kind: 'Sensor Offline',
          },
        ]}
        columns={columns}
        getRowId={row => row.id}
        pagination={{ page: 1, pageSize: 25, totalItems: 1, totalPages: 1 }}
        onPageChange={noop}
        onPageSizeChange={noop}
      />
    </div>
  )
}

function measure(container: HTMLElement) {
  const table = container.querySelector('table')!
  const frame = container.querySelector<HTMLElement>('[data-testid="frame"]')!
  const label = container.querySelector<HTMLElement>(
    'tbody .mantine-Badge-label'
  )!
  return {
    tableWidth: table.getBoundingClientRect().width,
    frameWidth: frame.clientWidth,
    labelCut: label.scrollWidth > label.clientWidth,
  }
}

test('a content-fitted column holds its pill whole, past its size', async () => {
  const screen = await render(<AlarmLike width={900} />, {
    wrapper: TestProviders,
  })
  await expect.element(screen.getByText('Sensor Offline')).toBeVisible()

  expect(measure(screen.container).labelCut).toBe(false)
})

test('a fill column keeps the table inside its container', async () => {
  const screen = await render(<AlarmLike width={700} />, {
    wrapper: TestProviders,
  })
  await expect.element(screen.getByText('Sensor Offline')).toBeVisible()

  const m = measure(screen.container)
  expect(m.tableWidth).toBeLessThanOrEqual(m.frameWidth)
  expect(m.labelCut).toBe(false)
  // The long message gives way, not the pill: it ends in an ellipsis.
  const message = screen.container.querySelector<HTMLElement>(
    'tbody td:nth-child(2) p'
  )!
  expect(message.scrollWidth).toBeGreaterThan(message.clientWidth)
})

test('fill columns share the room by how much text each holds', async () => {
  type Pair = { id: string; short: string; long: string }
  const columns: DataTableColumn<Pair>[] = [
    { accessorKey: 'short', header: 'Name', fit: 'fill', truncate: true },
    { accessorKey: 'long', header: 'Note', fit: 'fill', truncate: true },
  ]
  const screen = await render(
    <div
      data-testid="frame"
      style={{ width: '520px', height: '300px', display: 'flex' }}
    >
      <DataTable<Pair>
        data={[
          {
            id: 'p1',
            short: 'Cold A',
            long: 'Temperature above temp_high threshold',
          },
        ]}
        columns={columns}
        getRowId={row => row.id}
        pagination={{ page: 1, pageSize: 25, totalItems: 1, totalPages: 1 }}
        onPageChange={noop}
        onPageSizeChange={noop}
      />
    </div>,
    { wrapper: TestProviders }
  )
  await expect.element(screen.getByText('Cold A')).toBeVisible()

  // Room for both: neither is cut, so the short one did not take half.
  for (const text of ['Cold A', 'Temperature above temp_high threshold']) {
    const p = [...screen.container.querySelectorAll<HTMLElement>('tbody p')].find(
      e => e.textContent === text
    )!
    expect(p.scrollWidth, text).toBeLessThanOrEqual(p.clientWidth)
  }
})
