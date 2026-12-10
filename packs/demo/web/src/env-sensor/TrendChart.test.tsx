// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import { describe, expect, it } from 'vitest'
import { screen } from '@testing-library/react'

import type { EnvMetricVm } from '@/env-sensor/trend-card/env-trend.vm'
import { renderWithApp } from '@iot/web-platform/console/test-utils'
import { TrendChart } from './TrendChart'

const HOUR = 1 / 60
const metric: EnvMetricVm = {
  series: [0, 1, 2, 3].map(i => ({
    hoursAgo: (3 - i) * HOUR,
    value: 12 + i * 0.1,
  })),
  current: 12.3,
  currentLabel: '12.3\u00a0°C',
  min: 0,
  max: 15,
  rangeLabel: '',
  status: 'high',
  statusLabel: 'High',
  high: 8,
  low: null,
  unit: '°C',
  hasSeries: true,
  hasValue: true,
}

describe('TrendChart', () => {
  it('frames the plot with whole-pixel borders in the panel border colour', () => {
    renderWithApp(
      <TrendChart
        label="Temperature"
        metric={metric}
        newestAt={null}
        color="orange"
      />
    )
    const plot = screen.getByRole('img', { name: /Temperature trend/ })
    const frame = plot.querySelector('svg')!.parentElement!
    expect(frame.style.borderLeft).toBe(
      '1px solid var(--ct-color-border-panel)'
    )
    expect(frame.style.borderBottom).toBe(
      '1px solid var(--ct-color-border-panel)'
    )
    expect(plot.style.columnGap).toBe('8px')
  })

  it('keeps a threshold label’s unit on its number’s line', () => {
    renderWithApp(
      <TrendChart
        label="Temperature"
        metric={metric}
        newestAt={null}
        color="orange"
      />
    )
    // The text matcher folds every space, so compare the text itself.
    expect(screen.getByText(/^High alarm 8\.0/).textContent).toBe(
      'High alarm 8.0\u00a0°C'
    )
  })
})
