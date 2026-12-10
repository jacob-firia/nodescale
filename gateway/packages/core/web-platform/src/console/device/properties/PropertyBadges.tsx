// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import type { ReactElement } from 'react'
import { Badge } from '@mantine/core'

import type {
  PropAccessEnum,
  PropTypeEnum,
} from '../../../shared/api/generated/types.gen'

/*
  Keyed on the generated enums so each map is total: a new access mode or type
  in the backend stops this compiling until it has a label, instead of a raw
  enum key reaching the Access column.

  Access labels: the access bits, then the storage qualifier. NV is
  non-volatile (a write can queue while the node is offline); VOL is volatile
  (read on demand only, which is why those rows carry a refresh control).
*/
const ACCESS_CONFIG: Record<PropAccessEnum, { label: string; color: string }> =
  {
    read: { label: 'R', color: 'gray' },
    read_write: { label: 'RW', color: 'blue' },
    write: { label: 'W', color: 'green' },
    read_write_nv: { label: 'RW-NV', color: 'cyan' },
    read_nv: { label: 'R-NV', color: 'gray' },
    write_nv: { label: 'W-NV', color: 'teal' },
    read_vol: { label: 'R-VOL', color: 'gray' },
    unknown: { label: '?', color: 'gray' },
  }

const TYPE_COLOR: Record<PropTypeEnum, string> = {
  bool: 'violet',
  uint8: 'teal',
  uint16: 'teal',
  uint32: 'teal',
  uint64: 'teal',
  uint8_array: 'teal',
  uint64_array: 'teal',
  int32: 'cyan',
  int64: 'cyan',
  float: 'orange',
  float_array: 'orange',
  byte_string: 'grape',
  text: 'grape',
  unknown: 'gray',
}

// One width per column (the widest label's, rounded up) so the pills read as
// one block rather than a ragged edge. A floor, not a fixed width: a longer
// label widens its own pill instead of clipping. Only a table column lines
// pills up; beside a key (the tablet's cell, a phone's card) a pill is `fit`
// to its label, since a floor there only pushes it past the edge.
const ACCESS_PILL_MIN_WIDTH = 48
const TYPE_PILL_MIN_WIDTH = 86

export function AccessBadge({
  access,
  fit = false,
}: {
  readonly access: PropAccessEnum
  readonly fit?: boolean
}): ReactElement {
  const config = ACCESS_CONFIG[access]
  return (
    <Badge
      size="xs"
      color={config.color}
      miw={fit ? undefined : ACCESS_PILL_MIN_WIDTH}
    >
      {config.label}
    </Badge>
  )
}

export function TypeBadge({
  type,
  fit = false,
}: {
  readonly type: PropTypeEnum
  readonly fit?: boolean
}): ReactElement {
  return (
    <Badge
      size="xs"
      color={TYPE_COLOR[type]}
      variant="outline"
      miw={fit ? undefined : TYPE_PILL_MIN_WIDTH}
    >
      {type}
    </Badge>
  )
}
