// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * Pins the device panel's type badge, which reads colour + icon + label off
 * the resolved kind rather than switching on device kind. That turns "the
 * badge is right" from a compile-time fact into a registration-time one — and
 * an unregistered kind fails quietly, as a plausible grey "Unknown" chip next
 * to a device that is plainly not unknown. These tests are the alarm for that.
 *
 * Deliberately kind-agnostic: the fixtures below are a fake definition with a
 * fake colour, not a real product kind. Which product kind is blue is a pack
 * claim, pinned in the owning pack's own badge test; what is pinned here is
 * that the panel asks the registry at all and renders what it gets back.
 */
import { z } from 'zod'

import { afterEach, describe, expect, test } from 'vitest'
import { cleanup, screen } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
// The panel reads fleet sync state through a query, so a bare MantineProvider
// cannot mount it -- the shared wrapper supplies the query
// client alongside the theme. The router stays explicit because the wrapper
// deliberately installs no routing.
import { renderWithProviders } from '../../../shared/test-utils/render'
import {
  installActiveDeviceRegistry,
  resetActiveDeviceRegistry,
  type DeviceKindDefinition,
} from '@iot/web-platform'

import type { NodeSummaryDomainEntry as NodeSummary } from '../../../entities/node/model/node-summary.types'
import { DevicePanelContent } from './site-map-viewer-site-map-device-panel'

const FakeIcon = () => <svg data-testid="kind-icon" />

/**
 * A definition carrying only what the badge reads. Cast because the contract
 * requires slots (`vmSchema`, `detailTabs`, `overviewView`) this surface never
 * touches, and stubbing them would say the badge depends on them.
 */
const fakeKind = {
  kind: 'widget',
  label: 'Widget',
  color: 'lime',
  icon: FakeIcon,
} as unknown as DeviceKindDefinition

/**
 * Only the fields the panel reads. Cast for the same reason: the generated
 * summary carries ~30 fields, and spelling them all out would imply the badge
 * cares about them.
 */
const node = {
  id: 'wp-1',
  name: 'Node-42',
  online: true,
  nodeStatus: 'normal',
  primaryTemp: null,
  activeAlarmCount: 0,
  hasUnacknowledged: false,
  alarmingSensorIds: [],
  tempSensorCount: 0,
} as unknown as NodeSummary

const install = (definition: DeviceKindDefinition) =>
  installActiveDeviceRegistry({
    resolveDefinition: () => definition,
    deviceKind: () => undefined,
    deviceKinds: () => [],
    viewModelUnion: () => z.object({ kind: z.string(), id: z.string() }),
  })

afterEach(() => {
  cleanup()
  resetActiveDeviceRegistry()
})

const renderPanel = () =>
  renderWithProviders(
    <MemoryRouter>
      <DevicePanelContent node={node} />
    </MemoryRouter>
  )

describe('DevicePanelContent type badge', () => {
  test("shows the resolved kind's label", () => {
    install(fakeKind)
    renderPanel()
    expect(screen.getByLabelText('Device type: Widget')).toBeInTheDocument()
  })

  test("shows the resolved kind's icon", () => {
    install(fakeKind)
    renderPanel()
    expect(screen.getByTestId('kind-icon')).toBeInTheDocument()
  })

  test('lets an active capability override the badge', () => {
    // The kind alone cannot express this: a capability shares its base kind's wire kind but displays as itself.
    install({
      ...fakeKind,
      capabilities: [{ flag: 'special', label: 'Special', color: 'grape' }],
    } as unknown as DeviceKindDefinition)
    renderWithProviders(
      <MemoryRouter>
        <DevicePanelContent
          node={
            {
              ...node,
              roles: { special: true },
            } as unknown as NodeSummary
          }
        />
      </MemoryRouter>
    )
    expect(screen.getByLabelText('Device type: Special')).toBeInTheDocument()
  })

  test('falls back to Unknown when no shell installed a registry', () => {
    // The no-pack demo shell. Absent information should read as absent, not as
    // whichever kind happened to be first in a hard-coded switch.
    renderPanel()
    expect(screen.getByLabelText('Device type: Unknown')).toBeInTheDocument()
  })
})
