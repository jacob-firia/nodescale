// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * Measurement units, as one choice: Imperial or Metric.
 *
 * The gateway keeps a temperature and a length unit for the whole site; this
 * writes a clean preset of both at once. A site whose units were set one by
 * one matches neither preset; the card says so, and picking one sets both.
 */

import { Alert, SegmentedControl, Skeleton, Stack, Text } from '@mantine/core'
import { IconAlertCircle } from '@tabler/icons-react'

import { useGatewaySettings } from '../../../entities/settings'
import type { DisplayUnits } from '../../../app/stores'
import { DisabledReason } from '../../../shared/ui/disabled-reason'
import { useUpdateDisplayUnits } from '../api/site-settings.mutations'
import { MEASUREMENT_SYSTEM_PRESETS } from '../model/measurement-system'

// Metric first: it is the usual system almost everywhere, so most sites keep the first choice.
const SYSTEMS = [
  { label: 'Metric (°C, m)', value: 'metric' },
  { label: 'Imperial (°F, ft)', value: 'imperial' },
] as const

/** The preset a site's temperature and length match, if either. */
function systemOf(units: DisplayUnits): 'imperial' | 'metric' | 'custom' {
  for (const value of ['imperial', 'metric'] as const) {
    const preset = MEASUREMENT_SYSTEM_PRESETS[value]
    if (
      units.temperatureUnit === preset.temperatureUnit &&
      units.lengthUnit === preset.lengthUnit
    ) {
      return value
    }
  }
  return 'custom'
}

export function UnitsSection(): React.ReactElement {
  const { data: settings, isPending } = useGatewaySettings()
  const update = useUpdateDisplayUnits()

  if (isPending || !settings) return <Skeleton h={36} />

  const units = {
    temperatureUnit: settings.temperatureUnit,
    lengthUnit: settings.lengthUnit,
  } as DisplayUnits
  const system = systemOf(units)

  return (
    <Stack gap="xs">
      <DisabledReason operation="PUT /api/v1/gateway/display-units">
        {refused => (
          <SegmentedControl
            fullWidth
            data={[...SYSTEMS]}
            value={system === 'custom' ? '' : system}
            disabled={refused || update.isPending}
            onChange={value => {
              if (value === 'imperial' || value === 'metric') {
                update.mutate(MEASUREMENT_SYSTEM_PRESETS[value])
              }
            }}
            aria-label="Measurement units"
          />
        )}
      </DisabledReason>
      {system === 'custom' && (
        <Text size="sm" c="dimmed">
          This site's units are a mix (
          {units.temperatureUnit === 'C' ? '°C' : '°F'}, {units.lengthUnit}).
          Choose one to set both.
        </Text>
      )}
      {update.error && (
        <Alert
          color="red"
          icon={<IconAlertCircle size={16} aria-hidden="true" />}
        >
          The units were not saved: {update.error.message}
        </Alert>
      )}
    </Stack>
  )
}
