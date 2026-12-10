// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * DeviceListCard — shared layout scaffold for mobile "device" cards.
 *
 * One structure for every device-row table (assets, each device kind's
 * roster, pending, and the commission/OTA/fleet pickers) so they stay
 * visually consistent instead of drifting per-table. The card's anatomy:
 *
 *   ┌────────────────────────────────────────────┐
 *   │ [sel] NAME (headline)            STATE pill  │  header
 *   │       type sublabel                          │
 *   │ PRIMARY value (prominent)        secondary   │  vitals
 *   │ primary label                                │
 *   │                            [ row action(s) ] │  actions
 *   │ quiet meta line (mesh · seen)                │  meta
 *   │ ── abnormal-only ──  alarms · faults · safety │  footer
 *   └────────────────────────────────────────────┘
 *
 * `actions` gets its own row rather than sharing the vitals line: at 393px a
 * touch-sized control beside the primary value and battery leaves none of the
 * three legible. A card with no `secondary` has the room, so there the
 * control takes the secondary's place, beside the primary value. It sits above `meta` and outside `footer` because `footer` is
 * abnormal-only — a control there would give every healthy card a divider.
 *
 * A card with `actions` should also get `onNameActivate` (and its table
 * `cardOwnsControls`): the row container cannot be a `role="button"`
 * once it contains a control, so the name takes over as the card's own named,
 * focusable way in. It stays visually identical to the plain headline.
 *
 * Decoupling: this lives in @iot/ui and must not import app atoms. Variable
 * content (state pill, primary value, battery, mesh, freshness, footer chips)
 * is passed as slots; the consuming app fills them with its own atoms. The
 * scaffold owns only structure, spacing, and the headline/meta typography.
 *
 * Color discipline: the scaffold paints nothing by state. "Reserve color for
 * abnormal" is enforced by the slot content (e.g. a ghost state pill for normal
 * modes) and by omitting `footer`/`statusColor` when the row is healthy — a
 * healthy card is a quiet grey card.
 */

import type { CSSProperties, ReactNode } from 'react'
import type { MantineColor } from '@mantine/core'
import {
  Box,
  Divider,
  Group,
  Stack,
  Text,
  UnstyledButton,
} from '@mantine/core'
import { clsx } from 'clsx'
import { EntityCard } from '../../../atoms/entity-card'
import classes from './DeviceListCard.module.css'

export interface DeviceListCardProps {
  /** Identity headline — device name or id. */
  readonly name: ReactNode
  /** Render the name in the monospace face (device ids/codes). Default false. */
  readonly monoName?: boolean
  /** Small dimmed sublabel under the name (e.g. device type). */
  readonly typeLabel?: ReactNode
  /** State pill node, supplied by the consumer (reserve-color handled there). Top-right. */
  readonly state?: ReactNode
  /** Selection control (radio/checkbox) for picker tables; sits left of the name. */
  readonly selectionControl?: ReactNode
  /** Prominent, type-defining value (temperature / humidity / …). Rendered large + mono. */
  readonly primary?: ReactNode
  /** Caption under the primary value (e.g. "Humidity"). */
  readonly primaryLabel?: string
  /** Secondary vital, right-aligned beside the primary (e.g. battery). */
  readonly secondary?: ReactNode
  /**
   * Per-row control(s) — e.g. Identify. Right-aligned on their own row.
   *
   * The card is usually itself tappable (opening detail), so anything put here
   * must stop propagation, and should meet the 44px touch floor: this is the
   * only place a field tech can drive the row from a phone.
   */
  readonly actions?: ReactNode
  /**
   * Opens this row. Pass it whenever the card carries `actions`: the row
   * container then can't be a `role="button"` (a control nested in one is
   * invalid), so the name becomes the card's own named, focusable control and
   * keyboard users keep a way in. Pointer users can still tap the card.
   */
  readonly onNameActivate?: () => void
  /** Quiet meta line (e.g. "Mesh 92% · 8s ago"). Rendered small/dimmed. */
  readonly meta?: ReactNode
  /** Abnormal-only footer content (alarm/fault/safety chips). Omit when healthy. */
  readonly footer?: ReactNode
  readonly onClick?: React.MouseEventHandler<HTMLDivElement>
  readonly selected?: boolean
  /** Optional border tint — use sparingly, only for abnormal rows. */
  readonly statusColor?: MantineColor
  readonly className?: string
}

const MIN_W_0: CSSProperties = { minWidth: 0 }
const NO_SHRINK: CSSProperties = { flexShrink: 0 }

export function DeviceListCard({
  name,
  monoName = false,
  typeLabel,
  state,
  selectionControl,
  primary,
  primaryLabel,
  secondary,
  actions,
  onNameActivate,
  meta,
  footer,
  onClick,
  selected,
  statusColor,
  className,
}: DeviceListCardProps): React.ReactElement {
  const inlineActions = actions != null && secondary == null
  return (
    <EntityCard
      {...(onClick ? { onClick } : {})}
      {...(selected !== undefined ? { selected } : {})}
      {...(statusColor ? { statusColor } : {})}
      {...(className ? { className } : {})}
    >
      <Stack gap="sm">
        {/* Header: identity + state */}
        <Group
          justify="space-between"
          align="flex-start"
          wrap="nowrap"
          gap="sm"
        >
          <Group gap="sm" align="flex-start" wrap="nowrap" style={MIN_W_0}>
            {selectionControl ? (
              <Box style={NO_SHRINK}>{selectionControl}</Box>
            ) : null}
            <Stack gap={2} style={MIN_W_0}>
              {onNameActivate ? (
                <UnstyledButton
                  onClick={e => {
                    e.stopPropagation()
                    onNameActivate()
                  }}
                  className={clsx(
                    classes['name'],
                    monoName && classes['mono'],
                    classes['nameButton']
                  )}
                  fw={600}
                >
                  {name}
                </UnstyledButton>
              ) : (
                <Text
                  fw={600}
                  className={clsx(classes['name'], monoName && classes['mono'])}
                >
                  {name}
                </Text>
              )}
              {typeLabel != null ? (
                <Text size="xs" c="dimmed">
                  {typeLabel}
                </Text>
              ) : null}
            </Stack>
          </Group>
          {state != null ? <Box style={NO_SHRINK}>{state}</Box> : null}
        </Group>

        {/* Vitals: prominent primary value + secondary (battery), or the
            row action(s) where there is no secondary */}
        {primary != null || secondary != null || inlineActions ? (
          <Group
            data-testid="device-card-vitals"
            justify="space-between"
            align={inlineActions ? 'center' : 'flex-end'}
            wrap="nowrap"
            gap="sm"
          >
            {primary != null ? (
              <Stack gap={2} style={MIN_W_0}>
                <Box className={classes['primary'] ?? ''}>{primary}</Box>
                {primaryLabel ? (
                  <Text size="xs" c="dimmed" tt="uppercase">
                    {primaryLabel}
                  </Text>
                ) : null}
              </Stack>
            ) : (
              <span />
            )}
            {secondary != null ? (
              <Box style={NO_SHRINK}>{secondary}</Box>
            ) : null}
            {inlineActions ? (
              <Group gap="sm" wrap="nowrap" style={NO_SHRINK}>
                {actions}
              </Group>
            ) : null}
          </Group>
        ) : null}

        {/* Row action(s) — own row so the control stays touch-sized */}
        {actions != null && !inlineActions ? (
          <Group gap="sm" wrap="wrap" justify="flex-end" align="center">
            {actions}
          </Group>
        ) : null}

        {/* Quiet meta line */}
        {meta != null ? (
          <Text
            component="div"
            size="xs"
            c="dimmed"
            className={classes['meta'] ?? ''}
          >
            {meta}
          </Text>
        ) : null}

        {/* Abnormal-only footer */}
        {footer != null ? (
          <>
            <Divider />
            <Group gap="sm" wrap="wrap" align="center">
              {footer}
            </Group>
          </>
        ) : null}
      </Stack>
    </EntityCard>
  )
}
