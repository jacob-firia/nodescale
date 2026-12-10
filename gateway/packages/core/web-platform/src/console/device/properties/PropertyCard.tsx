// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import type { ReactElement } from 'react'
import { Button, Card, Group, Stack, Text, Tooltip } from '@mantine/core'
import { IconPencil } from '@tabler/icons-react'

import { AccessBadge, TypeBadge } from './PropertyBadges'
import { PropertyEditInput } from './PropertyEditInput'
import { propertyLabel } from './properties.rules'
import {
  ForceReadButton,
  PropertyValueText,
  type PropertyItemProps,
} from './PropertyRow'
import { usePropertyEdit } from './use-property-edit'

/**
 * One property on a phone: the table's row as a card with full-size controls.
 * The label has its own line, so the key and the chips under it never crowd
 * each other; the Target line (once a target is set) and the Edit bar are a
 * writable property's, and the bar only a role that may write gets.
 */
export function PropertyCard(props: PropertyItemProps): ReactElement {
  const { property } = props
  const state = usePropertyEdit(props)
  const canEdit = state.disabledReason === null
  const label = propertyLabel(property)

  return (
    <Card withBorder padding="md">
      <Stack gap="sm">
        <Stack gap={2}>
          <Text size="md" fw={600}>
            {label}
          </Text>
          <Group justify="space-between" align="center" wrap="nowrap" gap="sm">
            <Text
              size="xs"
              ff="monospace"
              c="dimmed"
              miw={0}
              style={{ overflowWrap: 'anywhere' }}
            >
              {property.name}
            </Text>
            <Group gap="xs" wrap="nowrap">
              <TypeBadge type={property.propType} fit />
              <AccessBadge access={property.access} fit />
            </Group>
          </Group>
        </Stack>

        <Group justify="space-between" align="center" wrap="nowrap">
          <Text size="sm" c="dimmed">
            Reported
          </Text>
          <Group gap="xs" wrap="nowrap">
            <PropertyValueText
              text={state.reported}
              dimmed={state.isVolatile}
              size="md"
            />
            {state.isVolatile && state.canForceRead && (
              <ForceReadButton name={property.name} state={state} />
            )}
          </Group>
        </Group>

        {/* A target nobody has set (a command such as an acknowledge) has no
            line: the table's Target column shows its dash. */}
        {property.isWritable && state.desired !== null && (
          <Group justify="space-between" align="center" wrap="nowrap">
            <Text size="sm" c="dimmed">
              Target
            </Text>
            <PropertyValueText
              text={state.desired}
              dimmed={state.isVolatile}
              size="md"
            />
          </Group>
        )}

        {property.isWritable && state.canWrite && !state.editing && (
          <Tooltip
            label={
              state.disabledReason ??
              state.queuedReason ??
              `Edit ${property.name}`
            }
          >
            <Button
              fullWidth
              variant="light"
              leftSection={<IconPencil size={18} />}
              onClick={state.handleStartEdit}
              disabled={!canEdit}
              h={44}
            >
              Edit
            </Button>
          </Tooltip>
        )}

        {state.editing && (
          <Stack gap="sm">
            <PropertyEditInput
              property={property}
              value={state.editValue}
              onChange={state.setEditValue}
              onSave={state.handleSave}
              onCancel={state.handleCancel}
              isSaving={state.isSaving}
              size="md"
            />
            <Group gap="xs" grow>
              <Button
                color="green"
                onClick={state.handleSave}
                loading={state.isSaving}
                h={44}
              >
                Save
              </Button>
              <Button
                color="gray"
                variant="light"
                onClick={state.handleCancel}
                h={44}
              >
                Cancel
              </Button>
            </Group>
            {state.saveError && (
              <Text size="xs" c="red">
                {state.saveError}
              </Text>
            )}
          </Stack>
        )}
      </Stack>
    </Card>
  )
}
