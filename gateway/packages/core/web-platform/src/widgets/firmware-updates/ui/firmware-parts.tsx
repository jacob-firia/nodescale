// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * Small pieces every firmware screen uses: where each screen lives, a status
 * badge, a progress bar, a screen's heading with its way back (drawn in the
 * app shell's header band when it has one).
 */

import type { ReactElement, ReactNode } from 'react'
import { Alert, Badge, Progress } from '@mantine/core'
import { IconAlertCircle } from '@tabler/icons-react'

import { PageHeading } from '../../../shared/ui/page-heading'

import type { StatusView } from '../model/rollout-view'

/**
 * Where each firmware screen lives. Every app mounts them under `/firmware`:
 * the page's four tabs (Status, Library, Update, Config), then the screens an
 * update opens.
 */
export const firmwarePaths = {
  overview: '/firmware',
  library: '/firmware/library',
  newUpdate: '/firmware/update',
  config: '/firmware/config',
  broadcast: '/firmware/broadcast',
  rollout: (rolloutId: string): string =>
    `/firmware/rollouts/${encodeURIComponent(rolloutId)}`,
} as const

export function StatusBadge({
  status,
}: {
  readonly status: StatusView
}): ReactElement {
  return (
    <Badge color={status.color} variant="light" style={{ flexShrink: 0 }}>
      {status.label}
    </Badge>
  )
}

export function ProgressLine({
  value,
  color,
  label,
}: {
  readonly value: number
  readonly color: string
  readonly label: string
}): ReactElement {
  return (
    <Progress
      value={value}
      color={color}
      size="sm"
      radius="sm"
      aria-label={label}
    />
  )
}

/** A screen's title, with its way back to the overview. */
export function ScreenHeading({
  title,
  back = true,
  actions,
}: {
  readonly title: string
  readonly back?: boolean
  readonly actions?: ReactNode
}): ReactElement {
  return (
    <PageHeading
      title={title}
      {...(back ? { back: { label: 'Firmware', to: firmwarePaths.overview } } : {})}
      actions={actions}
    />
  )
}

export function ErrorNote({
  title,
  children,
}: {
  readonly title: string
  readonly children: ReactNode
}): ReactElement {
  return (
    <Alert
      color="red"
      title={title}
      icon={<IconAlertCircle size={16} aria-hidden="true" />}
    >
      {children}
    </Alert>
  )
}
