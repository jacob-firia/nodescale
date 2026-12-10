// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * AttributionLine — the shared "who · when" attribution line.
 *
 * One attribution idiom for every surface that says who set a value and when
 * (overview cards, a pack's source pages). Phrasing branches on `verb`:
 *   - verb="Last changed" → "Last changed {RelativeTime} by {actor}"
 *     (the original AuditFooter wording, byte-for-byte unchanged).
 *   - verb="Set by"       → "Set by {actor} · {RelativeTime}"
 *     (actor-first, middot separator).
 *
 * Returns null when `actor` and `at` are both null, so a first-boot card
 * renders without an orphan footer. A null `actor` (with a non-null `at`)
 * falls back to "system". No leading icon, no actor emphasis — the footer
 * stays in the ISA-101 grayscale baseline (prominence is for the card around it).
 */

import { Divider, Text } from '@mantine/core'

import type { Timestamp } from '../../../shared/lib/timestamp'
import { RelativeTime } from '../../../shared/ui/relative-time'

export interface AttributionLineProps {
  readonly verb: 'Last changed' | 'Set by'
  readonly actor: string | null
  readonly at: Timestamp | null
  readonly withDivider?: boolean
}

export function AttributionLine({
  verb,
  actor,
  at,
  withDivider = false,
}: AttributionLineProps): React.ReactElement | null {
  if (actor === null && at === null) return null

  const who = actor ?? 'system'
  return (
    <>
      {withDivider ? <Divider /> : null}
      <Text size="xs" c="dimmed" fs="italic">
        {verb === 'Last changed' ? (
          <>
            {'Last changed '}
            {at !== null ? <RelativeTime ts={at} /> : null}
            {` by ${who}`}
          </>
        ) : (
          <>
            {`Set by ${who}`}
            {at !== null ? (
              <>
                {' · '}
                <RelativeTime ts={at} />
              </>
            ) : null}
          </>
        )}
      </Text>
    </>
  )
}
