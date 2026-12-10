// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import { afterEach, describe, expect, it } from 'vitest'

import type { PersonAgentKey } from '../api/generated/types.gen'
import { cleanup, renderWithProviders, screen } from '../test-utils/render'
import { KEY_WARNING_DAYS, KeyStatus, keyStatus, lastUsedLabel } from './key-status'

afterEach(() => cleanup())

const NOW = Date.parse('2026-11-20T12:00:00Z')
const DAY = 24 * 60 * 60 * 1000

function key(over: Partial<PersonAgentKey> = {}): PersonAgentKey {
  return {
    state: 'active',
    cap: 'operator',
    actingRole: 'operator',
    createdAt: new Date(NOW - 10 * DAY).toISOString(),
    expiresAt: new Date(NOW + 80 * DAY).toISOString(),
    lastUsed: new Date(NOW - DAY).toISOString(),
    ...over,
  } as PersonAgentKey
}

describe('keyStatus', () => {
  it('words each state as the Users page shows it', () => {
    expect(keyStatus({ agentKey: key(), personRole: 'owner' }, NOW)).toEqual({ label: 'Active · acts as Operator', tone: 'default' })
    expect(keyStatus({ agentKey: key({ cap: 'viewer', actingRole: 'viewer' }), personRole: 'viewer' }, NOW)).toEqual({ label: 'Active', tone: 'default' })
    expect(keyStatus({ agentKey: null, personRole: 'operator' }, NOW)).toEqual({ label: 'No key', tone: 'default' })
    expect(keyStatus({ agentKey: null, invited: true, personRole: 'viewer' }, NOW)).toEqual({ label: 'Invited · code not used', tone: 'default' })
    expect(keyStatus({ agentKey: key({ state: 'unused' }), personRole: 'viewer' }, NOW)).toEqual({ label: 'Stopped · unused 90 days', tone: 'dimmed' })
    expect(keyStatus({ agentKey: key({ state: 'expired' }), personRole: 'viewer' }, NOW)).toEqual({ label: 'Stopped · expired', tone: 'dimmed' })
  })

  it('turns to the warning colour from 14 days before expiry, and not a day sooner', () => {
    const at = (ms: number) => keyStatus({ agentKey: key({ expiresAt: new Date(NOW + ms).toISOString() }), personRole: 'operator' }, NOW)
    expect(at(KEY_WARNING_DAYS * DAY + 60 * 60 * 1000)).toEqual({ label: 'Expires in 14 days', tone: 'warning' })
    expect(at((KEY_WARNING_DAYS + 1) * DAY + 1000).tone).toBe('default')
    expect(at(DAY + 1000)).toEqual({ label: 'Expires in 1 day', tone: 'warning' })
    expect(at(60 * 1000)).toEqual({ label: 'Expires today', tone: 'warning' })
  })

  it('trusts the server on state: an active key past its time is still worded by its days, never as active', () => {
    expect(keyStatus({ agentKey: key({ expiresAt: new Date(NOW - 1000).toISOString() }), personRole: 'operator' }, NOW).tone).toBe('warning')
  })
})

describe('KeyStatus', () => {
  it('draws the warning and dimmed tones with the theme colours', () => {
    renderWithProviders(
      <>
        <KeyStatus agentKey={key({ expiresAt: new Date(NOW + 3 * DAY + 1000).toISOString() })} personRole="operator" now={NOW} />
        <KeyStatus agentKey={key({ state: 'unused' })} personRole="viewer" now={NOW} />
      </>,
    )
    expect(screen.getByText('Expires in 3 days')).toHaveStyle({ color: 'var(--mantine-color-yellow-text)' })
    expect(screen.getByText('Stopped · unused 90 days')).toHaveStyle({ color: 'var(--mantine-color-dimmed)' })
  })
})

describe('the Last used column', () => {
  const now = Date.parse('2026-11-20T15:37:00Z')
  const at = (ms: number) => new Date(now - ms).toISOString()
  const H = 3600_000
  const D = 24 * H

  it.each([
    [null, '—'],
    ['not a time', '—'],
    [at(0), 'Today'],
    [at(37 * 60_000), 'Today'],
    [at(H), '1 hour ago'],
    [at(2 * H + 37 * 60_000), '2 hours ago'],
    [at(D + 37 * 60_000), 'Yesterday'],
    [at(5 * D), '5 days ago'],
    [at(45 * D), '1 month ago'],
    [at(120 * D), '4 months ago'],
    [at(400 * D), 'Over a year ago'],
    [at(800 * D), '2 years ago'],
  ])('%s reads %s', (iso, want) => {
    expect(lastUsedLabel(iso, now)).toBe(want)
  })

  it('reads a time a little in the future (clock skew) as Today', () => {
    expect(lastUsedLabel(new Date(now + 5 * 60_000).toISOString(), now)).toBe('Today')
  })
})
