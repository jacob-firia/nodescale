// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * The site map's write controls, by role.
 *
 * A viewer gets no live control for a write the gateway would refuse: no
 * overlay tool, and the device's and gateway's Edit Position (the way into
 * the marker drag) disabled with the reason. A role at the route's minimum
 * gets them all. The role table is mocked here, so these pin the gating, not
 * the table's contents.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router-dom'

import {
  cleanup,
  renderWithProviders,
  screen,
} from '../../../shared/test-utils/render'
import { useAuthStore, type AuthUser } from '../../../app/stores/auth-store'
import type { NodeSummaryDomainEntry as NodeSummary } from '../../../entities/node/model/node-summary.types'
import type { Role } from '../../../shared/lib/roles'
import { useSiteMapStore } from '../api/site-map.store'

vi.mock('../../../shared/api/generated/route-roles.gen', () => ({
  ROUTE_ROLES: {
    'POST /api/v1/overlays': 'operator',
    'PATCH /api/v1/overlays': 'operator',
    'DELETE /api/v1/overlays': 'operator',
    'PUT /api/v1/nodes/{node_id}/properties': 'operator',
    'PUT /api/v1/gateway/location': 'owner',
  },
}))

vi.mock('../../../entities/settings/api/settings.queries', () => ({
  useGatewaySettings: () => ({ data: { siteName: 'Test site' } }),
}))

const { MapControls } = await import('./site-map-viewer-site-map-controls')
const { OverlayPanelContent } =
  await import('./site-map-viewer-site-map-overlay-panel')
const { DevicePanelContent } =
  await import('./site-map-viewer-site-map-device-panel')
const { GatewayPanelContent } =
  await import('./site-map-viewer-site-map-gateway-panel')

function signInAs(role: Role): void {
  useAuthStore.setState({
    user: { username: 'u', isAdmin: role === 'owner', role } as AuthUser,
    isAuthenticated: true,
  })
}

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
  lat: 40.1,
  lng: -40.02,
} as unknown as NodeSummary

beforeEach(() => {
  useSiteMapStore.getState().reset()
})

afterEach(() => {
  cleanup()
  useAuthStore.getState().clearUser()
})

describe('MapControls overlay tool', () => {
  async function openLayers(): Promise<void> {
    await userEvent.click(screen.getByRole('button', { name: 'Map layers' }))
    await screen.findByRole('dialog', { name: 'Map layers' })
  }

  it('is not offered to a viewer', async () => {
    signInAs('viewer')
    renderWithProviders(<MapControls />)
    await openLayers()
    expect(
      screen.queryByRole('button', { name: 'Overlay image' })
    ).not.toBeInTheDocument()
  })

  it('is offered to an operator', async () => {
    signInAs('operator')
    renderWithProviders(<MapControls />)
    await openLayers()
    expect(screen.getByRole('button', { name: 'Overlay image' })).toBeEnabled()
  })
})

describe('OverlayPanelContent', () => {
  beforeEach(() => {
    useSiteMapStore.getState().setOverlay(
      'blob:overlay',
      [
        [40.0, -40.1],
        [40.2, -39.9],
      ],
      50,
      'ov-1'
    )
  })

  it('disables positioning and deleting for a viewer', () => {
    signInAs('viewer')
    renderWithProviders(<OverlayPanelContent onClose={vi.fn()} />)
    expect(
      screen.getByRole('button', { name: 'Position Overlay' })
    ).toBeDisabled()
    expect(
      screen.getByRole('button', { name: 'Delete Overlay' })
    ).toBeDisabled()
  })

  it('enables them for an operator', () => {
    signInAs('operator')
    renderWithProviders(<OverlayPanelContent onClose={vi.fn()} />)
    expect(
      screen.getByRole('button', { name: 'Position Overlay' })
    ).toBeEnabled()
    expect(screen.getByRole('button', { name: 'Delete Overlay' })).toBeEnabled()
  })
})

describe('DevicePanelContent position controls', () => {
  const renderPanel = () =>
    renderWithProviders(
      <MemoryRouter>
        <DevicePanelContent node={node} />
      </MemoryRouter>
    )

  it('are disabled with the reason for a viewer', () => {
    signInAs('viewer')
    renderPanel()
    expect(screen.getByRole('button', { name: 'Edit Position' })).toBeDisabled()
    expect(
      screen.getByRole('button', { name: 'Place at My Location' })
    ).toBeDisabled()
    expect(
      screen.getAllByText(/needs the operator role/i).length
    ).toBeGreaterThan(0)
  })

  it('are enabled for an operator', () => {
    signInAs('operator')
    renderPanel()
    expect(screen.getByRole('button', { name: 'Edit Position' })).toBeEnabled()
    expect(screen.queryByText(/needs the operator role/i)).toBeNull()
  })
})

describe('GatewayPanelContent Edit Position', () => {
  beforeEach(() => {
    useSiteMapStore.getState().setGateway({ lat: 40.1, lng: -40.02 })
  })

  it('is disabled with the reason for an operator', () => {
    signInAs('operator')
    renderWithProviders(<GatewayPanelContent />)
    expect(screen.getByRole('button', { name: 'Edit Position' })).toBeDisabled()
    expect(screen.getByText(/needs the owner role/i)).toBeInTheDocument()
  })

  it('is enabled for an owner', () => {
    signInAs('owner')
    renderWithProviders(<GatewayPanelContent />)
    expect(screen.getByRole('button', { name: 'Edit Position' })).toBeEnabled()
  })
})
