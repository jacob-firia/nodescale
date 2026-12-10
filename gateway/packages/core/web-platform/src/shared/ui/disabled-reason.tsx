// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * Disabled reason: says why a control is off.
 *
 * A disabled button fires no pointer events, so a tooltip on the button itself
 * never opens. With children, this wraps the control in a span that carries the
 * tooltip on hover, and puts the reason in the page for a screen reader (hidden
 * text the span is described by). With no reason it renders the control
 * untouched.
 *
 *   const reason = useRoleRestriction('POST /api/v1/firmware/rollouts')
 *   <DisabledReason reason={reason}>
 *     <Button disabled={reason !== null}>Start</Button>
 *   </DisabledReason>
 *
 * Or let it decide from the operation and pass whether to disable:
 *
 *   <DisabledReason operation="POST /api/v1/firmware/rollouts">
 *     {disabled => <Button disabled={disabled}>Start</Button>}
 *   </DisabledReason>
 *
 * With an operation and no children, it is the one line on screen beside a
 * group of controls that says which role they need (`DisabledReasonView`), or
 * nothing when the role may do the operation.
 */

import type React from 'react'
import { useId } from 'react'
import { Text, Tooltip, VisuallyHidden, type MantineSpacing } from '@mantine/core'

import {
  minimumRole,
  roleMayDo,
  useRole,
  useRoleRestriction,
  type Role,
  type RoleOperation,
} from '../lib/roles'

interface DisabledReasonViewProps {
  /** The role the control needs. */
  readonly need: Role
  /** What the control changes, as the sentence names it: "these" for a group, "this" for one. */
  readonly subject?: 'these' | 'this'
  /**
   * What the control does, when "change these" would not say it (a toggle in every row of a
   * list): "identify devices" reads "Your role can't identify devices; it needs …".
   */
  readonly action?: string
  /**
   * A sentence after the reason, for what the role can still do ("The Update and Config tabs
   * open read-only.").
   */
  readonly followedBy?: string
  /** For the control's `aria-describedby`, so a screen reader hears the reason with it. */
  readonly id?: string
  /** Space above the line, when it follows other text. */
  readonly mt?: MantineSpacing
  /** Space below the line, when the controls follow it. */
  readonly mb?: MantineSpacing
  /** Space at the sides, where the line sits on an edge-to-edge surface (a phone's list). */
  readonly px?: MantineSpacing
}

/**
 * The one line that says why a control that shows state is disabled for the role signed in.
 *
 * A control that shows state (a form, a switch, Acknowledge) stays visible for a role below the
 * one its operation needs, disabled, with this line on screen beside it, never a tooltip alone:
 * a reason in a tooltip is unreachable on a phone and invisible until hovered.
 */
export function DisabledReasonView({
  need,
  subject = 'these',
  action,
  followedBy,
  id,
  mt,
  mb,
  px,
}: DisabledReasonViewProps): React.ReactElement {
  const verb = subject === 'these' && !action ? 'they need' : 'it needs'
  const what = action ?? `change ${subject}`
  // A no-break space keeps the role's name with "role", so a narrow column never
  // leaves "role." alone on the last line.
  return (
    <Text
      id={id}
      size="sm"
      c="dimmed"
      mt={mt}
      mb={mb}
      px={px}
      data-disabled-reason=""
    >
      {`Your role can't ${what}; ${verb} the ${need}\u00a0role.`}
      {followedBy !== undefined && ` ${followedBy}`}
    </Text>
  )
}

type DisabledReasonChildren =
  | React.ReactNode
  | ((disabled: boolean) => React.ReactNode)

type DisabledReasonProps =
  | {
      /** Why the control is off; null or undefined when it is on. */
      readonly reason: string | null | undefined
      readonly operation?: never
      readonly children: DisabledReasonChildren
    }
  | {
      /** The operation the control performs; the reason comes from the role. */
      readonly operation: RoleOperation
      readonly reason?: never
      readonly children: DisabledReasonChildren
    }
  | (Omit<DisabledReasonViewProps, 'need'> & {
      /** The operation the controls perform; the line shows when the role may not. */
      readonly operation: RoleOperation
      readonly reason?: never
      readonly children?: never
    })

export function DisabledReason(
  props: DisabledReasonProps
): React.ReactElement | null {
  if (props.children === undefined) {
    if (props.operation === undefined) return null
    const { operation, ...line } = props
    return <RoleDisabledReasonLine operation={operation} {...line} />
  }
  return props.operation !== undefined ? (
    <RoleDisabledReason operation={props.operation}>
      {props.children}
    </RoleDisabledReason>
  ) : (
    <ReasonTooltip reason={props.reason ?? null}>{props.children}</ReasonTooltip>
  )
}

/** The reason line for the signed-in role, or nothing when the role may do the operation. */
function RoleDisabledReasonLine({
  operation,
  ...rest
}: Omit<DisabledReasonViewProps, 'need'> & {
  readonly operation: RoleOperation
}): React.ReactElement | null {
  const role = useRole()
  if (roleMayDo(role, operation)) return null
  return <DisabledReasonView need={minimumRole(operation)} {...rest} />
}

function RoleDisabledReason({
  operation,
  children,
}: {
  readonly operation: RoleOperation
  readonly children: DisabledReasonChildren
}): React.ReactElement {
  return (
    <ReasonTooltip reason={useRoleRestriction(operation)}>
      {children}
    </ReasonTooltip>
  )
}

function ReasonTooltip({
  reason,
  children,
}: {
  readonly reason: string | null
  readonly children: DisabledReasonChildren
}): React.ReactElement {
  const id = useId()
  const content =
    typeof children === 'function' ? children(reason !== null) : children
  if (reason === null) return <>{content}</>
  return (
    <Tooltip label={reason} withArrow multiline maw={280}>
      <span
        aria-describedby={id}
        data-testid="disabled-reason"
        style={{ display: 'inline-block' }}
      >
        {content}
        <VisuallyHidden id={id}>{reason}</VisuallyHidden>
      </span>
    </Tooltip>
  )
}
