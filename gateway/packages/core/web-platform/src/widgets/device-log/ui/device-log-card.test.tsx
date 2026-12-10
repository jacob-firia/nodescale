// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * The device log card against a stand-in gateway: it lists the node's records
 * newest first with their level, source and time (or uptime), marks the
 * records the ring lost, shows an undecoded record as its token, says so when
 * a node has sent nothing or the gateway reads no node logs, and "Read"
 * replaces the list with what the gateway read.
 */
import { afterEach, describe, expect, it, vi } from 'vitest'
import userEvent from '@testing-library/user-event'
import {
  cleanup,
  renderWithProviders,
  screen,
  within,
} from '@iot/web-platform/shared/test-utils'
import { signInAs, signOut } from '../../../shared/test-utils/sign-in-as'

import { DeviceLogApiProvider, type DeviceLogApi } from '../api/device-log-api'
import { wireRecord, wireResponse } from '../test/fixtures'
import {
  DEVICE_LOG_EMPTY,
  DEVICE_LOG_UNAVAILABLE,
  DeviceLogCard,
} from './device-log-card'

afterEach(() => {
  cleanup()
  signOut()
})

function renderCard(api: DeviceLogApi) {
  return renderWithProviders(
    <DeviceLogApiProvider api={api}>
      <DeviceLogCard nodeId="WP 1" />
    </DeviceLogApiProvider>
  )
}

function apiAnswering(
  get: unknown,
  post: unknown = get
): DeviceLogApi & {
  get: ReturnType<typeof vi.fn>
  post: ReturnType<typeof vi.fn>
} {
  return {
    get: vi.fn(() => Promise.resolve(get)),
    post: vi.fn(() => Promise.resolve(post)),
  }
}

describe('DeviceLogCard', () => {
  it('lists the records newest first, with a lost marker and the reader footer', async () => {
    const api = apiAnswering(
      wireResponse([
        wireRecord({
          seq: 44,
          level: 'ERROR',
          source: 'app',
          text: 'sensor: i2c timeout',
        }),
        wireRecord({ seq: 41, time: null, lostBefore: 2 }),
        wireRecord({
          seq: 38,
          text: null,
          token: 'deadbeef',
          argsHex: '0102ff',
        }),
      ])
    )
    renderCard(api)

    const table = await screen.findByRole('table', { name: 'Log records' })
    const rows = within(table).getAllByRole('row').slice(1)
    expect(rows).toHaveLength(4)
    expect(within(rows[0]!).getByText('ERROR')).toBeInTheDocument()
    expect(within(rows[0]!).getByText('app')).toBeInTheDocument()
    expect(
      within(rows[0]!).getByText('sensor: i2c timeout')
    ).toBeInTheDocument()
    expect(within(rows[1]!).getByText('uptime 12m 3s')).toBeInTheDocument()
    expect(within(rows[2]!).getByText('2 records lost')).toBeInTheDocument()
    expect(within(rows[3]!).getByText(/deadbeef 0102ff/)).toBeInTheDocument()
    expect(within(rows[3]!).getByText(/undecoded/)).toBeInTheDocument()

    const footer = screen.getByText(/^Last checked .* · 1 failed$/)
    expect(footer).toHaveAttribute('title', '4 reads · 1 failed · 142 formats')
    expect(api.get).toHaveBeenCalledWith('/nodes/WP%201/log?limit=200')
  })

  it('says a node that has sent nothing has no records, rather than hiding', async () => {
    renderCard(apiAnswering(wireResponse([])))

    expect(await screen.findByText(DEVICE_LOG_EMPTY)).toBeInTheDocument()
    expect(
      screen.getByRole('button', { name: 'Read the device log' })
    ).toBeEnabled()
  })

  it('words the empty log so it is true of nodes with and without a log', async () => {
    // The gateway answers a node with a quiet log and a node that keeps no log
    // with the same empty list, so the sentence names both. Written out here
    // because the test above reads the constant and would pass on any text.
    renderCard(apiAnswering(wireResponse([])))

    expect(
      await screen.findByText(
        'No log records from this node. A node that keeps a log sends its warnings here; a node that keeps none never shows a record.'
      )
    ).toBeInTheDocument()
  })

  it('says so when the gateway runs no node log, and offers no read', async () => {
    const api: DeviceLogApi = {
      get: vi.fn(() =>
        Promise.reject(Object.assign(new Error('unavailable'), { status: 503 }))
      ),
      post: vi.fn(),
    }
    renderCard(api)

    expect(await screen.findByText(DEVICE_LOG_UNAVAILABLE)).toBeInTheDocument()
    expect(
      screen.getByRole('button', { name: 'Read the device log' })
    ).toBeDisabled()
  })

  it('"Read" polls the node and shows what came back', async () => {
    const user = userEvent.setup()
    const api = apiAnswering(
      wireResponse([]),
      wireResponse([wireRecord({ text: 'ota: image rejected' })])
    )
    renderCard(api)

    await screen.findByText(DEVICE_LOG_EMPTY)
    await user.click(
      screen.getByRole('button', { name: 'Read the device log' })
    )

    expect(await screen.findByText('ota: image rejected')).toBeInTheDocument()
    expect(api.post).toHaveBeenCalledWith(
      '/nodes/WP%201/log/read?limit=200'
    )
  })

  it('a viewer neither fetches the log nor is offered Read: reading it is an operator\'s', () => {
    signInAs('viewer')
    const api = apiAnswering(
      wireResponse([wireRecord({ seq: 1, text: 'ota: image rejected' })])
    )
    renderCard(api)
    expect(api.get).not.toHaveBeenCalled()
    expect(screen.queryByText('ota: image rejected')).toBeNull()
    expect(
      screen.queryByRole('button', { name: 'Read the device log' })
    ).toBeNull()
  })
})
