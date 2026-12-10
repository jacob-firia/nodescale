// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * "Read" polls the node through a POST the gateway refuses a viewer, so
 * the card offers it only to operator and up. The log itself needs the role
 * the gateway gives its GET: below it, the card fetches nothing and says so.
 */
import { afterEach, describe, expect, it, vi } from 'vitest'
import {
  cleanup,
  renderWithProviders,
  screen,
} from '@iot/web-platform/shared/test-utils'

import { useAuthStore } from '../../../app/stores/auth-store'
import type { Role } from '../../../shared/lib/roles'
import { DeviceLogApiProvider, type DeviceLogApi } from '../api/device-log-api'
import { wireResponse } from '../test/fixtures'
import {
  DEVICE_LOG_EMPTY,
  DeviceLogCard,
  deviceLogNeedsRole,
} from './device-log-card'

const routeRoles = vi.hoisted(() => ({
  'GET /api/v1/nodes/{node_id}/log': 'viewer',
  'POST /api/v1/nodes/{node_id}/log/read': 'operator',
}))

vi.mock('../../../shared/api/generated/route-roles.gen', () => ({
  ROUTE_ROLES: routeRoles,
}))

afterEach(() => {
  cleanup()
  routeRoles['GET /api/v1/nodes/{node_id}/log'] = 'viewer'
  useAuthStore.setState({ user: null, isAuthenticated: false })
})

function signInAs(role: Role) {
  useAuthStore.setState({
    user: { username: 'u', displayName: 'U', isAdmin: false, role } as never,
    isAuthenticated: true,
  })
}

function renderCard() {
  const api: DeviceLogApi = {
    get: vi.fn(() => Promise.resolve(wireResponse([]))),
    post: vi.fn(() => Promise.resolve(wireResponse([]))),
  }
  renderWithProviders(
    <DeviceLogApiProvider api={api}>
      <DeviceLogCard nodeId="WP 1" />
    </DeviceLogApiProvider>
  )
  return api
}

describe('DeviceLogCard role gating', () => {
  it('shows a viewer the log but no "Read"', async () => {
    signInAs('viewer')
    renderCard()
    expect(await screen.findByText(DEVICE_LOG_EMPTY)).toBeInTheDocument()
    expect(
      screen.queryByRole('button', { name: /read the device log/i })
    ).not.toBeInTheDocument()
  })

  it('offers an operator "Read"', async () => {
    signInAs('operator')
    renderCard()
    expect(await screen.findByText(DEVICE_LOG_EMPTY)).toBeInTheDocument()
    expect(
      screen.getByRole('button', { name: /read the device log/i })
    ).toBeEnabled()
  })

  it("tells a role below the log's own role who may read it, and fetches nothing", async () => {
    routeRoles['GET /api/v1/nodes/{node_id}/log'] = 'operator'
    signInAs('viewer')
    const api = renderCard()
    expect(
      await screen.findByText(
        "Reading this node's log needs the operator role."
      )
    ).toBeInTheDocument()
    expect(deviceLogNeedsRole()).toBe(
      "Reading this node's log needs the operator role."
    )
    expect(screen.queryByText('Loading…')).not.toBeInTheDocument()
    expect(
      screen.queryByRole('button', { name: /read the device log/i })
    ).not.toBeInTheDocument()
    expect(api.get).not.toHaveBeenCalled()
  })
})
