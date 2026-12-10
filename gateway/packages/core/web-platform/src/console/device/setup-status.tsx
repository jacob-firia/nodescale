// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * How the console shows a node that is not in service yet: the Setup chip,
 * the strip at the top of its Overview, and the to-do mark on a settings row.
 *
 * Each reads the gateway's commissioning checklist and nothing else, so the
 * Site List, the Overview and the Settings tab always agree on what is left.
 * The chip takes the pending status's colour and icon from the shared status
 * config, so it looks the same wherever a status pill draws a node in setup.
 */
import type { ReactElement, ReactNode } from 'react'
import { Badge, Button, Group, Text, Title } from '@mantine/core'
import { IconArrowRight } from '@tabler/icons-react'
import { Link } from 'react-router-dom'
import { NODE_STATUS_CONFIG } from '../../entities/node'
import type { ChecklistItem } from '../../shared/api/generated/types.gen'
import classes from './setup-status.module.css'

const PENDING = NODE_STATUS_CONFIG.pending

/** The word every surface uses for a node not yet in service. */
export const SETUP_LABEL = 'Setup'

/** The filled Setup chip: the pending status's grey, its clock, and the word Setup. */
export function SetupChip(): ReactElement {
  const Icon = PENDING.icon
  return (
    <Badge
      size="sm"
      variant="filled"
      color={PENDING.color}
      leftSection={<Icon size={10} aria-hidden />}
      className={classes.chip}
    >
      {SETUP_LABEL}
    </Badge>
  )
}

export interface SetupSummary {
  /** The items not done yet, in the checklist's order. */
  readonly left: readonly ChecklistItem[]
  readonly total: number
  /** "2 of 3 left: Sample interval · In service"; empty when nothing is left. */
  readonly text: string
}

/** What is left on a checklist, in the words the strip shows. */
export function setupSummary(items: readonly ChecklistItem[]): SetupSummary {
  const left = items.filter(item => item.state !== 'done')
  const text =
    left.length === 0
      ? ''
      : `${left.length} of ${items.length} left: ${left.map(item => item.label).join(' · ')}`
  return { left, total: items.length, text }
}

/**
 * The strip at the top of an unfinished node's Overview: what is left, and a
 * link to the tab where it is done. A finished node has no strip.
 */
export function SetupStrip({
  items,
  to,
}: {
  readonly items: readonly ChecklistItem[]
  /** Where the work is done: the node's Settings tab. */
  readonly to: string
}): ReactElement | null {
  const summary = setupSummary(items)
  if (summary.left.length === 0) return null
  return (
    <div role="region" aria-label={SETUP_LABEL} className={classes.strip}>
      <div className={classes.stripText}>
        <Group gap="xs" wrap="wrap">
          <SetupChip />
          <Title order={3} size="h4">
            Not in service yet
          </Title>
        </Group>
        <Text size="sm" c="dimmed">
          {summary.text}
        </Text>
      </div>
      <Button component={Link} to={to} rightSection={<IconArrowRight size={16} aria-hidden />} className={classes.stripButton}>
        Finish in Settings
      </Button>
    </div>
  )
}

/** The To do or Done tag beside a checklist item's label. */
export function TodoTag({ done }: { readonly done: boolean }): ReactElement {
  return (
    <Badge variant="light" radius="sm" color={done ? 'green' : 'gray'} className={classes.tag}>
      {done ? 'Done' : 'To do'}
    </Badge>
  )
}

/**
 * A settings row the checklist still needs: an amber tint and edge that run to
 * the card's edges. A row with nothing to do is drawn plain, the same box.
 */
export function TodoRow({
  todo,
  className,
  children,
}: {
  readonly todo: boolean
  readonly className?: string | undefined
  readonly children: ReactNode
}): ReactElement {
  return (
    <div className={[todo ? classes.todo : undefined, className].filter(Boolean).join(' ') || undefined} data-todo={todo || undefined}>
      {children}
    </div>
  )
}
