// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * Pure rules of the device Settings tab: which settings it shows, and what the
 * checklist says about service. Nothing here names a feature set or a
 * property: the schema's hints and the checklist decide.
 */
import type {
  AdvancedSchemaResponse,
  AdvancedValuesResponse,
  ChecklistItem,
  FeatureSetSchema,
  NodeChecklistResponse,
  PropertySchema,
} from '../../../shared/api/generated/types.gen'
import { NODE_SET } from '../../../shared/config'

export interface BoxSetting {
  readonly featureSet: string
  readonly property: PropertySchema
  /** The spec marks it as needed before the node is in service. */
  readonly commission: boolean
}

/**
 * The settings to show: every writable property its spec marks `commission`,
 * first, then the other writable properties its spec calls a setting, each
 * group in schema order. The property the in-service item names is left out:
 * only the service switch, through its audited route, changes it.
 */
export function boxSettings(
  schema: AdvancedSchemaResponse,
  inService: ChecklistItem | null = null
): BoxSetting[] {
  const marked: BoxSetting[] = []
  const others: BoxSetting[] = []
  for (const [featureSet, set] of Object.entries(schema.featureSets)) {
    for (const property of set.properties) {
      if (!property.isWritable) continue
      if (
        inService !== null &&
        featureSet === inService.featureSet &&
        property.name === inService.propertyName
      ) {
        continue
      }
      if (property.hints?.commission) {
        marked.push({ featureSet, property, commission: true })
      } else if (property.hints?.kind === 'setting') {
        others.push({ featureSet, property, commission: false })
      }
    }
  }
  return [...marked, ...others]
}

/**
 * The tab's sections. `commission` and `device` share the Device card, the
 * first above the location and the second below it; `thresholds` is the Alarm
 * thresholds card. Each keeps `boxSettings`' order.
 */
export interface SettingsSections {
  readonly commission: readonly BoxSetting[]
  readonly device: readonly BoxSetting[]
  readonly thresholds: readonly BoxSetting[]
}

/**
 * Splits the settings into the tab's cards. A spec has no grouping hint, so
 * the split reads what the spec does say: a setting is an alarm threshold when
 * its feature set has an alarm block and its unit is the unit of a measurement
 * in that set (a band that applies in each threshold's own unit names several,
 * "°C or %RH", and each must be one). Everything else is the device's own.
 */
export function settingsSections(
  schema: AdvancedSchemaResponse,
  inService: ChecklistItem | null = null
): SettingsSections {
  const commission: BoxSetting[] = []
  const device: BoxSetting[] = []
  const thresholds: BoxSetting[] = []
  for (const setting of boxSettings(schema, inService)) {
    const set = schema.featureSets[setting.featureSet]
    if (set && isAlarmThreshold(set, setting.property)) thresholds.push(setting)
    else if (setting.commission) commission.push(setting)
    else device.push(setting)
  }
  return { commission, device, thresholds }
}

/** The units a unit hint names: "°C or %RH" and "°C / %RH" name two. */
export function unitTokens(unit: string | null | undefined): string[] {
  return (unit ?? '')
    .split(/\s+or\s+|\s*\/\s*/)
    .map(token => token.trim())
    .filter(token => token !== '')
}

function isAlarmThreshold(set: FeatureSetSchema, property: PropertySchema): boolean {
  if (!set.hints?.alarms) return false
  const tokens = unitTokens(property.hints?.unit)
  if (tokens.length === 0) return false
  const measured = new Set(
    set.properties
      .filter(p => p.hints?.kind === 'measurement')
      .map(p => p.hints?.unit)
  )
  return tokens.every(token => measured.has(token))
}

/**
 * A threshold that applies to every threshold in its own unit (a hysteresis
 * band): its unit names more than one measurement's.
 */
export function isBand(property: PropertySchema): boolean {
  return unitTokens(property.hints?.unit).length > 1
}

/**
 * A label shortened inside a card whose title already says part of it: the
 * words the title holds (singular or plural) are dropped, so "Alarm
 * hysteresis" under "Alarm thresholds" reads "Hysteresis".
 */
export function labelUnder(label: string, title: string): string {
  const said = new Set(
    title
      .toLowerCase()
      .split(/\s+/)
      .flatMap(word => [word, word.replace(/s$/, '')])
  )
  const kept = label.split(/\s+/).filter(word => !said.has(word.toLowerCase()))
  if (kept.length === 0) return label
  const text = kept.join(' ')
  return text.charAt(0).toUpperCase() + text.slice(1)
}

/** The checklist's item for one setting, if the checklist names it. */
export function settingItem(
  items: readonly ChecklistItem[],
  setting: Pick<BoxSetting, 'featureSet'> & { readonly property: Pick<PropertySchema, 'name'> }
): ChecklistItem | null {
  return (
    items.find(
      item =>
        item.kind === 'setting' &&
        item.featureSet === setting.featureSet &&
        item.propertyName === setting.property.name
    ) ?? null
  )
}

/** The checklist's item of one kind (the name, the in-service switch). */
export function itemOfKind(
  items: readonly ChecklistItem[],
  kind: 'name' | 'in_service'
): ChecklistItem | null {
  return items.find(item => item.kind === kind) ?? null
}

/** The checklist's in-service item; none when the node's kind has no service state. */
export function inServiceItem(
  checklist: NodeChecklistResponse
): ChecklistItem | null {
  return checklist.items.find(item => item.kind === 'in_service') ?? null
}

/** Whether the box can collapse: the checklist alone says the node is commissioned. */
export function isCommissioned(checklist: NodeChecklistResponse): boolean {
  return checklist.complete
}

/**
 * What makes a checklist item done, under its label. A setting's names the
 * value the node reports, so a default the node already holds is not taken
 * for one set here.
 */
export function checklistHint(
  item: Pick<ChecklistItem, 'kind'>,
  reportedText: string | null = null
): string {
  switch (item.kind) {
    case 'name':
      return 'Done once the device has a name of its own.'
    case 'in_service':
      return 'Done once In service is switched on, below.'
    case 'setting':
      return reportedText
        ? `Done once set here and confirmed by the node; the ${reportedText} shown is the node's own.`
        : 'Done once set here and confirmed by the node.'
  }
}

export const ITEM_STATE_LABELS: Record<ChecklistItem['state'], string> = {
  done: 'Done',
  pending: 'Waiting for the node',
  missing: 'To do',
}

export const ITEM_STATE_COLORS: Record<ChecklistItem['state'], string> = {
  done: 'green',
  pending: 'yellow',
  missing: 'gray',
}

/** A latitude and longitude a person typed, or null when either is not a coordinate. */
export function parseLocation(
  lat: string | number,
  lng: string | number
): { lat: number; lng: number } | null {
  const a = typeof lat === 'number' ? lat : Number.parseFloat(lat)
  const b = typeof lng === 'number' ? lng : Number.parseFloat(lng)
  if (!Number.isFinite(a) || !Number.isFinite(b)) return null
  if (a < -90 || a > 90 || b < -180 || b > 180) return null
  return { lat: a, lng: b }
}

export interface LatLng {
  readonly lat: number
  readonly lng: number
}

/**
 * Where the node is, as the location fields start: `saved` is the position
 * the gateway holds for it (the target written to `node.lat`/`node.lon`,
 * which places it on the map), `reported` the one the node says it has.
 *
 * Both are INT32 decimicrodegrees (degrees times 10⁷) on the wire, and both 0
 * is the firmware's "never set", not a place. Degrees are rounded to the six
 * decimals the fields show, so saving an untouched field saves what is shown.
 */
export function nodeLocation(values: AdvancedValuesResponse | undefined): {
  readonly saved: LatLng | null
  readonly reported: LatLng | null
} {
  const nodeValues = values?.values[NODE_SET]
  const pick = (field: 'desired' | 'reported'): LatLng | null => {
    const lat = nodeValues?.lat?.[field]
    const lon = nodeValues?.lon?.[field]
    if (typeof lat !== 'number' || typeof lon !== 'number') return null
    if (lat === 0 && lon === 0) return null
    return { lat: degrees(lat), lng: degrees(lon) }
  }
  return { saved: pick('desired'), reported: pick('reported') }
}

function degrees(decimicrodegrees: number): number {
  return Number((decimicrodegrees / 1e7).toFixed(6))
}
