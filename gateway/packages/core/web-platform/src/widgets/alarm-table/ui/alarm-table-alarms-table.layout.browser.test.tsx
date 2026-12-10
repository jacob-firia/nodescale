// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * The alarm table on a desktop screen, laid out in real Chromium.
 *
 * At 1280 px the console's alarms page gives the table about 956 px; at
 * 1440 px with the alarm detail drawer open, about 732 px. The table pads
 * itself by 16 px a side, so the frames below are 32 px wider. In either room,
 * with the widest pills a row can carry ("Sensor Offline", "Acknowledged"),
 * every pill must be whole, every column, the last one included, must be on
 * screen, and the empty-state placeholder must stay hidden under a row.
 */

import { test, expect, vi, beforeAll } from 'vitest'
import { page } from 'vitest/browser'
import { render } from 'vitest-browser-react'
import { MemoryRouter } from 'react-router-dom'
import { QueryTestProviders } from '@iot/web-platform/shared/test-utils/browser'
import type { AlarmDetail as Alarm } from '@iot/web-platform/shared/api/generated/types.gen'
import { Timestamp } from '@iot/web-platform/shared/lib'
import { useAlarmsStore } from '../../../app/stores/alarms-store'

/** The widest pills a row can carry. */
const widestPills = {
  id: 'alarm-1',
  alarmId: 1,
  nodeId: 'wp-1',
  nodeName: 'Cold Storage A',
  type: 'sensor_offline',
  message: 'Temperature above temp_high threshold',
  timestamp: new Timestamp('2026-11-16T17:22:48Z'),
  active: true,
  acknowledged: true,
  sensorName: 'Probe 1',
  sensorValue: 21.5,
} as unknown as Alarm

/** The reference application's high-temperature alarm, as the console shows it. */
const coldStorage = {
  id: 'alarm-2',
  alarmId: 2,
  nodeId: 'wp-2',
  nodeName: 'Cold Storage A',
  type: 'high_temperature',
  message: 'Temperature above temp_high threshold',
  timestamp: new Timestamp('2026-11-16T17:58:56Z'),
  active: true,
  acknowledged: false,
  sensorName: null,
  sensorValue: null,
} as unknown as Alarm

let rows: Alarm[] = [widestPills]
/** What the table last asked the alarm list for. */
let asked: { sort?: string; order?: string } | undefined
/** The alarm list's last answer, for the rows it was given. */
let answer: { items: Alarm[]; result: unknown } | undefined

vi.mock('../../../entities/alarm', async importOriginal => {
  const actual =
    await importOriginal<typeof import('../../../entities/alarm')>()
  return {
    ...actual,
    useAlarmList: (params: { sort?: string; order?: string }) => {
      asked = params
      // One result per set of rows, as a query returns the same data until it
      // changes; a fresh object each render would re-open the detail panel
      // on every render.
      if (answer?.items !== rows) {
        answer = {
          items: rows,
          result: {
            data: {
              items: rows,
              totalCount: rows.length,
              page: 1,
              pageSize: 25,
            },
            isLoading: false,
            isFetching: false,
            isPending: false,
            isSuccess: true,
            error: null,
          },
        }
      }
      return answer.result
    },
  }
})

const { AlarmsTable } = await import('./alarm-table-alarms-table')

beforeAll(async () => {
  await page.viewport(1280, 900)
})

test.each([
  ['a 1280 px screen', 956 + 32],
  ['a 1440 px screen with the detail drawer open', 732 + 32],
])('on %s the alarm table fits, with its pills whole', async (_, width) => {
  rows = [widestPills]
  const screen = await render(
    <MemoryRouter>
      <div
        data-testid="frame"
        style={{ width: `${width}px`, height: '600px', display: 'flex' }}
      >
        <AlarmsTable />
      </div>
    </MemoryRouter>,
    { wrapper: QueryTestProviders }
  )
  await expect.element(screen.getByText('Cold Storage A')).toBeVisible()

  const root = screen.container
  const frame = root.querySelector<HTMLElement>('[data-testid="frame"]')!
  const frameRight = frame.getBoundingClientRect().right

  // Every pill shows its whole label.
  const labels = [
    ...root.querySelectorAll<HTMLElement>('tbody .mantine-Badge-label'),
  ]
  expect(labels.map(l => l.textContent)).toEqual([
    'Sensor Offline',
    'Acknowledged',
  ])
  for (const label of labels) {
    expect(label.scrollWidth, label.textContent!).toBeLessThanOrEqual(
      label.clientWidth
    )
  }

  // Every column, the last one included, ends inside the frame.
  const headers = [...root.querySelectorAll<HTMLElement>('thead th')]
  expect(headers.at(-1)!.textContent).toMatch(/Value/)
  for (const th of headers) {
    expect(
      th.getBoundingClientRect().right,
      th.textContent!
    ).toBeLessThanOrEqual(frameRight + 0.5)
  }

  // The placeholder for an empty table stays hidden under a row.
  const placeholder = root.querySelector('.mantine-datatable-empty-state')!
  expect(getComputedStyle(placeholder).opacity).toBe('0')
})

/**
 * Each column's natural width: what it takes when the table may be as wide
 * as its content, measured by laying the table out at max-content for a
 * moment.
 */
function naturalWidths(root: HTMLElement) {
  const table = root.querySelector('table')!
  const before = table.style.width
  table.style.width = 'max-content'
  const widths = [...root.querySelectorAll<HTMLElement>('thead th')].map(
    th => th.getBoundingClientRect().width
  )
  table.style.width = before
  return widths
}

/*
 * The console renders IBM Plex Sans; this browser falls back to the system
 * font, which sets the same row about 20 px wider. In the console the whole
 * message fits at 956 px; here the row needs about 975 px. So at 956 px this
 * pins the rule, whatever the font: Time stays on one line, and while the
 * message is cut, no other fill column keeps width its text does not need.
 * At 1000 px, room for the whole row here, the message must be whole.
 */
test.each([956, 1000])(
  'with %i px of room a short alarm keeps Time on one line and gives Message the slack',
  async room => {
    rows = [coldStorage]
    const screen = await render(
      <MemoryRouter>
        <div
          data-testid="frame"
          style={{ width: `${room + 32}px`, height: '600px', display: 'flex' }}
        >
          <AlarmsTable />
        </div>
      </MemoryRouter>,
      { wrapper: QueryTestProviders }
    )
    await expect.element(screen.getByText('Cold Storage A')).toBeVisible()
    const root = screen.container
    const cell = (n: number) =>
      root.querySelector<HTMLElement>(`tbody td:nth-child(${n})`)!
    const width = (n: number) => cell(n).getBoundingClientRect().width

    // Time: one line.
    const time = document.createRange()
    time.selectNodeContents(cell(1))
    expect(time.getBoundingClientRect().height, 'time lines').toBeLessThan(
      parseFloat(getComputedStyle(cell(1)).lineHeight) * 1.5
    )

    // Every column ends inside the room.
    const table = root.querySelector('table')!
    expect(table.getBoundingClientRect().width).toBeLessThanOrEqual(room + 0.5)

    const message = cell(4).querySelector<HTMLElement>('p')!
    expect(message.textContent).toBe('Temperature above temp_high threshold')
    const messageWhole = message.scrollWidth <= message.clientWidth
    if (room === 1000) expect(messageWhole, 'message whole').toBe(true)
    if (!messageWhole) {
      // Device Name (2) and Sensor (6) fill too; while the message is cut,
      // neither may hold width its text does not need.
      const natural = naturalWidths(root)
      expect(width(2), 'device name slack').toBeLessThanOrEqual(natural[1]! + 1)
      expect(width(6), 'sensor slack').toBeLessThanOrEqual(natural[5]! + 1)
    }
  }
)

/*
 * An operator opens the alarm list to see what just happened, so the newest
 * alarm leads, and the Time header's arrow says so.
 */
test('asks for the newest alarm first', async () => {
  rows = [coldStorage]
  const screen = await render(
    <MemoryRouter>
      <div style={{ width: '1000px', height: '600px', display: 'flex' }}>
        <AlarmsTable />
      </div>
    </MemoryRouter>,
    { wrapper: QueryTestProviders }
  )
  await expect.element(screen.getByText('Cold Storage A')).toBeVisible()
  expect(asked).toMatchObject({ sort: 'timestamp', order: 'desc' })
})

/*
 * With an alarm's detail panel open beside it, the table drops Sensor and
 * Value: the panel shows both for the alarm open, and their room goes to the
 * message.
 */
test('beside an open detail panel the table keeps Time, Device Name, Type, Message and State', async () => {
  rows = [coldStorage]
  useAlarmsStore.getState().selectAlarmId(coldStorage.id)
  try {
    const screen = await render(
      <MemoryRouter>
        <div
          style={{ width: `${732 + 32}px`, height: '600px', display: 'flex' }}
        >
          <AlarmsTable />
        </div>
      </MemoryRouter>,
      { wrapper: QueryTestProviders }
    )
    await expect.element(screen.getByText('Cold Storage A')).toBeVisible()
    const headers = [
      ...screen.container.querySelectorAll<HTMLElement>('thead th'),
    ].map(th => th.textContent!.trim())
    expect(headers).toEqual(['Time', 'Device Name', 'Type', 'Message', 'State'])
    // The message wraps onto lines there rather than ending in an ellipsis.
    const message = screen.container.querySelectorAll<HTMLElement>(
      'tbody tr:first-child td'
    )[3]!
    expect(getComputedStyle(message).whiteSpace).toBe('normal')
  } finally {
    useAlarmsStore.getState().closeDetailPanel()
  }
})

/*
 * On a tablet the Device Name header breaks over two lines and the name
 * stays on one: as wide as it is, up to 160 px, then cut with an ellipsis.
 * The message takes the rest of the row and wraps.
 */
test.each([
  ['Cold Storage A', false],
  ['Cold Storage Annex, North Wing, Bay 12', true],
])('on a tablet the name %s keeps to one line', async (name, cut) => {
  await page.viewport(768, 1024)
  rows = [{ ...coldStorage, nodeName: name }]
  try {
    const screen = await render(
      <MemoryRouter>
        <div style={{ width: '640px', height: '600px', display: 'flex' }}>
          <AlarmsTable />
        </div>
      </MemoryRouter>,
      { wrapper: QueryTestProviders }
    )
    await expect.element(screen.getByText(name)).toBeInTheDocument()
    const headers = [
      ...screen.container.querySelectorAll<HTMLElement>('thead th'),
    ].map(th => th.textContent!.trim())
    const at = headers.indexOf('Device Name')
    expect(at, 'tablet columns').toBeGreaterThanOrEqual(0)
    const link = screen.getByText(name).element() as HTMLElement
    const box = link.parentElement!
    const text = document.createRange()
    text.selectNodeContents(link)
    expect(text.getBoundingClientRect().height, 'name lines').toBeLessThan(
      parseFloat(getComputedStyle(link).lineHeight) * 1.5
    )
    expect(box.getBoundingClientRect().width).toBeLessThanOrEqual(160.5)
    expect(box.scrollWidth > box.clientWidth, 'name cut').toBe(cut)
  } finally {
    await page.viewport(1280, 900)
  }
})
