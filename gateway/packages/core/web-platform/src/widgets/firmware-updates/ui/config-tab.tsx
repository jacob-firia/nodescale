// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * The Config tab: every firmware setting the gateway keeps, one row each.
 *
 * Two groups, TFTP then Multicast, each mesh's multicast values on rows of
 * their own, so every value in force shows beside its default. Nothing saves
 * as it is typed: a change brings up Save and Cancel, and Restore defaults
 * puts every setting back to its default for the operator to save.
 */

import { useState, type ReactElement } from 'react'
import {
  Badge,
  Box,
  Button,
  Card,
  Divider,
  Group,
  NumberInput,
  Paper,
  Skeleton,
  Stack,
  Switch,
  Text,
  Title,
} from '@mantine/core'

import type { FirmwareSettingsResponse } from '../../../shared/api/generated/types.gen'
import { useRoleMayDo, type RoleOperation } from '../../../shared/lib/roles'
import { DisabledReason } from '../../../shared/ui/disabled-reason'
import { RestrictionNotice } from '../../../shared/ui/restriction-notice'
import { errorWords } from '../api/firmware-api'
import { useSaveFirmwareSettings } from '../api/firmware-updates.mutations'
import { useFirmwareSettings } from '../api/firmware-updates.queries'
import {
  SETTING_GROUPS,
  fieldError,
  formatSetting,
  isValidSettings,
  sameSettings,
  type FirmwareSettings,
  type SettingField,
} from '../model/settings-form'
import { ErrorNote } from './firmware-parts'
import { RoleFieldset } from '../../../shared/ui/role-fieldset'

const SAVE_SETTINGS: RoleOperation = 'POST /api/v1/firmware/settings'

function SettingRow({
  field,
  value,
  saved,
  fallback,
  disabled,
  onChange,
}: {
  readonly field: SettingField
  readonly value: FirmwareSettings[keyof FirmwareSettings]
  readonly saved: FirmwareSettings[keyof FirmwareSettings]
  readonly fallback: FirmwareSettings[keyof FirmwareSettings]
  readonly disabled: boolean
  readonly onChange: (value: number | boolean) => void
}): ReactElement {
  const error = fieldError(field, value)
  return (
    <Group justify="space-between" align="flex-start" wrap="wrap" gap="sm" py="xs">
      <Box style={{ flex: '1 1 320px' }} miw={0}>
        <Group gap="xs">
          <Text size="sm" fw={500}>
            {field.label}
          </Text>
          {value !== saved && (
            <Badge size="xs" variant="light">
              Unsaved
            </Badge>
          )}
        </Group>
        <Text size="xs" c="dimmed">
          {field.description}
        </Text>
      </Box>
      <Stack gap={2} w={200} align="flex-end">
        {field.kind === 'switch' ? (
          <Switch
            aria-label={field.label}
            checked={value === true}
            onChange={e => onChange(e.currentTarget.checked)}
            disabled={disabled}
            mt={4}
          />
        ) : (
          <NumberInput
            aria-label={field.label}
            w="100%"
            size="sm"
            value={typeof value === 'number' ? value : ''}
            min={field.min}
            max={field.max}
            step={field.step}
            decimalScale={field.decimals}
            allowDecimal={field.decimals > 0}
            disabled={disabled}
            error={error}
            rightSection={
              field.unit ? (
                <Text size="xs" c="dimmed" pr={6} style={{ whiteSpace: 'nowrap' }}>
                  {field.unit}
                </Text>
              ) : undefined
            }
            rightSectionWidth={field.unit ? 76 : undefined}
            rightSectionPointerEvents="none"
            onChange={v => onChange(typeof v === 'number' ? v : NaN)}
          />
        )}
        <Text size="xs" c="dimmed">
          Default {formatSetting(field, fallback)}
        </Text>
      </Stack>
    </Group>
  )
}

function SettingsForm({
  answer,
}: {
  readonly answer: FirmwareSettingsResponse
}): ReactElement {
  const { settings: saved, defaults } = answer
  const save = useSaveFirmwareSettings()
  const maySave = useRoleMayDo(SAVE_SETTINGS)
  const [edits, setEdits] = useState<FirmwareSettings | null>(null)
  const [done, setDone] = useState(false)
  const form = edits ?? saved
  const dirty = !sameSettings(form, saved)
  const valid = isValidSettings(form)
  const changed = SETTING_GROUPS.flatMap(g => g.fields).filter(
    f => form[f.key] !== saved[f.key]
  ).length

  const set = (patch: Partial<FirmwareSettings>): void => {
    setDone(false)
    save.reset()
    setEdits({ ...form, ...patch })
  }

  return (
    <Stack gap="md">
      <RestrictionNotice operation={SAVE_SETTINGS} />
      <Group justify="space-between" align="center">
        <Text size="sm" c="dimmed">
          Kept on the gateway. Every update started from here takes them.
        </Text>
        <DisabledReason operation={SAVE_SETTINGS}>
          {refused => (
            <Button
              variant="default"
              size="xs"
              disabled={refused || sameSettings(form, defaults)}
              onClick={() => set(defaults)}
            >
              Restore defaults
            </Button>
          )}
        </DisabledReason>
      </Group>

      {SETTING_GROUPS.map(group => (
        <Card key={group.title} withBorder radius="sm" p="md" component="section" aria-label={group.title}>
          <Title order={3} fz="lg">
            {group.title}
          </Title>
          <Text size="xs" c="dimmed" mb="xs">
            {group.description}
          </Text>
          {group.fields.map((field, i) => (
            <Box key={field.key}>
              {i > 0 && <Divider />}
              <SettingRow
                field={field}
                value={form[field.key]}
                saved={saved[field.key]}
                fallback={defaults[field.key]}
                disabled={
                  !maySave ||
                  ((field.key === 'autoRetryDelaySec' || field.key === 'maxRetries') &&
                    !form.autoRetryEnabled)
                }
                onChange={v => set({ [field.key]: v })}
              />
            </Box>
          ))}
        </Card>
      ))}

      {save.error && <ErrorNote title="Not saved">{errorWords(save.error)}</ErrorNote>}
      {done && !dirty && (
        <Text size="sm" c="dimmed" ta="right">
          Saved.
        </Text>
      )}

      {dirty && (
        <Paper
          withBorder
          shadow="md"
          radius="sm"
          p="sm"
          style={{ position: 'sticky', bottom: 'var(--mantine-spacing-md)', zIndex: 2 }}
        >
          <Group justify="space-between">
            <Text size="sm">
              {changed} unsaved change{changed === 1 ? '' : 's'}
            </Text>
            <Group gap="xs">
              <Button
                variant="default"
                onClick={() => {
                  setEdits(null)
                  save.reset()
                }}
              >
                Cancel
              </Button>
              <Button
                disabled={!valid}
                loading={save.isPending}
                onClick={() =>
                  save.mutate(form, {
                    onSuccess: () => {
                      setEdits(null)
                      setDone(true)
                    },
                  })
                }
              >
                Save
              </Button>
            </Group>
          </Group>
        </Paper>
      )}
    </Stack>
  )
}

export function ConfigTab(): ReactElement {
  const settings = useFirmwareSettings()
  if (settings.error) {
    return (
      <ErrorNote title="The gateway could not read its firmware settings">
        {errorWords(settings.error)}
      </ErrorNote>
    )
  }
  if (settings.isPending) return <Skeleton h={320} radius="sm" />
  return (
    <RoleFieldset operation="POST /api/v1/firmware/settings">
      <SettingsForm answer={settings.data} />
    </RoleFieldset>
  )
}
