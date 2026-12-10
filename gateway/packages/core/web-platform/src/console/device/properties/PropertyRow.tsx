// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import type { ReactElement } from 'react'
import { ActionIcon, Group, Stack, Table, Text, Tooltip } from '@mantine/core'
import { IconRefresh } from '@tabler/icons-react'
import { InlineEditActions } from '@iot/ui/atoms'
import { DimmedDash } from '../../../shared/ui/primary-value-cell'

import type {
  PropertySchema,
  PropertyValueInfo,
} from '../../../shared/api/generated/types.gen'
import { AccessBadge, TypeBadge } from './PropertyBadges'
import { propertyLabel } from './properties.rules'
import { PropertyEditInput } from './PropertyEditInput'
import { usePropertyEdit, type PropertyEditState } from './use-property-edit'
import { ROLE_REFUSAL } from '../../../shared/lib/roles'

export interface PropertyItemProps {
  readonly deviceId: string
  readonly featureSet: string
  readonly property: PropertySchema
  readonly value: PropertyValueInfo | undefined
  readonly isOnline: boolean
}

/**
 * Which table the row sits in: the desktop's six columns, or the tablet's
 * four, where the access chip moves beside the key and the type into the
 * property's tooltip, so Reported, Target and Edit all fit on screen.
 */
export type PropertyTableLayout = 'desktop' | 'tablet'

export interface PropertyRowProps extends PropertyItemProps {
  readonly layout: PropertyTableLayout
  /** Whether the table has an Edit column: not for a role that cannot write. */
  readonly showEdit: boolean
}

const EDITING_BG = 'var(--mantine-color-blue-light)'

/**
 * The property's name: the application's label when its bundle gives one, with
 * the wire name beside it, and its help or description on hover. Label and help
 * are the application author's text, rendered as text.
 */
export function PropertyName({
  property,
  size,
}: {
  readonly property: PropertySchema
  readonly size: 'sm' | 'md'
}): ReactElement {
  const label = propertyLabel(property)
  const help = property.hints?.help || property.description
  const name =
    label === property.name ? (
      <Text
        size={size}
        ff="monospace"
        fw={size === 'md' ? 600 : undefined}
        style={help ? { cursor: 'help' } : undefined}
      >
        {property.name}
      </Text>
    ) : (
      <Group
        gap={6}
        wrap="nowrap"
        style={help ? { cursor: 'help' } : undefined}
      >
        <Text size={size} fw={size === 'md' ? 600 : 500}>
          {label}
        </Text>
        <Text size="xs" ff="monospace" c="dimmed">
          {property.name}
        </Text>
      </Group>
    )
  return help ? (
    <Tooltip label={help} multiline w={300}>
      {name}
    </Tooltip>
  ) : (
    name
  )
}

/**
 * A reported or target value, or the one dimmed dash when there is none.
 * Volatile values are dimmed and italic: the firmware does not report them by
 * itself, so what shows may be old.
 */
export function PropertyValueText({
  text,
  dimmed,
  size = 'sm',
}: {
  readonly text: string | null
  readonly dimmed: boolean
  readonly size?: 'xs' | 'sm' | 'md'
}): ReactElement {
  if (text === null) {
    return <DimmedDash size={size === 'md' ? 'md' : 'sm'} name="No value" />
  }
  return (
    <Text
      size={size}
      ff="monospace"
      style={{ overflowWrap: 'anywhere' }}
      {...(dimmed ? { fs: 'italic', c: 'dimmed' } : {})}
    >
      {text}
    </Text>
  )
}

/**
 * The tablet's property cell: the label over the key, with the access chip
 * beside the key; the type and the help are in its tooltip.
 */
function PropertyNameStacked({
  property,
}: {
  readonly property: PropertySchema
}): ReactElement {
  const label = propertyLabel(property)
  const help = property.hints?.help || property.description
  return (
    <Tooltip
      label={help ? `${property.propType} · ${help}` : property.propType}
      multiline
      w={300}
    >
      <Stack gap={4} style={{ cursor: 'help' }}>
        <Text size="sm">{label}</Text>
        <Group gap={4} wrap="nowrap">
          <Text size="xs" ff="monospace" c="dimmed">
            {property.name}
          </Text>
          <AccessBadge access={property.access} fit />
        </Group>
      </Stack>
    </Tooltip>
  )
}

/** The force-read control of a volatile property. */
export function ForceReadButton({
  name,
  state,
}: {
  readonly name: string
  readonly state: PropertyEditState
}): ReactElement {
  return (
    <Tooltip
      label={
        state.canForceRead
          ? 'Read this property now; the value updates on the next poll'
          : ROLE_REFUSAL
      }
    >
      <ActionIcon
        size="sm"
        variant="subtle"
        onClick={state.handleForceRead}
        disabled={!state.canForceRead}
        loading={state.isForceReading}
        aria-label={`Refresh ${name}`}
      >
        <IconRefresh size={16} />
      </ActionIcon>
    </Tooltip>
  )
}

/**
 * One property in the table. Reported and Target side by side are the write
 * story: a property is either doing what it was told, or holding a target it
 * has not reached yet. Only a writable row has a pencil, and only a role that
 * may write gets the Edit column at all.
 */
export function PropertyRow({
  layout,
  showEdit,
  ...props
}: PropertyRowProps): ReactElement {
  const { property } = props
  const state = usePropertyEdit(props)
  const valueSize = layout === 'tablet' ? 'xs' : 'sm'

  return (
    <Table.Tr
      style={state.editing ? { backgroundColor: EDITING_BG } : undefined}
    >
      {layout === 'tablet' ? (
        <Table.Td>
          <PropertyNameStacked property={property} />
        </Table.Td>
      ) : (
        <>
          <Table.Td>
            <PropertyName property={property} size="sm" />
          </Table.Td>
          <Table.Td>
            <TypeBadge type={property.propType} />
          </Table.Td>
          <Table.Td>
            <AccessBadge access={property.access} />
          </Table.Td>
        </>
      )}
      <Table.Td ta="right">
        <Group gap="xs" wrap="nowrap" justify="flex-end">
          <PropertyValueText
            text={state.reported}
            dimmed={state.isVolatile}
            size={valueSize}
          />
          {state.isVolatile && state.canForceRead && (
            <ForceReadButton name={property.name} state={state} />
          )}
        </Group>
      </Table.Td>
      <Table.Td ta="right">
        <Group justify="flex-end">
          <PropertyValueText
            text={state.desired}
            dimmed={state.isVolatile}
            size={valueSize}
          />
        </Group>
      </Table.Td>
      {showEdit && (
        <Table.Td ta="right">
          {property.isWritable && (
            <>
              <Group gap={4} align="center" justify="flex-end" wrap="nowrap">
                {state.editing && (
                  <PropertyEditInput
                    property={property}
                    value={state.editValue}
                    onChange={state.setEditValue}
                    onSave={state.handleSave}
                    onCancel={state.handleCancel}
                    isSaving={state.isSaving}
                  />
                )}
                <InlineEditActions
                  editing={state.editing}
                  isSaving={state.isSaving}
                  canEdit={state.disabledReason === null}
                  {...(state.disabledReason
                    ? { disabledReason: state.disabledReason }
                    : {})}
                  {...(state.queuedReason
                    ? { enabledReason: state.queuedReason }
                    : {})}
                  entityName={property.name}
                  onStart={state.handleStartEdit}
                  onSave={state.handleSave}
                  onCancel={state.handleCancel}
                />
              </Group>
              {state.saveError && (
                <Text size="xs" c="red">
                  {state.saveError}
                </Text>
              )}
            </>
          )}
        </Table.Td>
      )}
    </Table.Tr>
  )
}
