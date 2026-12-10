// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * The dashboard's Active Alarms tile reads the same alarm counts as the rail
 * badge and the Alarms page, so acknowledging an alarm refreshes it at once
 * rather than on its next poll. The Devices Online tile reads the platform's
 * device list, the whole fleet however many pages it takes.
 */
import type { ReactElement } from 'react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { cleanup, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { useAcknowledgeAlarm } from '../../../features/acknowledge-alarm'
import { envelope, stubApi } from '../../test-utils/api-stub'
import { renderWithApp } from '../../test-utils/render'
import { genericDevice } from '../../test-utils/device-fixtures'
import { AlarmsKpi, DevicesOnlineKpi } from './fleet-kpis.container'

afterEach(cleanup)

function counts(unacknowledged: number, acknowledged: number) {
  return envelope({
    activeAcknowledged: acknowledged,
    activeUnacknowledged: unacknowledged,
    annunciated: unacknowledged,
    byCausality: {},
    rtn: 0,
    total: unacknowledged + acknowledged,
  })
}

function AcknowledgeButton(): ReactElement {
  const acknowledge = useAcknowledgeAlarm()
  return (
    <button onClick={() => acknowledge.mutate({ alarmId: 'alarm-1' })}>
      Acknowledge
    </button>
  )
}

describe('the Active Alarms tile', () => {
  afterEach(() => vi.unstubAllGlobals())

  it('shows an acknowledgement as soon as the gateway records it', async () => {
    let acknowledged = false
    stubApi({
      'GET /v1/alarms/counts': () =>
        acknowledged
          ? { status: 200, body: counts(0, 1) }
          : { status: 200, body: counts(1, 0) },
      'POST /v1/alarms/alarm-1/acknowledge': () => {
        acknowledged = true
        return { status: 200, body: envelope({ success: true }) }
      },
    })
    renderWithApp(
      <>
        <AlarmsKpi />
        <AcknowledgeButton />
      </>
    )

    expect(await screen.findByText('1 unacknowledged')).toBeInTheDocument()

    await userEvent.click(screen.getByRole('button', { name: 'Acknowledge' }))

    // Well inside every poll interval: only the acknowledgement's own
    // refresh can bring the new count in time.
    expect(
      await screen.findByText('1 acknowledged', {}, { timeout: 2000 })
    ).toBeInTheDocument()
    expect(screen.queryByText('1 unacknowledged')).toBeNull()
  })
})

describe('the Devices Online tile', () => {
  afterEach(() => vi.unstubAllGlobals())

  it('counts a fleet longer than one page in full', async () => {
    const page = (items: unknown[], n: number, hasMore: boolean) => ({
      status: 200,
      body: envelope({ items, totalCount: 3, hasMore, page: n, pageSize: 200 }),
    })
    stubApi({
      'GET /v1/devices/view-models?pageSize=200': page(
        [genericDevice({ id: 'N-1' }), genericDevice({ id: 'N-2' })],
        1,
        true
      ),
      'GET /v1/devices/view-models?pageSize=200&page=2': page(
        [genericDevice({ id: 'N-3', isOnline: false })],
        2,
        false
      ),
    })
    renderWithApp(<DevicesOnlineKpi />)

    expect(await screen.findByText('2 / 3')).toBeInTheDocument()
  })
})
