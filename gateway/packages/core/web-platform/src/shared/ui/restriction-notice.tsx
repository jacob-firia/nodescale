// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * Restriction notice: tells the user, once per screen, that their role keeps
 * them from changing what they see ("A read-only screen shows a 'View only'
 * notice once, not on every button").
 *
 * With no `operation` it shows for a viewer. With one it shows when the
 * signed-in role may not do that operation. It renders nothing when no role
 * is known (an older gateway): the gateway still refuses on its own.
 *
 * `RoleRestrictionNotice` is the notice for a screen or section the role cannot
 * use at all (the device terminal, minting an agent's token): it names the role
 * held, the role needed and who to ask.
 */

import type React from 'react'
import { Alert, Text } from '@mantine/core'
import { IconEye, IconLock } from '@tabler/icons-react'
import {
  minimumRole,
  roleMayDo,
  roleRestriction,
  useRole,
  ROLE_LABELS,
  type Role,
  type RoleOperation,
} from '../lib/roles'
import { leftAccentAlertStyles } from './left-accent-alert-styles'

export const VIEW_ONLY_TITLE = 'View only'

/* The gray accent's title colour (Mantine's light variant) falls short of 4.5:1 on the notice's
 * pale background under some products' palettes, so the heading takes the message's text colour,
 * which the left accent's border and icon already set apart. */
const grayAccent = leftAccentAlertStyles('gray')
export const restrictionNoticeStyles = {
  ...grayAccent,
  title: { color: grayAccent.message.color },
  // Mantine colours the heading's text span (the label) itself, so it is set here too.
  label: { color: grayAccent.message.color },
}

/** The notice's sentence for a viewer, with no particular operation in mind. */
export function viewOnlyText(): string {
  return 'You are signed in as viewer, so you can look but not change anything here.'
}

/**
 * The notice's text for `role`, or null when it should not show. Pure, so a
 * screen or a test can ask without rendering.
 */
export function restrictionNoticeText(
  role: Role | null,
  operation?: RoleOperation
): string | null {
  if (role === null) return null
  if (operation === undefined) return role === 'viewer' ? viewOnlyText() : null
  return roleRestriction(role, operation)
}

interface RestrictionNoticeProps {
  /** The operation this screen is for; omit for a plain "View only" notice. */
  readonly operation?: RoleOperation
  /** Heading; "View only" by default. */
  readonly title?: string
  /** Replaces the default sentence when the notice shows. */
  readonly children?: React.ReactNode
}

export function RestrictionNotice({
  operation,
  title = VIEW_ONLY_TITLE,
  children,
}: RestrictionNoticeProps): React.ReactElement | null {
  const text = restrictionNoticeText(useRole(), operation)
  if (text === null) return null
  return (
    <Alert
      variant="light"
      color="gray"
      title={title}
      icon={<IconEye size={16} aria-hidden="true" />}
      styles={restrictionNoticeStyles}
      role="status"
      data-testid="restriction-notice"
    >
      {children ?? text}
    </Alert>
  )
}

interface RestrictionNoticeViewProps {
  /** The role the screen or section needs. */
  readonly need: Role
  /** The role signed in, when known. */
  readonly held?: Role | null
  /** What the screen is for, in a sentence, before the restriction is stated. */
  readonly children?: React.ReactNode
}

/**
 * The one notice for a screen or section the signed-in role cannot use at all (the device
 * terminal, minting an agent's token). It names the role held, the role needed and who to ask,
 * the same way everywhere, instead of each screen wording and styling its own refusal.
 */
export function RestrictionNoticeView({
  need,
  held,
  children,
}: RestrictionNoticeViewProps): React.ReactElement {
  const needLabel = ROLE_LABELS[need]
  return (
    <Alert
      variant="light"
      color="gray"
      icon={<IconLock size={18} aria-hidden="true" />}
      title={`${needLabel}s only`}
      data-restriction-notice=""
    >
      {children && (
        <Text size="sm" mb={4}>
          {children}
        </Text>
      )}
      <Text size="sm">
        {held
          ? `You are signed in as ${ROLE_LABELS[held].toLowerCase()}, so you can't use this. Ask ${need === 'owner' ? 'an owner' : 'an operator or owner'} of this gateway.`
          : `This needs the ${need} role. Ask ${need === 'owner' ? 'an owner' : 'an operator or owner'} of this gateway.`}
      </Text>
    </Alert>
  )
}

interface RoleRestrictionNoticeProps {
  /** The operation the screen or section exists to perform, as `'METHOD /path'`. */
  readonly operation: RoleOperation
  /** What the screen is for, in a sentence, before the restriction is stated. */
  readonly children?: React.ReactNode
}

/** `RestrictionNoticeView` for the signed-in role, or nothing when the role may do the operation. */
export function RoleRestrictionNotice({
  operation,
  children,
}: RoleRestrictionNoticeProps): React.ReactElement | null {
  const role = useRole()
  if (roleMayDo(role, operation)) return null
  return (
    <RestrictionNoticeView need={minimumRole(operation)} held={role}>
      {children}
    </RestrictionNoticeView>
  )
}
