// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * The alarm detail's Acknowledge button is offered only to a role the gateway
 * lets acknowledge (operator and up); a viewer sees the alarm without it.
 */
import { afterEach, describe, expect, it, vi } from 'vitest'
import {
  cleanup,
  renderWithProviders,
  screen,
} from '@iot/web-platform/shared/test-utils'
import type { AlarmDetail as Alarm } from '../../../shared/api/generated/types.gen'
import { Timestamp } from '../../../shared/lib/timestamp'
import { useAuthStore } from '../../../app/stores/auth-store'
import type { Role } from '../../../shared/lib/roles'
import { AcknowledgeSlot } from './alarm-table-alarms-table'

vi.mock('../../../shared/api/generated/route-roles.gen', () => ({
  ROUTE_ROLES: { 'POST /api/v1/alarms/{alarm_id}/acknowledge': 'operator' },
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

/** Returned to normal and not yet acknowledged: the button would be live. */
const ALARM = {
  id: 'alarm-1',
  nodeId: 'wp-1',
  nodeName: 'Node 1',
  type: 'high_temperature',
  message: 'Temperature exceeded threshold',
  timestamp: new Timestamp('2024-01-15T10:00:00Z'),
  acknowledged: false,
  active: false,
} as unknown as Alarm

describe('AcknowledgeSlot role gating', () => {
  it('offers no Acknowledge button to a viewer', () => {
    signInAs('viewer')
    renderWithProviders(<AcknowledgeSlot alarm={ALARM} />)
    expect(
      screen.queryByRole('button', { name: /acknowledge/i })
    ).not.toBeInTheDocument()
  })

  it('offers the Acknowledge button to an operator', () => {
    signInAs('operator')
    renderWithProviders(<AcknowledgeSlot alarm={ALARM} />)
    expect(screen.getByRole('button', { name: /acknowledge/i })).toBeEnabled()
  })
})
