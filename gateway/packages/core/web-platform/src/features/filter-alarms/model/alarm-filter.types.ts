// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * Alarm Filter Configuration
 *
 * Declarative filter configuration for the Alarms page.
 * Used with DataTable's built-in filter system.
 */

import type { FilterConfig } from '@iot/ui/widgets/data-table'
import type { AlarmFilters } from '../../../shared/lib/filters.schema'
import { activeDeviceKind, type DeviceKind } from '@iot/web-platform'
import { registeredAlarmTypes } from '../../../shared/ui/alarm-type-slots'

/**
 * Filter configuration for the Alarms page.
 *
 * Includes:
 * - Text search
 * - Status filter (Active, Acknowledged, RTN)
 * - Type filter (High Temperature, Low Battery, etc.)
 */
export const alarmFilterConfig: FilterConfig<AlarmFilters> = {
  filters: [
    {
      key: 'search',
      type: 'text',
      label: 'Search',
      placeholder: 'Search message, name, ID, or MAC…',
      debounceMs: 300,
      maxLength: 200,
    },
    {
      key: 'status',
      type: 'select',
      label: 'State',
      // Opens on Active: everything that has not returned to normal, which is
      // the same set the sidebar badge and the dashboard tile count. Opening
      // on Unacknowledged would exclude alarms an operator has acknowledged but
      // which are still happening -- so acking a live alarm would hide it from
      // the view its own badge points at.
      defaultValue: 'active',
      options: [
        { value: 'active', label: 'Active' },
        { value: 'all', label: 'All States' },
        { value: 'unacknowledged', label: 'Unacknowledged' },
        { value: 'acknowledged', label: 'Acknowledged' },
        { value: 'rtn', label: 'Returned to Normal' },
      ],
      width: 180,
    },
    {
      key: 'type',
      type: 'select',
      label: 'Type',
      options: [
        { value: '', label: 'All Types' },
        { value: 'high_temperature', label: 'High Temperature' },
        { value: 'sensor_failure', label: 'Sensor Failure' },
        { value: 'safety_switch', label: 'Safety Switch' },
        { value: 'low_battery', label: 'Low Battery' },
        { value: 'offline', label: 'Offline' },
        { value: 'app_failure', label: 'Application Failure' },
        { value: 'app_alarm', label: 'Application Alarm' },
      ],
      width: 200,
    },
  ],
  groups: [
    { id: 'state', label: 'Alarm State', filterKeys: ['status'] },
    { id: 'type', label: 'Alarm Type', filterKeys: ['type'] },
  ],
  // The State and Type selects show what is set, and the footer counts the
  // rows, so the toolbar draws neither a result count nor Clear Filters.
  showResultCount: false,
  showClearFilters: false,
}

/**
 * Display labels for the alarm-type filter options. Kept local to the filter:
 * a kind contributes only the alarm-type VALUES it wants filterable (via its
 * registry `listFilters.alarmTypes`); this map renders them. It is deliberately
 * separate from the alarm entity's badge labels, which are shorter (e.g. the
 * badge says "High Temp" where this filter says "High Temperature").
 */
const ALARM_TYPE_FILTER_LABELS: Record<string, string> = {
  high_temperature: 'High Temperature',
  sensor_failure: 'Sensor Failure',
  safety_switch: 'Safety Switch',
  low_battery: 'Low Battery',
  offline: 'Offline',
  sensor_offline: 'Sensor Offline',
  bus_fault: 'Bus Fault',
  app_failure: 'Application Failure',
  app_alarm: 'Application Alarm',
}

/** The filter's label for a type: the framework's, else the pack's, else the type. */
function alarmTypeFilterLabel(type: string): string {
  const pack = registeredAlarmTypes().get(type)
  return (
    ALARM_TYPE_FILTER_LABELS[type] ?? pack?.filterLabel ?? pack?.label ?? type
  )
}

/** The config with its Type filter offering `options` after "All Types". */
function withTypeOptions(
  options: readonly { value: string; label: string }[]
): FilterConfig<AlarmFilters> {
  return {
    ...alarmFilterConfig,
    filters: alarmFilterConfig.filters.map(f =>
      f.key === 'type'
        ? { ...f, options: [{ value: '', label: 'All Types' }, ...options] }
        : f
    ),
  }
}

/**
 * Build a device-kind-scoped alarm filter config: the base config with the Type
 * filter's options narrowed to the kind's contributed alarm-type set, composed
 * from the registry rather than a hardcoded config per kind.
 */
function alarmConfigForKind(
  alarmTypes: readonly string[]
): FilterConfig<AlarmFilters> {
  return withTypeOptions(
    alarmTypes.map(v => ({ value: v, label: alarmTypeFilterLabel(v) }))
  )
}

/**
 * The unscoped config: the framework's Type options at 10, 20, 30, … and
 * each registered pack type that gives a `filterOrder` at its place among
 * them. A type the framework lists itself keeps its own place. With no pack
 * type to add, the base config itself.
 */
function unscopedAlarmConfig(): FilterConfig<AlarmFilters> {
  const typeFilter = alarmFilterConfig.filters.find(f => f.key === 'type')
  const coreOptions = (
    typeFilter && 'options' in typeFilter ? (typeFilter.options ?? []) : []
  )
    .filter(o => o.value !== '')
    .map(o => ({ value: String(o.value), label: o.label }))
  const listed = new Set(coreOptions.map(o => o.value))
  const packOptions = [...registeredAlarmTypes()].flatMap(([type, p]) =>
    p.filterOrder === undefined || listed.has(type)
      ? []
      : [
          {
            option: { value: type, label: alarmTypeFilterLabel(type) },
            order: p.filterOrder,
          },
        ]
  )
  if (packOptions.length === 0) return alarmFilterConfig
  const ordered = [
    ...coreOptions.map((option, i) => ({ option, order: (i + 1) * 10 })),
    ...packOptions,
  ].sort((a, b) => a.order - b.order)
  return withTypeOptions(ordered.map(o => o.option))
}

/**
 * Returns the alarm filter config appropriate for the given device type. A
 * kind's filterable alarm-type set is composed from its registry
 * `listFilters.alarmTypes` contribution (no per-kind literal branch); kinds
 * with no such set — unknown or unregistered — fall back to the full
 * default config, with the types the composed packs list in it.
 */
export function getAlarmFilterConfig(
  deviceType?: DeviceKind
): FilterConfig<AlarmFilters> {
  const alarmTypes = deviceType
    ? activeDeviceKind(deviceType)?.listFilters.alarmTypes
    : undefined
  return alarmTypes ? alarmConfigForKind(alarmTypes) : unscopedAlarmConfig()
}
