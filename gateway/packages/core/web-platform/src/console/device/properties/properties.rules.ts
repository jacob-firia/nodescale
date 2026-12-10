// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * Pure rules for the device's Properties tab, on the core web platform's
 * generated types. Everything the rows decide (how a value reads,
 * whether it can be edited now, what an edit sends, what the answer means)
 * lives here so the components only render and the rules are unit-testable
 * in the node tier.
 */
import type {
  FeatureSetOrigin,
  FeatureSetSchema,
  PropAccessEnum,
  PropertyHints,
  PropertySchema,
  PropTypeEnum,
  SetPropertyResponse,
} from '../../../shared/api/generated/types.gen'
import { NODE_SET } from '../../../shared/config'

/**
 * A property value for display, or null when there is no value to show (the
 * row draws the one dimmed dash for it).
 *
 * - null / undefined: no value
 * - an unsigned value at its type's all-ones (255 for a uint8, 65535 for a
 *   uint16, ...) when the application's range stops below it: no value, since
 *   that is how firmware reports "not known" (a battery charge of 255 before
 *   the device has measured it)
 * - array: its elements with null / undefined dropped (sparse arrays arrive
 *   padded to their canonical length with null in unused slots), listed with
 *   commas: text elements (the asset tags' MAC addresses, which the gateway
 *   formats) as they are, numbers as they are (to the hints' decimals when
 *   they give them) with the hints' unit once at the end, anything else as
 *   JSON; an array with nothing in it is no value
 * - an empty byte string (a snapshot the node has not taken yet): no value
 * - a value the application's hints name (`enum`): that label
 * - bool: `true` / `false`
 * - text: the string; an empty one reads `""` so it is not mistaken for a
 *   blank cell (a node running no application reports `app.cur` = "")
 * - a number: to the hints' `decimals` when they give them, else a float to 2
 *   decimal places; then the hints' `unit`, when they give one
 * - anything else: `String(value)`
 *
 * Hints come from the application bundle the node runs (`spec.cbor`) or the
 * set's spec file; a set with none reads without them.
 */
export function formatValue(
  value: unknown,
  type: PropTypeEnum,
  hints?: PropertyHints | null
): string | null {
  if (value === null || value === undefined) return null
  if (isUnknownSentinel(value, type, hints)) return null
  if (Array.isArray(value)) {
    const items = value.filter(v => v !== null && v !== undefined)
    if (items.length === 0) return null
    if (items.every(v => typeof v === 'string')) return items.join(', ')
    if (items.every(v => typeof v === 'number')) {
      const list = items
        .map(v =>
          hints?.decimals !== null && hints?.decimals !== undefined
            ? v.toFixed(hints.decimals)
            : String(v)
        )
        .join(', ')
      return hints?.unit ? `${list} ${hints.unit}` : list
    }
    return JSON.stringify(items)
  }
  if (type === 'byte_string' && value === '') return null
  if (
    hints?.enum &&
    (typeof value === 'number' || typeof value === 'boolean')
  ) {
    const label = hints.enum[String(Number(value))]
    if (label !== undefined) return label
  }
  if (type === 'bool') return value ? 'true' : 'false'
  if (type === 'text' && value === '') return '""'
  if (typeof value !== 'number') return String(value)
  const text = numberText(value, type, hints)
  return hints?.unit ? `${text} ${hints.unit}` : text
}

/** A number to the hints' decimals, else a float to 2 places, else as it is. */
function numberText(
  value: number,
  type: PropTypeEnum,
  hints?: PropertyHints | null
): string {
  if (hints?.decimals !== null && hints?.decimals !== undefined) {
    return value.toFixed(hints.decimals)
  }
  return type === 'float' ? value.toFixed(2) : String(value)
}

const ALL_ONES: Partial<Record<PropTypeEnum, number>> = {
  uint8: 0xff,
  uint16: 0xffff,
  uint32: 0xffffffff,
}

function isUnknownSentinel(
  value: unknown,
  type: PropTypeEnum,
  hints?: PropertyHints | null
): boolean {
  const ones = ALL_ONES[type]
  const max = hints?.max
  return (
    ones !== undefined &&
    value === ones &&
    max !== null &&
    max !== undefined &&
    max < ones &&
    hints?.enum?.[String(ones)] === undefined
  )
}

/**
 * A value the platform's own feature sets carry in a wire unit no hint can
 * describe, written the way the rest of the console writes it: the node's
 * latitude and longitude (degrees x 1e7) in degrees to six places, as the
 * Overview shows them.
 */
export function formatPropertyValue(
  value: unknown,
  featureSet: string,
  property: Pick<PropertySchema, 'name' | 'propType' | 'hints'>
): string | null {
  const key = `${featureSet}.${property.name}`
  if (
    (key === `${NODE_SET}.lat` || key === `${NODE_SET}.lon`) &&
    typeof value === 'number'
  ) {
    return `${(value / 1e7).toFixed(6)}°`
  }
  return formatValue(value, property.propType, property.hints)
}

/** What a person calls the property: the application's label, else its name. */
export function propertyLabel(property: {
  readonly name: string
  readonly hints: PropertyHints | null
}): string {
  return property.hints?.label || property.name
}

/** What a person calls the set: the application's label, else its name. */
export function featureSetLabel(
  featureSet: Pick<FeatureSetSchema, 'name' | 'hints'>
): string {
  return featureSet.hints?.label || featureSet.name
}

/**
 * Where a learned set comes from, for its header (`envsensor 0.2.0`), or null
 * for a set the gateway compiles in.
 */
export function originLabel(origin: FeatureSetOrigin): string | null {
  if (origin.kind !== 'learned') return null
  return (
    [origin.app, origin.version].filter(Boolean).join(' ') || 'an application'
  )
}

export interface PropertyAccess {
  readonly isReadable: boolean
  readonly isWritable: boolean
  /** `_nv`: survives power loss, so a write can queue while the node is offline. */
  readonly isPersistent: boolean
  /** `_vol`: read on demand only; the firmware does not report it by itself. */
  readonly isVolatile: boolean
}

/** The access bits the backend's access enum spells out in its name. */
export function derivePropertyAccess(access: PropAccessEnum): PropertyAccess {
  return {
    isReadable: access.includes('read'),
    isWritable: access.includes('write'),
    isPersistent: access.endsWith('_nv'),
    isVolatile: access.endsWith('_vol'),
  }
}

/**
 * Whether editing is off because the device is offline. A persistent (`_nv`)
 * property stays editable: its write queues and lands on reconnect. Anything
 * else would be dropped by a node that does not keep it, so it is not offered.
 */
export function isWriteDisabledOffline(
  access: PropAccessEnum,
  isOnline: boolean
): boolean {
  return !isOnline && !derivePropertyAccess(access).isPersistent
}

/** Why a property's edit control is off, or null when it is on. */
export function editDisabledReason(
  property: { readonly isWritable: boolean; readonly access: PropAccessEnum },
  isOnline: boolean
): string | null {
  if (!property.isWritable) return 'Read-only property, editing unavailable'
  if (isWriteDisabledOffline(property.access, isOnline)) {
    return 'Device offline, editing unavailable'
  }
  return null
}

/** The caveat on an edit that is allowed but will not land straight away. */
export function editQueuedReason(
  access: PropAccessEnum,
  isOnline: boolean
): string | null {
  return !isOnline && derivePropertyAccess(access).isPersistent
    ? 'Device offline, change will apply on reconnect'
    : null
}

/**
 * The feature sets whose properties match a search, each cut down to the
 * matching properties; a set with none drops out. Case-insensitive on the
 * property's name, description and label. A blank search keeps everything.
 */
export function filterFeatureSets(
  featureSets: readonly FeatureSetSchema[],
  search: string
): FeatureSetSchema[] {
  const q = search.trim().toLowerCase()
  if (!q) return [...featureSets]
  return featureSets
    .map(fs => ({
      ...fs,
      properties: fs.properties.filter(
        p =>
          p.name.toLowerCase().includes(q) ||
          p.description.toLowerCase().includes(q) ||
          (p.hints?.label ?? '').toLowerCase().includes(q)
      ),
    }))
    .filter(fs => fs.properties.length > 0)
}

export interface FeatureSetCounts {
  readonly propertyCount: number
  readonly writableCount: number
}

export function toFeatureSetCounts(
  properties: ReadonlyArray<{ readonly isWritable: boolean }>
): FeatureSetCounts {
  return {
    propertyCount: properties.length,
    writableCount: properties.filter(p => p.isWritable).length,
  }
}

/**
 * Whether the values name a feature set the cached schema does not have. A
 * profile switch on the node adds feature sets; the 5 s values poll sees them
 * first, and the schema (cached for minutes) has to be fetched again to show
 * them. Only additions count: a set missing from one values poll is a
 * transient dropout, and refetching the schema for it would be noise.
 */
export function hasSchemaDrift(
  schemaSets: readonly string[],
  valueSets: readonly string[]
): boolean {
  const known = new Set(schemaSets)
  return valueSets.some(name => !known.has(name))
}

export type EditValue = string | number | boolean

/**
 * What an edit starts from: the reported value, else the target, else zero
 * (an empty string for text).
 */
export function toEditInitialValue(
  value:
    | { readonly reported?: unknown; readonly desired?: unknown }
    | undefined,
  type: PropTypeEnum
): EditValue {
  const raw = value?.reported ?? value?.desired ?? ''
  if (type === 'bool') return Boolean(raw)
  if (type === 'text') return typeof raw === 'string' ? raw : String(raw)
  return typeof raw === 'number' ? raw : Number(raw) || 0
}

/**
 * What an edit sends: a bool or a number (an empty number input is zero), or
 * for a text property the string as typed, empty included.
 */
export function normalizeEditValue(
  value: EditValue,
  type?: PropTypeEnum
): number | boolean | string {
  if (type === 'text') return String(value)
  if (typeof value === 'boolean' || typeof value === 'number') return value
  return Number(value) || 0
}

/**
 * Decimal places the number input allows for a property type, or the
 * application's `decimals` hint when it gives one.
 */
export function editDecimals(
  type: PropTypeEnum,
  hints?: PropertyHints | null
): number {
  if (hints?.decimals !== null && hints?.decimals !== undefined) {
    return hints.decimals
  }
  return type === 'float' || type === 'float_array' ? 2 : 0
}

/**
 * The number input's bounds: the application's `min` and `max` hints when it
 * gives them, and never below zero for an unsigned type.
 */
export function numberBounds(property: {
  readonly propType: PropTypeEnum
  readonly hints: PropertyHints | null
}): { min?: number; max?: number } {
  const bounds: { min?: number; max?: number } = {}
  const unsigned = property.propType.startsWith('uint')
  const min = property.hints?.min
  if (min !== null && min !== undefined)
    bounds.min = unsigned ? Math.max(0, min) : min
  else if (unsigned) bounds.min = 0
  const max = property.hints?.max
  if (max !== null && max !== undefined) bounds.max = max
  return bounds
}

export type SetPropertyOutcome =
  | { readonly ok: true; readonly message: string }
  | { readonly ok: false; readonly message: string }

/**
 * What a write's answer means. The gateway answers 200 with a status; only
 * `queued` means it took the write. Everything else (`failed`, `invalid`,
 * `error`, a status it adds later) is a refusal the operator needs to see.
 *
 * Accepted is not landed. On a persistent property the gateway has taken a
 * target the node applies on a later poll, and the row's Target column is
 * what reports the landing, so the confirmation says "target set".
 */
export function toSetPropertyOutcome(
  response: Pick<SetPropertyResponse, 'status' | 'message'>,
  propertyName: string,
  access: PropAccessEnum
): SetPropertyOutcome {
  if (response.status !== 'queued') {
    return {
      ok: false,
      message: response.message || `Failed to set ${propertyName}`,
    }
  }
  return {
    ok: true,
    message: derivePropertyAccess(access).isPersistent
      ? `Target set for ${propertyName}`
      : `Sent ${propertyName} to the device`,
  }
}
