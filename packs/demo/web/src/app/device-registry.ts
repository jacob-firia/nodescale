// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * The demo shell's device registry — the demo product's composition of the core
 * web platform (`@iot/web-platform`).
 *
 * The demo composes exactly one device kind of its own: the environmental
 * sensor (`env_sensor`, the temperature/humidity node). Every other device
 * falls through to the core `'unknown'` variant, which the union composer keeps
 * terminal, so a device the demo has no screen for still validates and renders
 * the generic fallback rather than failing to parse.
 *
 * Both view-model schemas come from the core web platform's generated client,
 * generated from the reference application's own API, never from a pack: the
 * demo shell must gain nothing from one, and the only kind it teaches the
 * platform about is the one its own backend product serves.
 */
import { lazy } from 'react'
import { IconDroplet, IconTemperature } from '@tabler/icons-react'
import { EnvSensorPrimaryValue } from '@/env-sensor/env-sensor-primary-value'
import { envSensorAlarmWording } from '@/env-sensor/env-sensor-alarm-wording'
import {
  createUnknownDeviceKind,
  createWebRegistry,
  installActiveDeviceRegistry,
  type DeviceRoleEvidence,
  type DeviceKindDefinition,
  type DeviceKindMapMarker,
  type WebPack,
  type WebRegistry,
} from '@iot/web-platform'

import type { z } from 'zod'
import {
  zEnvSensorNodeViewModel,
  zGenericNodeViewModel,
} from '@iot/web-platform/shared/api/generated/zod.gen'

/** The environmental sensor's wire `kind`. */
export const ENV_SENSOR_KIND = 'env_sensor'

const ENV_SENSOR_LABEL = 'Environmental Sensor'

/**
 * The sensor's device-detail body. Loaded lazily, which also keeps the import
 * one-way at module evaluation: the view reads devices through the union this
 * module builds, so a static import here would be a cycle.
 */
const EnvSensorOverview = lazy(
  () => import('@/env-sensor/env-sensor-overview')
)

/**
 * The sensor on the site map: a status circle with Tabler's `temperature`
 * glyph, the same icon the list and the device page draw for it. Raw SVG
 * children in a 0 0 24 24 viewBox, because the map draws markers as SVG text.
 */
const ENV_SENSOR_MAP_MARKER: DeviceKindMapMarker = {
  shape: 'circle',
  glyphPaths:
    '<path d="M10 13.5a4 4 0 1 0 4 0v-8.5a2 2 0 0 0 -4 0v8.5" />' +
    '<path d="M10 9l4 0" />',
}

/**
 * The dashboard's environment tile: the first sensor's temperature and
 * humidity against its alarm thresholds. Loaded with the Applications tab.
 */
const EnvTrendTile = lazy(async () => ({
  default: (await import('@/env-sensor/trend-card/env-trend-card.container'))
    .EnvTrendCardContainer,
}))

/**
 * The reference application's own web pack: the environmental sensor's kind,
 * which the registry below holds, and its dashboard tile and alarm type, which
 * `register-packs` composes.
 */
export const environmentWebPack: WebPack = {
  id: 'environment',
  // The sensor's humidity alarm, above or below its thresholds, which clears
  // itself once the reading is back inside them. With no `filterOrder`, the
  // alarm page's Type filter does not list it.
  alarmTypes: {
    humidity: {
      label: 'Humidity',
      color: 'cyan',
      icon: IconDroplet,
      recovery: 'self-clearing',
    },
  },
  dashboardTiles: [
    { id: 'env-trend', region: 'applications', component: EnvTrendTile },
  ],
  deviceKinds: [
    {
      kind: ENV_SENSOR_KIND,
      featureSets: ['envsns'],
      label: ENV_SENSOR_LABEL,
      icon: IconTemperature,
      color: 'teal',
      vmSchema: zEnvSensorNodeViewModel,
      // The kind adds no tabs: the console's device page draws its own
      // (Overview and Settings, plus Properties and Terminal in a development
      // build).
      detailTabs: [],
      overviewView: EnvSensorOverview,
      // The site list's Primary Value column: air temperature, red in a
      // temperature alarm.
      primaryValueCell: EnvSensorPrimaryValue,
      primaryValueLabel: 'Temperature',
      mapMarker: ENV_SENSOR_MAP_MARKER,
      // The alarm list says which reading crossed which threshold, and shows
      // the air temperature now.
      alarmWording: envSensorAlarmWording,
      listFilters: {
        typeOption: { value: ENV_SENSOR_KIND, label: ENV_SENSOR_LABEL },
      },
    },
  ],
}

/** The demo product's web registry. */
export const demoDeviceRegistry: WebRegistry = createWebRegistry(
  zGenericNodeViewModel
)

demoDeviceRegistry.registerPack(environmentWebPack)

/**
 * The demo's device VM union: the environmental-sensor variant plus the terminal
 * generic `'unknown'` variant. Every device the demo fetches validates against it.
 */
export const zDemoDeviceViewModelUnion =
  demoDeviceRegistry.deviceViewModelUnion()

/** One device as the demo knows it: an environmental sensor, or generic. */
export type DemoDeviceViewModel =
  | z.output<typeof zEnvSensorNodeViewModel>
  | z.output<typeof zGenericNodeViewModel>

/**
 * The product label of a registered device kind ("Environmental Sensor"), or
 * null for the generic fallback and any kind the demo does not register.
 */
export function demoDeviceKindLabel(kind: string): string | null {
  return demoDeviceRegistry.deviceKind(kind)?.label ?? null
}

/** What a device the demo has no kind for resolves to. */
const demoUnknownKind = createUnknownDeviceKind({
  vmSchema: zGenericNodeViewModel,
  detailTabs: [],
  overviewView: () => null,
})

/** A device's kind definition, by the `kind` the gateway reports for it. */
function resolveDemoDeviceKind(
  device: DeviceRoleEvidence
): DeviceKindDefinition {
  const kind = device['kind']
  return (
    (typeof kind === 'string'
      ? demoDeviceRegistry.deviceKind(kind)
      : undefined) ?? demoUnknownKind
  )
}

/*
 * Publish the registry to the platform's generic surfaces that resolve kinds
 * without knowing which app composed them: the site map's markers and its
 * device panel. At module evaluation, so importing this module is enough.
 */
installActiveDeviceRegistry({
  resolveDefinition: resolveDemoDeviceKind,
  deviceKind: kind => demoDeviceRegistry.deviceKind(kind),
  deviceKinds: () => demoDeviceRegistry.deviceKinds(),
  viewModelUnion: () => demoDeviceRegistry.deviceViewModelUnion(),
})
