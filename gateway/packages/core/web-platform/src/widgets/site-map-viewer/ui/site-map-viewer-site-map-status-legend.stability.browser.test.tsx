// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import { test, expect } from 'vitest'
import { render } from 'vitest-browser-react'
import { TestProviders } from '../../../shared/test-utils/browser-test-utils'

import { SiteMapStatusLegend } from './site-map-viewer-site-map-status-legend'
import { toFleetStatusLegendRows } from '../model/site-map.presenters'

const QUIET_FLEET = toFleetStatusLegendRows([
  { lat: 1, lng: 1, online: true, nodeStatus: 'normal', inService: true },
  { lat: 1, lng: 1, online: true, nodeStatus: 'normal', inService: true },
])

const NOISY_FLEET = toFleetStatusLegendRows([
  { lat: 1, lng: 1, online: true, nodeStatus: 'alarm', inService: true },
  { lat: 1, lng: 1, online: true, nodeStatus: 'rtn', inService: true },
  { lat: 1, lng: 1, online: false, nodeStatus: 'normal', inService: true },
  {
    lat: null,
    lng: null,
    online: true,
    nodeStatus: 'pending',
    inService: true,
  },
])

test('legend width holds as counts change', async () => {
  const screen = await render(
    <div style={{ width: 400, height: 400, position: 'relative' }}>
      <SiteMapStatusLegend rows={QUIET_FLEET} withoutPositionLabel={null} />
    </div>,
    { wrapper: TestProviders }
  )

  const legend = screen.container.querySelector(
    '[aria-label="Device status legend"]'
  )!
  const baseWidth = legend.getBoundingClientRect().width
  const baseHeight = legend.getBoundingClientRect().height

  // Counts move; the key must not jump around under the operator's eye.
  await screen.rerender(
    <div style={{ width: 400, height: 400, position: 'relative' }}>
      <SiteMapStatusLegend rows={NOISY_FLEET} withoutPositionLabel={null} />
    </div>
  )
  const after = screen.container
    .querySelector('[aria-label="Device status legend"]')!
    .getBoundingClientRect()
  expect(after.width).toBe(baseWidth)
  expect(after.height).toBe(baseHeight)
})

test('lists every status even when the fleet is entirely quiet', async () => {
  const screen = await render(
    <SiteMapStatusLegend rows={QUIET_FLEET} withoutPositionLabel={null} />,
    { wrapper: TestProviders }
  )

  const text = screen.container.textContent ?? ''
  for (const label of [
    'Alarm',
    'Cleared, unacked',
    'Acknowledged',
    'Normal',
    'Commissioning',
    'Offline',
  ]) {
    expect(text).toContain(label)
  }
})

test('surfaces the unplaced-device count when there is one', async () => {
  const screen = await render(
    <SiteMapStatusLegend
      rows={NOISY_FLEET}
      withoutPositionLabel="1 device without position"
    />,
    { wrapper: TestProviders }
  )
  expect(screen.container.textContent).toContain('1 device without position')
})

test('stays silent when every device is placed', async () => {
  const screen = await render(
    <SiteMapStatusLegend rows={NOISY_FLEET} withoutPositionLabel={null} />,
    { wrapper: TestProviders }
  )
  expect(screen.container.textContent).not.toContain('without position')
})
