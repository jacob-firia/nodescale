// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import { afterEach, describe, expect, it } from 'vitest'

import type { MyAgentKey } from '../../../shared/api/generated/types.gen'
import { getCurrentTimezone, setCurrentTimezone } from '../../../shared/lib/timestamp'
import { KEY_WARNING_DAYS } from '../../../shared/ui/key-status'
import {
  capChoices,
  capNote,
  DEFAULT_CAP,
  isLiveKey,
  expiryReminder,
  keyDate,
  noKeySentence,
} from './agent-key.rules'

const NOW = Date.parse('2026-11-20T12:00:00Z')
const DAY = 24 * 60 * 60 * 1000

function key(over: Partial<MyAgentKey> = {}): MyAgentKey {
  return {
    actingRole: 'viewer',
    cap: 'viewer',
    createdAt: '2026-11-19T10:00:00Z',
    expiresAt: '2027-11-19T10:00:00Z',
    jti: 'k1',
    lastUsed: null,
    state: 'active',
    ...over,
  }
}

describe('the cap choices', () => {
  it('start at Look only', () => {
    expect(DEFAULT_CAP).toBe('viewer')
    expect(capChoices('owner')[0]?.value).toBe('viewer')
  })

  it.each(['owner', 'operator'] as const)('offer a %s both caps', role => {
    expect(capChoices(role).map(c => [c.value, c.disabled])).toEqual([
      ['viewer', false],
      ['operator', false],
    ])
  })

  it('never offer a viewer the Operator cap', () => {
    expect(capChoices('viewer').map(c => [c.value, c.disabled])).toEqual([
      ['viewer', false],
      ['operator', true],
    ])
  })

  it('never offer an Owner cap, to anyone', () => {
    for (const role of ['viewer', 'operator', 'owner'] as const) {
      expect(capChoices(role).map(c => c.value)).not.toContain('owner')
    }
  })

  it.each([
    ['owner', 'Agent keys stop at Operator, even for owners.'],
    ['viewer', 'Your role is Viewer, so your key can only look.'],
    ['operator', null],
  ] as const)('explain the limit to a %s', (role, note) => {
    expect(capNote(role)).toBe(note)
  })
})

describe('a key that is not working', () => {
  it.each([
    [null, 'You have no agent key yet. It works for a year, and stops after 90 days unused.'],
    [key({ state: 'unused' }), 'Your agent key stopped after 90 days unused. Make a new one; it works for a year.'],
    [key({ state: 'expired' }), 'Your agent key expired. Make a new one; it works for a year.'],
  ])('opens the card with why (%#)', (k, sentence) => {
    expect(isLiveKey(k)).toBe(false)
    expect(noKeySentence(k)).toBe(sentence)
  })

  it('only an active key shows its facts', () => {
    expect(isLiveKey(key())).toBe(true)
  })
})

describe('the expiry reminder', () => {
  const expiringIn = (days: number) =>
    key({ expiresAt: new Date(NOW + days * DAY + 60_000).toISOString() })

  it('is not shown well before expiry', () => {
    expect(expiryReminder(expiringIn(KEY_WARNING_DAYS + 1), NOW)).toBeNull()
  })

  it(`counts the days left from ${KEY_WARNING_DAYS} days before`, () => {
    expect(expiryReminder(expiringIn(KEY_WARNING_DAYS), NOW)).toBe(`Expires in ${KEY_WARNING_DAYS} days`)
    expect(expiryReminder(expiringIn(1), NOW)).toBe('Expires in 1 day')
    expect(expiryReminder(expiringIn(0), NOW)).toBe('Expires today')
  })

  it('is not shown for a key below the role it was made at (the facts say so)', () => {
    expect(expiryReminder(key({ cap: 'operator', actingRole: 'viewer' }), NOW)).toBeNull()
  })
})

describe('a key date', () => {
  const tz = getCurrentTimezone()
  afterEach(() => setCurrentTimezone(tz))

  it('reads day, short month and year in the site time zone', () => {
    setCurrentTimezone('UTC')
    expect(keyDate('2026-11-19T10:00:00Z')).toBe('19 Nov 2026')
    setCurrentTimezone('Pacific/Auckland')
    expect(keyDate('2026-11-19T23:30:00Z')).toBe('20 Nov 2026')
  })

  it.each([null, undefined, 'not a date'])('reads %s as a dash', iso => {
    expect(keyDate(iso)).toBe('—')
  })
})
