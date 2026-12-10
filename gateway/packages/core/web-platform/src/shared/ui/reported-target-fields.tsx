// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * ReportedTargetFields — the two rows a persistent (RW_NV) device value gets.
 *
 * A value stored in device NVRAM has two halves that can disagree: what the
 * device last told us (reported) and what the gateway is trying to make it
 * (target). Those two halves, plus the page's device-freshness
 * indicator, are the *whole* presentation. A write that has not landed shows
 * as two rows that differ; a write that landed shows as two rows that agree.
 * No chip, no spinner, no age counter, no undo — an operator who can read
 * both numbers does not need a label telling them the numbers differ.
 *
 * Both rows always render, including when they agree. A target row that only
 * appears while a write is riding is worse than no target row: its absence is
 * ambiguous between "the write landed" and "nobody ever asked".
 *
 * Neither row changes when the device stops answering. Dimming the reported
 * half for silence would spend the same visual change the diverged pair
 * already spends, so an old echo and a riding write would read the same. The
 * page-header freshness dot carries silence, in words, and says how long.
 */

import { DataField } from '@iot/ui/atoms'

export interface ReportedTargetFieldsProps {
  /**
   * The value's name, with no suffix — " reported" and " target" are appended
   * here so the pair cannot drift apart across surfaces.
   */
  readonly label: string
  readonly reported: React.ReactNode
  readonly target: React.ReactNode
  /** Render values in the monospace face, for numbers and angles. */
  readonly mono?: boolean
}

export function ReportedTargetFields({
  label,
  reported,
  target,
  mono = false,
}: ReportedTargetFieldsProps): React.ReactElement {
  return (
    <>
      <DataField label={`${label} reported`} value={reported} mono={mono} />
      <DataField label={`${label} target`} value={target} mono={mono} />
    </>
  )
}
