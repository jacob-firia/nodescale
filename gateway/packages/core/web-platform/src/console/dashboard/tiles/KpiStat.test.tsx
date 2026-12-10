// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import { afterEach, describe, expect, it } from 'vitest'
import { cleanup, render, screen } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { MantineProvider } from '@mantine/core'
import {
  IconAlertTriangle,
  IconCircleCheck,
  IconDevices,
} from '@tabler/icons-react'
import { KpiStat } from './KpiStat'
import { alarmsKpiIcon } from './fleet-kpis.container'
import { toAlarmsKpi } from './fleet-kpis.vm'
import type { KpiVm } from './fleet-kpis.vm'

afterEach(cleanup)

function tile(vm: KpiVm): HTMLElement {
  const { container } = render(
    <MantineProvider env="test">
      <KpiStat vm={vm} icon={IconDevices} />
    </MantineProvider>
  )
  return container.querySelector<HTMLElement>('.mantine-ThemeIcon-root')!
}

const vm = (tone: KpiVm['tone']): KpiVm => ({
  value: '1',
  label: 'Devices Online',
  description: null,
  tone,
})

describe('KpiStat icon tile', () => {
  it('takes the colour of what it reports, not the brand', () => {
    expect(tile(vm('normal')).getAttribute('style')).toContain(
      '--mantine-color-green-'
    )
    cleanup()
    expect(tile(vm('critical')).getAttribute('style')).toContain(
      '--mantine-color-red-'
    )
    cleanup()
    expect(tile(vm('warning')).getAttribute('style')).toContain(
      '--mantine-color-yellow-'
    )
  })

  it('is a quiet grey tile when there is nothing to report', () => {
    const el = tile(vm('neutral'))
    expect(el).toHaveAttribute('data-variant', 'light')
    expect(el.getAttribute('style')).toContain('--mantine-color-gray-light')
  })
})

describe('Active Alarms tile icon', () => {
  it('is a check when nothing is in alarm, a warning sign otherwise', () => {
    const clear = toAlarmsKpi({
      activeUnacknowledged: 0,
      activeAcknowledged: 0,
    })
    const active = toAlarmsKpi({
      activeUnacknowledged: 1,
      activeAcknowledged: 0,
    })
    expect(alarmsKpiIcon(clear)).toBe(IconCircleCheck)
    expect(alarmsKpiIcon(active)).toBe(IconAlertTriangle)
  })
})

describe('KpiStat sub-line', () => {
  function render_(v: KpiVm) {
    return render(
      <MantineProvider env="test">
        <MemoryRouter>
          <KpiStat vm={v} icon={IconDevices} />
        </MemoryRouter>
      </MantineProvider>
    )
  }

  it('is a link when the view model gives it a destination', () => {
    render_({
      ...vm('normal'),
      description: '2 in setup',
      descriptionTo: '/devices?status=pending',
    })
    expect(screen.getByRole('link', { name: '2 in setup' })).toHaveAttribute(
      'href',
      '/devices?status=pending'
    )
  })

  it('is plain text otherwise', () => {
    render_({ ...vm('normal'), description: '0 offline' })
    expect(screen.getByText('0 offline').closest('a')).toBeNull()
  })
})
