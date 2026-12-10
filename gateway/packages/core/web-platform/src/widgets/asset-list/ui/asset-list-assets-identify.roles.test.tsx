// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * Identify is a write the gateway refuses a viewer, so the site list offers it
 * only to operator and up: the mobile card drops the control and the table
 * drops its ID column (the control is all that column holds).
 */
import { afterEach, describe, expect, it, vi } from 'vitest'
import { MemoryRouter } from 'react-router-dom'
import {
  cleanup,
  renderWithProviders,
  screen,
} from '@iot/web-platform/shared/test-utils'
import type { NodeSummary } from '@iot/web-platform/shared/api'
import { useAuthStore } from '../../../app/stores/auth-store'
import type { Role } from '../../../shared/lib/roles'
import { DeviceCard } from './asset-list-assets-device-card'
import { makeDeviceColumns } from './asset-list-assets-data-grid'

vi.mock('../../../shared/api/generated/route-roles.gen', () => ({
  ROUTE_ROLES: { 'POST /api/v1/nodes/{node_id}/identify': 'operator' },
}))

afterEach(() => {
  cleanup()
  useAuthStore.setState({ user: null, isAuthenticated: false })
})

function signInAs(role: Role) {
  useAuthStore.setState({
    user: { username: 'u', displayName: 'U', isAdmin: false, role } as never,
    isAuthenticated: true,
  })
}

const DEVICE = {
  id: 'wp-1',
  name: 'R1-3',
  online: true,
  nodeStatus: 'online',
  activeAlarmCount: 0,
  hasUnacknowledged: false,
  doId: false,
} as NodeSummary

function renderCard() {
  return renderWithProviders(
    <MemoryRouter>
      <DeviceCard device={DEVICE} />
    </MemoryRouter>
  )
}

describe('DeviceCard Identify role gating', () => {
  it('offers no Identify control to a viewer', () => {
    signInAs('viewer')
    renderCard()
    expect(
      screen.queryByRole('button', { name: /identify/i })
    ).not.toBeInTheDocument()
  })

  it('offers the Identify control to an operator', () => {
    signInAs('operator')
    renderCard()
    expect(
      screen.getByRole('button', { name: /identify/i })
    ).toBeInTheDocument()
  })
})

describe('makeDeviceColumns identify column', () => {
  it('keeps the ID column by default', () => {
    const ids = makeDeviceColumns(new Map()).map(col => col.id)
    expect(ids).toContain('identify')
  })

  it('drops the ID column when the role may not identify', () => {
    const ids = makeDeviceColumns(new Map(), false).map(col => col.id)
    expect(ids).not.toContain('identify')
    expect(ids).toContain('name')
  })
})
