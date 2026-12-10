// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * The rules of a person's own agent key as the My Agent Key card presents
 * them. The gateway is the authority on each: it refuses a cap above the
 * person's role or above operator, and it decides whether a key is active,
 * expired or stopped for disuse. The card states them first, so a person is
 * never offered a choice the gateway would refuse.
 */

import type { MyAgentKey, Role } from '../../../shared/api/generated/types.gen'
import { getCurrentTimezone } from '../../../shared/lib/timestamp'
import { keyStatus } from '../../../shared/ui/key-status'

/** What a key may let Claude do: never more than operator. */
export type AgentKeyCap = MyAgentKey['cap']

export interface CapChoice {
  readonly value: AgentKeyCap
  readonly label: string
  readonly description: string
  /** True when the person's role is below this cap, so the gateway would refuse it. */
  readonly disabled: boolean
}

const CAPS: readonly Omit<CapChoice, 'disabled'>[] = [
  {
    value: 'viewer',
    label: 'Look only (Viewer)',
    description: 'Claude can read this gateway as you.',
  },
  {
    value: 'operator',
    label: 'Look and make changes (Operator)',
    description:
      'Claude can change settings and run commands as you. Choose this only if you need it.',
  },
]

/** The cap a new key starts at: the least it can do. */
export const DEFAULT_CAP: AgentKeyCap = 'viewer'

/** The caps offered to a person, each disabled when it is above their role. */
export function capChoices(role: Role | null): readonly CapChoice[] {
  return CAPS.map(c => ({
    ...c,
    disabled: c.value === 'operator' && role === 'viewer',
  }))
}

/** The dimmed line under the choices: why the choices stop where they do. */
export function capNote(role: Role | null): string | null {
  if (role === 'owner') return 'Agent keys stop at Operator, even for owners.'
  if (role === 'viewer') return 'Your role is Viewer, so your key can only look.'
  return null
}

/** A key that works: the card shows its facts rather than the form. */
export function isLiveKey(key: MyAgentKey | null | undefined): key is MyAgentKey {
  return key?.state === 'active'
}

/**
 * The card's opening sentence when the person has no working key. A key the
 * gateway stopped is said so, so the person knows why their line stopped
 * working; making a new one replaces it.
 */
export function noKeySentence(key: MyAgentKey | null | undefined): string {
  if (key?.state === 'unused') {
    return 'Your agent key stopped after 90 days unused. Make a new one; it works for a year.'
  }
  if (key?.state === 'expired') {
    return 'Your agent key expired. Make a new one; it works for a year.'
  }
  return 'You have no agent key yet. It works for a year, and stops after 90 days unused.'
}

/** A key's date as the card shows it, "19 Nov 2026", in the site's time zone. */
export function keyDate(iso: string | null | undefined): string {
  if (!iso) return '—'
  const at = Date.parse(iso)
  if (!Number.isFinite(at)) return '—'
  return new Intl.DateTimeFormat('en-GB', {
    timeZone: getCurrentTimezone(),
    day: 'numeric',
    month: 'short',
    year: 'numeric',
  }).format(at)
}

/**
 * The Expires row's reminder: from KEY_WARNING_DAYS before a working key
 * expires, how many days are left ("Expires in 9 days", "Expires today"), in
 * place of the date; null before then. The Users page counts the days with the
 * same rule.
 */
export function expiryReminder(key: MyAgentKey, now: number = Date.now()): string | null {
  const status = keyStatus({ agentKey: key }, now)
  return status.tone === 'warning' ? status.label : null
}

/** The role a key acts at now, as a person reads it. */
export const ACTING_ROLE_LABEL: Readonly<Record<MyAgentKey['actingRole'], string>> = {
  viewer: 'Viewer',
  operator: 'Operator',
}
