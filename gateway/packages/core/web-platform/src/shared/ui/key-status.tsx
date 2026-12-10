// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import type { CSSProperties, ReactElement } from 'react'
import { Text } from '@mantine/core'

import type { PersonAgentKey } from '../api/generated/types.gen'

/** From this many days before its expiry, an active key is shown in the warning colour. */
export const KEY_WARNING_DAYS = 14

const HOUR_MS = 60 * 60 * 1000
const DAY_MS = 24 * HOUR_MS

export type KeyStatusTone = 'default' | 'warning' | 'dimmed'

export interface KeyStatusFacts {
  /** The person's agent key as the users API serves it, or null when they have none. */
  readonly agentKey: PersonAgentKey | null
  /** True while the person has an invitation code they have not used (no password yet). */
  readonly invited?: boolean
  /** The person's role now; a key acting below it says so. */
  readonly personRole?: 'viewer' | 'operator' | 'owner'
}

export interface KeyStatusView {
  readonly label: string
  readonly tone: KeyStatusTone
}

const ROLE_WORD = { viewer: 'Viewer', operator: 'Operator', owner: 'Owner' } as const

/**
 * What the Agent key column says about one person, and in which colour. The server decides
 * whether a key is active, expired or stopped for disuse; this only words it. An active key
 * within KEY_WARNING_DAYS of its expiry counts the whole days left.
 */
export function keyStatus({ agentKey, invited = false, personRole }: KeyStatusFacts, now: number = Date.now()): KeyStatusView {
  if (!agentKey) return invited ? { label: 'Invited · code not used', tone: 'default' } : { label: 'No key', tone: 'default' }
  if (agentKey.state === 'unused') return { label: 'Stopped · unused 90 days', tone: 'dimmed' }
  if (agentKey.state === 'expired') return { label: 'Stopped · expired', tone: 'dimmed' }
  const expires = agentKey.expiresAt ? Date.parse(agentKey.expiresAt) : Number.NaN
  if (Number.isFinite(expires)) {
    const days = Math.floor((expires - now) / DAY_MS)
    if (days < KEY_WARNING_DAYS + 1) {
      const label = days < 1 ? 'Expires today' : days === 1 ? 'Expires in 1 day' : `Expires in ${days} days`
      return { label, tone: 'warning' }
    }
  }
  const actsBelow = personRole !== undefined && personRole !== agentKey.actingRole
  return { label: actsBelow ? `Active · acts as ${ROLE_WORD[agentKey.actingRole]}` : 'Active', tone: 'default' }
}

/**
 * When a key was last used, in words. The gateway keeps a key's last use to the hour, so
 * anything inside the current hour reads "Today", not a count of minutes.
 */
export function lastUsedLabel(
  iso: string | null | undefined,
  now: number = Date.now()
): string {
  if (!iso) return '—'
  const at = Date.parse(iso)
  if (!Number.isFinite(at)) return '—'
  const elapsed = Math.max(0, now - at)
  const hours = Math.floor(elapsed / HOUR_MS)
  if (hours < 1) return 'Today'
  if (hours < 24) return hours === 1 ? '1 hour ago' : `${hours} hours ago`
  const days = Math.floor(elapsed / DAY_MS)
  if (days === 1) return 'Yesterday'
  if (days < 30) return `${days} days ago`
  const months = Math.floor(days / 30)
  if (months < 12) return months === 1 ? '1 month ago' : `${months} months ago`
  const years = Math.floor(days / 365)
  return years <= 1 ? 'Over a year ago' : `${years} years ago`
}

const TONE_STYLE: Record<KeyStatusTone, CSSProperties> = {
  default: {},
  warning: { color: 'var(--mantine-color-yellow-text)', fontWeight: 500 },
  dimmed: { color: 'var(--mantine-color-dimmed)' },
}

/** The key's state in words, coloured as the Users page shows it. */
export function KeyStatus({ now, ...facts }: KeyStatusFacts & { readonly now?: number }): ReactElement {
  const { label, tone } = keyStatus(facts, now)
  return (
    <Text component="span" inherit style={{ whiteSpace: 'nowrap', ...TONE_STYLE[tone] }} data-key-status={tone}>
      {label}
    </Text>
  )
}
