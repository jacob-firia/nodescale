// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * Web device-kind contract — the cross-boundary surface a pack declares to
 * teach a core web app about a device kind. Core owns exactly ONE kind —
 * `'unknown'` — so an app with no packs still parses every device and renders
 * the unknown fallback; the kind axis stays OPEN (`'unknown' | (string & {})`)
 * so packs add kinds without a core edit.
 *
 * Stability discipline:
 *   - ADDITIVE-ONLY. New fields are optional; existing fields never change
 *     shape or become required. Accept loose, return strict.
 *   - PROVISIONAL. This contract carries NO stability guarantee until it has
 *     been proven across several packs. Nothing here is a published API.
 *   - EVERY FIELD HAS A READER. A pack needing behavior the fields do not
 *     model asks for a new field, added here with the code that reads it.
 *
 * This module is the core web-platform package (`@iot/web-platform`). It names
 * NO product kind and imports NOTHING from an app: the app-shaped values a pack
 * feeds through the contract (its role-flag vocabulary, its generated
 * view-model schemas, its full device-detail record) enter behind the seams
 * below (`DeviceRoleFlags`, `vmSchema: ZodTypeAny`, `DeviceDetailRecord`), so
 * the same package serves a product shell and the no-pack demo shell alike.
 */
import type { ComponentType, ReactNode } from 'react'
import type { RouteObject } from 'react-router-dom'
import type { MantineThemeOverride } from '@mantine/core'
import type { ZodTypeAny } from 'zod'
import type { PageHeaderTab } from '@iot/ui/atoms'

import type { PrimaryValueSize } from '../shared/ui/primary-value-cell'
import type { PropertySaveGuard } from '../shared/ui/property-save-guard-slots'

/**
 * The open device-kind axis. The canonical kind identity is the backend wire
 * `kind` discriminant. Core knows exactly one literal — `'unknown'` — and the
 * `(string & {})` arm keeps literal autocompletion while letting packs add
 * their own wire kinds (`'pump'`, `'flow_meter'`, …) with no core edit.
 */
export type DeviceKind = 'unknown' | (string & {})

/** The core-owned kind every app has, packs or not. */
export const UNKNOWN_DEVICE_KIND = 'unknown'

/**
 * A device's role booleans, keyed by the app/pack's own role-flag names. Core
 * keeps this OPEN — the concrete flag vocabulary (`isPump`, `isFlowMeter`,
 * …) is a pack concern — so `resolveDeviceKind` reads whichever boolean flag a
 * definition's `resolve.roleFlag` names without the core package knowing the
 * app's role type. An app's strict role-flag type (a `Pick` of its generated
 * node schema) flows in unchanged.
 */
export type DeviceRoleFlags = Readonly<Record<string, boolean | undefined>>

/**
 * A device as a resolution SITE holds it: the role booleans carried on whatever
 * wider record the surface already has — a list row, a fetched detail, a map
 * entry — rather than a pick of just the flags.
 *
 * Distinct from `DeviceRoleFlags` for a type-level reason. That type is a
 * record of booleans, so an app's flag `Pick` satisfies it but a whole device
 * record does not: `id: string` is not `boolean | undefined`. Every call site
 * that resolves a kind holds the whole record and would otherwise have to
 * project the flags out at each one, duplicating the app's flag vocabulary in
 * generic code — which is the coupling the registry exists to remove. Widening
 * the VALUE type costs nothing here, because the flag names are the app's
 * either way and only the installed resolver reads them.
 */
export type DeviceRoleEvidence = Readonly<Record<string, unknown>>

/**
 * The identity subset of a device's full detail record that a `detailHero`
 * reads. The complete detail shape is app/codegen-specific (the generated
 * `NodeDetail`), so the contract keeps only the fields a hero needs —
 * device id + MAC — and stays free of any app import. An app's full detail type
 * is a superset, so it flows into a hero prop unchanged.
 */
export interface DeviceDetailRecord {
  readonly id: string
  readonly macAddress: string
}

/**
 * How a kind claims a device from its role booleans. `resolveDeviceKind` walks every definition's
 * `resolve` by DESCENDING `priority`; the first whose `roleFlag` is set on the
 * device wins. Definitions without `resolve` are never claimed by role (e.g.
 * the core `'unknown'` fallback, reached only when nothing else matches).
 */
export interface DeviceKindResolve {
  /** A key into the app's `DeviceRoleFlags` — the pack owns the vocabulary. */
  readonly roleFlag: string
  readonly priority: number
}

/** A select-option contributed to the kind/type filter on the list surfaces. */
export interface DeviceKindTypeOption {
  readonly value: string
  readonly label: string
}

/**
 * What a kind contributes to the list surfaces' filters (the assets Type
 * column and the alarm filter). All optional except the type option every
 * kind contributes.
 */
export interface DeviceKindListFilters {
  readonly typeOption: DeviceKindTypeOption
  readonly alarmTypes?: readonly string[]
  /**
   * What an alarm list scoped to this kind shows, in a line under its title
   * ("Pump alarm events"). Without one the list says what an unscoped
   * list says.
   */
  readonly alarmsDescription?: string
}

/**
 * Props a kind's `primaryValueCell` receives for one device-list row. Both
 * payloads arrive as `unknown` and the kind narrows them to its own shapes —
 * the same convention `listStateBadge` uses, and for the same reason: the row
 * summary and the kind view model are APP types (this app's generated
 * `NodeSummary`, its `PumpViewModel`), and naming either here would put
 * an app's wire vocabulary in the contract.
 *
 * Two payloads rather than one because the column reads from two places: a
 * sensor's latest temperature and a flow meter's rate are fields on the row
 * summary, while a pump's speed lives on a view model the list loads
 * separately and which is absent until it arrives.
 */
export interface DeviceKindPrimaryValueCellProps {
  /** The list row's device summary. */
  readonly device: unknown
  /** The row's kind view model, if the list has one for this row. */
  readonly vm: unknown
  /** Row density — `sm` in the data grid, `md` on the mobile card. */
  readonly size: PrimaryValueSize
}

/**
 * Props a kind's `listDetailPanel` receives. `device` is the app's full device
 * detail record, arriving as `unknown` for the kind to narrow — a panel reads
 * far more of it than `DeviceDetailRecord` names, and naming the real shape here
 * would put an app's wire type in the contract.
 */
export interface DeviceKindDetailPanelProps {
  readonly device: unknown
}

/**
 * Props a kind's `summarySection` receives. The twin of
 * `DeviceKindDetailPanelProps`, distinguished by WHICH record it gets: a
 * summary row a list or map already holds, not a detail record someone had to
 * fetch. A surface that never fetches the detail cannot host a
 * `listDetailPanel`, which is why the two are separate slots rather than one
 * with a looser type.
 */
export interface DeviceKindSummarySectionProps {
  readonly node: unknown
}

/**
 * The marker outlines core knows how to draw on a map. Generic geometry
 * vocabulary — core names SHAPES, never the kinds that pick them, which is what
 * lets the site-map renderer stay in `@iot/web-platform` while the choice of
 * outline per device kind lives in a pack.
 */
export type DeviceKindMarkerShape = 'circle' | 'rounded-square' | 'diamond'

/**
 * How a kind draws itself as a map marker. Contributed data rather than a
 * component because the site map renders markers as a raw SVG string handed to
 * a Leaflet `divIcon`, outside React's tree — so a kind supplies geometry the
 * generic renderer composes, not JSX it mounts.
 *
 * `glyphPaths` is raw SVG child markup (`<path …/>` elements) authored against a
 * `0 0 24 24` viewBox, matching the Tabler icon set the rest of the app draws
 * from; the renderer translates and scales it to whatever marker size the
 * current zoom calls for. A kind that omits `mapMarker` draws as a bare
 * `'circle'` with no glyph, which is the correct no-information rendering.
 */
export interface DeviceKindMapMarker {
  readonly shape: DeviceKindMarkerShape
  readonly glyphPaths: string
}

/**
 * Props a kind's `listStateBadge` receives on a device-list row. The badge is a
 * kind-specific state indicator (e.g. a pump's mode/state pill) rendered in a
 * generic list surface where the row would otherwise fall back to the canonical
 * status indicator. The row's view model flows in as `vm: unknown` — the kind's
 * badge narrows it to its own VM type — so the contract names no app VM shape.
 */
export interface DeviceKindListStateBadgeProps {
  readonly vm: unknown
}

/**
 * The commissioning flow a kind contributes — the pack-contributed onboarding
 * wizard for that device kind, mirroring the `overviewView` slot (a component,
 * not data). A generic composition root / router resolves this to mount the
 * right flow for a kind; a no-pack app has no commissioning flow. The flow's
 * kind-specific steps live inside the contributed component, so core never names
 * a concrete commissioning step.
 */
export type DeviceKindCommissioningFlow = ComponentType

/**
 * A capability overlay — standardized behavior a device exposes WITHOUT a
 * distinct wire kind. The canonical case is a device that reports its base
 * kind's feature sets plus one extra set: it stays its base wire kind (say
 * `'pump'`) and layers on an extra tab / overview keyed on its role flag.
 * When the flag is set, `insertTabs` are spliced into the base tab list and
 * `overviewView` (if any) overrides the base overview.
 */
export interface DeviceCapabilityOverlay {
  /** A key into the app's `DeviceRoleFlags` — the pack owns the vocabulary. */
  readonly flag: string
  readonly label?: string
  /**
   * Badge colour + icon overrides for an active capability, so a device that
   * displays AS the capability rather than as its base kind badges that way. The
   * canonical case is a dosing pump: it stays wire kind `'pump'` but shows as
   * "Dosing Pump" with its own colour and glyph. Both optional and
   * independent — an overlay can relabel without restyling.
   */
  readonly color?: string
  readonly icon?: ComponentType<{ size?: number }>
  readonly insertTabs?: readonly PageHeaderTab[]
  readonly overviewView?: ComponentType
}

/**
 * Everything a pack declares about one device kind. The kind's view model is
 * carried at runtime by the loose `vmSchema: ZodTypeAny` (composed into the
 * device VM union — see `vm-union.ts`) and reaches component slots as `unknown`
 * for the kind to narrow, so the definition itself is not generic in it.
 */
/** The fields of an alarm record a kind's `alarmWording` reads. */
export interface DeviceKindAlarm {
  /** The record's message: the data model's label for the alarm. */
  readonly message: string
  /** The alarm's type, such as `high_temperature`. */
  readonly type: string
  /** The gateway's tier for the alarm. */
  readonly severity?: 'critical' | 'warning' | 'info'
}

/** Formatters in the operator's chosen units, for a kind's or a pack's alarm wording. */
export interface DeviceKindAlarmFormat {
  /**
   * A value in the unit given, as a spec gives a unit (`'°C'`, `'%RH'`,
   * `'V'`), the way the console shows it: a value in `'°C'` in the operator's
   * temperature unit ("46.4°F"), a value in any other unit as given
   * ("65.0 %RH"), and a value with no unit as a bare number.
   */
  readonly value: (value: number, unit?: string | null) => string
  /**
   * A difference between two values in the unit given (a rate per minute, a
   * gap between two readings): in `'°C'`, converted to the operator's
   * temperature unit with no offset (2.0 °C is "3.6°F"); in any other unit as
   * given; with no unit, a bare number.
   */
  readonly difference: (value: number, unit?: string | null) => string
}

/** What a kind says about one alarm; an absent field keeps the record's. */
export interface DeviceKindAlarmWording {
  /** The alarm's message, in the kind's words. */
  readonly message?: string
  /** The reading the alarm is about, such as "Air temperature". */
  readonly sensorName?: string
  /** The reading's value now, in `unit`. */
  readonly currentValue?: number
  /**
   * The threshold the alarm crossed, in `unit`, when the record has none: a
   * kind whose limits are device settings knows it from the device rather
   * than from the alarm.
   */
  readonly thresholdValue?: number
  /**
   * The unit `currentValue` and `thresholdValue` are in, as a spec gives it
   * (`'°C'`, `'%RH'`, `'V'`); a value in `'°C'` shows in the operator's
   * temperature unit. Left out, `currentValue` is in the unit of the record's
   * threshold (`thresholdUnit`) and `thresholdValue` shows as a bare number.
   */
  readonly unit?: string
  /**
   * A theme colour name for the alarm's type pill, when the kind tiers the
   * alarm differently from the type's own colour (orange for a type it raises
   * as a warning, say).
   */
  readonly typeColor?: string
}

export interface DeviceKindDefinition {
  /** == the wire `kind` this pack's `vmSchema` carries. */
  readonly kind: DeviceKind
  /** Role-driven claim; omitted for the core `'unknown'` fallback. */
  readonly resolve?: DeviceKindResolve
  readonly featureSets: readonly string[]
  readonly label: string
  readonly icon: ComponentType<{ size?: number }>
  /**
   * The kind's identity colour, as a theme colour name. Completes the
   * colour + icon + label triple the accessible-badge pattern needs: `icon` and
   * `label` were already here, so a generic surface wanting to badge a device's
   * type still had to keep its own `kind → colour` switch. Optional — a kind
   * with no colour badges in the theme default.
   */
  readonly color?: string
  /** Appended to the composed `z.discriminatedUnion`; generic variant stays terminal. */
  readonly vmSchema: ZodTypeAny
  /** The kind's device-detail tabs. */
  readonly detailTabs: readonly PageHeaderTab[]
  /** The kind's Overview tab body. */
  readonly overviewView: ComponentType
  /**
   * The kind's Sensors tab body (optional). Mirrors `overviewView` exactly — no
   * props, the view reads the device off the router outlet context the tab
   * already renders inside.
   *
   * Optional where `overviewView` is required, because a Sensors tab is not
   * something every kind has: the tab renders nothing at all for a kind with no
   * sensor bank to show, which is the behavior the hard-coded version had for
   * every kind but one.
   */
  readonly sensorsView?: ComponentType
  /**
   * Extra cards the kind contributes to the top of the device-detail Config
   * tab, above the generic identity / details / detach / actions cards.
   *
   * A LIST that adds to the generic tab, where `sensorsView` REPLACES a tab
   * body, because the two tabs differ: every device has generic configuration
   * worth showing, so a kind supplements the Config tab rather than owning it,
   * and nothing says a kind gets only one extra card. A kind with none
   * contributes an empty list, which renders exactly the generic tab.
   *
   * Propless, like `overviewView` and `sensorsView`: a card reads the device
   * off the router outlet context the tab already renders inside.
   */
  readonly configCards?: readonly ComponentType[]
  /**
   * Cards about putting the device into service — commissioning, calibration —
   * that the kind contributes to the Config tab's service-state group: after
   * the operator notes, before the generic Detached card.
   *
   * A second list rather than an ordering hint on `configCards` because the
   * two groups answer different questions. `configCards` is "how is this kind
   * configured", read first; these are "is this device ready to run", read
   * beside the Detached switch that takes it out of service again. Propless,
   * like `configCards`.
   */
  readonly configServiceCards?: readonly ComponentType[]
  /** Kind hero slot (a card or banner) on the detail page (optional). */
  readonly detailHero?: ComponentType<{ device: DeviceDetailRecord }>
  readonly listFilters: DeviceKindListFilters
  /**
   * The kind's cell in the device list's metric column, so a generic list
   * surface names no kind's metric. A component rather than a `{select, format}` data
   * triple because a metric can be a unit-preference value whose formatting
   * comes from a render-edge hook, which no pure function can call.
   * Compose core's `PrimaryValueCell` so every kind's cell matches the column.
   */
  readonly primaryValueCell?: ComponentType<DeviceKindPrimaryValueCellProps>
  /**
   * The column header the kind's `primaryValueCell` sits under, and the label
   * the device card shows above the same value ("Speed", "Temp", "Flow").
   *
   * Beside the cell because it names the same metric, so the header cannot go
   * stale against the cell the kind contributes, and core names no product
   * metric.
   */
  readonly primaryValueLabel?: string
  /**
   * The kind's section of a device-list side sheet — the compact read-only
   * summary a list surface shows without navigating to the detail page.
   * Distinct from `detailHero`, which is the banner ABOVE the detail page's own
   * tabs; a kind can want one, both, or neither.
   */
  readonly listDetailPanel?: ComponentType<DeviceKindDetailPanelProps>
  /**
   * The kind's section of a panel that only has a summary row — the site map's
   * device popover. Smaller than `listDetailPanel` by necessity: it can show
   * only what the list payload already carries.
   */
  readonly summarySection?: ComponentType<DeviceKindSummarySectionProps>
  /**
   * How the kind draws on a map, read by the generic site-map marker
   * renderer. Optional: a kind with no marker draws as a
   * bare circle, which is also what an unresolved device gets.
   */
  readonly mapMarker?: DeviceKindMapMarker
  /**
   * Kind-specific state badge for a device-list row (e.g. a pump's mode
   * pill), drawn by the generic list surface. The row VM flows in as `vm`.
   */
  readonly listStateBadge?: ComponentType<DeviceKindListStateBadgeProps>
  /**
   * The kind's pack-contributed commissioning flow (mirrors `overviewView`) —
   * its kind-specific wizard steps live inside the contributed component, so a
   * generic composition root can mount the flow without core naming a step.
   */
  readonly commissioning?: DeviceKindCommissioningFlow
  /**
   * The kind's words for one of its devices' alarms, where the alarm record
   * carries only the data model's generic label. An alarm list asks it for
   * each row whose device is of this kind, with that device's view model, and
   * shows what it returns in place of the record's message and sensor, and as
   * the alarm's value now. Optional: a kind without it shows the
   * record as it is, and so does any field it leaves out.
   */
  readonly alarmWording?: (
    alarm: DeviceKindAlarm,
    device: unknown,
    format: DeviceKindAlarmFormat
  ) => DeviceKindAlarmWording | undefined
  /** Capability overlays — kinds WITHOUT their own wire kind. */
  readonly capabilities?: readonly DeviceCapabilityOverlay[]
}

/** One radio on the gateway and the protocol it runs, as `GET /gateway/meshes` reports it. */
export interface NavRadio {
  /** The radio, by band (`'subghz'`, `'2p4ghz'`). */
  readonly radio: string
  /** What it runs; `'off'` for a radio that runs nothing. */
  readonly protocol: string
}

/**
 * The gateway state a nav item's `visibleWhen` reads. Framework-owned and
 * small on purpose: a field joins it when a module's predicate needs it.
 */
export interface NavContext {
  /**
   * Every radio the gateway has. Empty until the mesh configuration loads,
   * and in an app that mounts no `MeshConfigApiProvider`.
   */
  readonly radios: readonly NavRadio[]
  /** Whether the signed-in user is an administrator. */
  readonly isAdmin: boolean
}

/**
 * One item in a nav section.
 *
 * An item whose `path` the app's own rail already shows decorates that entry
 * (its `badge`) and adds no link. Any other item is a module page: both
 * gateway web apps draw it in their rail after their own entries, while its
 * `visibleWhen` holds, and the pack mounts its page through `WebPack.routes`.
 */
export interface NavSectionItem {
  readonly path: string
  readonly label: string
  /** The rail icon; a generic one stands in when it is left out. */
  readonly icon?: ComponentType<{ size?: number }>
  /** Optional live badge slot (e.g. an active-alarm count). */
  readonly badge?: ComponentType
  /** Shown only in a development build. */
  readonly devOnly?: boolean
  /** Shown only while this holds for the gateway; always shown when left out. */
  readonly visibleWhen?: (context: NavContext) => boolean
}

/**
 * A pack-contributed nav section: a group of module pages in the rail.
 *
 * A rail that groups its own entries under headings heads the
 * section with its `label`, as a divider; a rail with no headings lists the
 * items alone.
 *
 * `group` names one of the rail's own groups rather than creating one, as
 * `SettingsSection.group` does on the settings page: a rail that has that group
 * lists the section's items at its head, before the group's own entries, under
 * the group's heading. A rail without the group, or a section with none, lists
 * the section after its own entries.
 */
export interface NavSection {
  readonly id: string
  readonly label?: string
  /** The rail group the items join. */
  readonly group?: string
  readonly items: readonly NavSectionItem[]
  /** Lower sorts earlier; ties keep registration order. */
  readonly order?: number
}

/**
 * A pack-contributed settings section.
 *
 * `group` names an existing group heading on the settings page rather than
 * creating one: a pack adds a section to "Infrastructure", it does not invent a
 * new part of the page. An unknown group, or none, appends the section
 * ungrouped after the core sections.
 */
/**
 * A settings-nav icon — the Tabler call signature the settings layout accepts.
 *
 * Spelled out here rather than imported: `@iot/ui` keeps its equivalent type
 * module-local, and the wider `ComponentType<{ size?: number }>` used elsewhere
 * in this contract admits class components the layout rejects.
 */
export type SettingsSectionIcon = (props: {
  size?: number | string
  stroke?: number
  className?: string
}) => ReactNode

export interface SettingsSection {
  readonly id: string
  readonly label: string
  /** Required — the settings layout renders an icon for every section. */
  readonly icon: SettingsSectionIcon
  readonly component: ComponentType
  /**
   * The settings page group the section joins, after the page's own
   * sections: `'Site'`, `'Mesh'` or `'System'` on the platform console's
   * page (another console names its own groups), where a section with no
   * group follows the groups. A group the page does not have is not drawn.
   */
  readonly group?: string
  /** Lower sorts earlier; ties keep registration order. */
  readonly order?: number
}

/**
 * A pack-contributed dashboard tile (provisional).
 *
 * `region` names one of the dashboard's existing grids rather than creating
 * one — the same discipline as `SettingsSection.group`. A tile with an unknown
 * region, or none, is not rendered by a dashboard that does not offer it.
 * Both consoles offer `kpi`, `context` and `detail`; the platform's console
 * also offers `applications`, its dashboard's Applications tab, and draws
 * each tile inside a Suspense boundary, so a tile there may be lazy.
 */
export interface DashboardTile {
  readonly id: string
  readonly component: ComponentType
  /** Which grid on the composing dashboard this tile joins. */
  readonly region?: string
  /** Lower sorts earlier; ties keep registration order. */
  readonly order?: number
  /** Grid span hint for the composing dashboard. */
  readonly span?: number
}

/**
 * An alarm-type pill's icon — the Tabler call signature the pill renders.
 */
export type AlarmTypeIcon = ComponentType<{
  size?: number
  'aria-hidden'?: boolean | 'true' | 'false'
}>

/**
 * How one of a pack's alarm types reads in the console: its pill, its entry
 * in the alarm Type filter, and what clears it.
 *
 * The framework draws its own types itself, and a type it draws keeps its
 * own look whatever a pack says. A type that neither the framework nor a
 * pack describes reads as its own words (`door_ajar` is "Door Ajar") on a
 * grey pill, with no recovery hint.
 */
export interface AlarmTypePresentation {
  /** The type pill's label ("Pump Stall"). */
  readonly label: string
  /** The Type filter's label, which may be longer; the pill's when left out. */
  readonly filterLabel?: string
  /** A theme colour name for the pill. */
  readonly color: string
  /** The pill's icon; a generic one when left out. */
  readonly icon?: AlarmTypeIcon
  /**
   * What clears it, for the alarm card's hint: a physical fix (`'service'`)
   * or the condition passing (`'self-clearing'`). No hint when left out.
   */
  readonly recovery?: 'service' | 'self-clearing'
  /**
   * Where the alarm page's unscoped Type filter lists the type; lower sorts
   * earlier, ties keep registration order. The framework's own options sit
   * at 10, 20, 30, … in this order: High Temperature, Sensor Failure, Safety
   * Switch, Low Battery, Offline, Application Failure, Application Alarm.
   * Left out, the type is offered only where a kind's `listFilters` names it.
   */
  readonly filterOrder?: number
}

/**
 * An alarm's detail as a pack's `alarmDetail` contribution reads it: the
 * framework's fields it is likely to need, and every field the gateway sent,
 * which the pack narrows itself. A pack whose alarm threshold source records
 * fields of its own on an alarm finds them here.
 */
export interface AlarmDetailRecord {
  readonly [field: string]: unknown
  readonly alarmId: number
  readonly message: string
  readonly active: boolean
  readonly causality?: string | null
  /** The sensor channel the alarm is measured on. */
  readonly sensorId?: number | null
  readonly sensorName?: string | null
  /** The level the alarm trips at. */
  readonly threshold?: number | null
  /** The unit of the alarm's threshold and values (`'°C'`, `'%RH'`), or none. */
  readonly thresholdUnit?: string | null
}

/** One labelled line of an alarm's detail. */
export interface AlarmDetailRow {
  readonly label: string
  readonly value: string
}

/**
 * What a pack adds to an alarm's detail, for alarms whose threshold means
 * more than one reading against a trip and a return level. Every part is
 * optional, and each one answers `undefined` (or no rows) for an alarm it has
 * nothing to say about, which then reads generically.
 */
export interface AlarmDetailContribution {
  /**
   * Cards shown under the alarm's condition. Each renders nothing for an
   * alarm it does not explain. Lazy, like every component slot, so composing
   * the pack costs no card code.
   */
  readonly cards?: readonly ComponentType<{ alarm: AlarmDetailRecord }>[]
  /** How the alarm's sensors read ("Inlet vs Outlet"), where its sensor name would. */
  readonly sensorDisplay?: (alarm: AlarmDetailRecord) => string | undefined
  /** The alarm's condition in a sentence, in place of the generic one. */
  readonly describe?: (
    alarm: AlarmDetailRecord,
    format: DeviceKindAlarmFormat
  ) => string | undefined
  /** Rows shown under the alarm's sensor. */
  readonly identityRows?: (alarm: AlarmDetailRecord) => readonly AlarmDetailRow[]
  /** Rows shown after the alarm's trip and return levels. */
  readonly thresholdRows?: (
    alarm: AlarmDetailRecord,
    format: DeviceKindAlarmFormat
  ) => readonly AlarmDetailRow[]
  /**
   * The alarm's value now, in the unit of its threshold (`thresholdUnit`),
   * where the console shows it.
   */
  readonly liveValue?: (alarm: AlarmDetailRecord) => number | null | undefined
  /**
   * The label of the alarm's value now in its detail ("Current Temp"), in
   * place of the generic "Current Value".
   */
  readonly liveValueLabel?: (alarm: AlarmDetailRecord) => string | undefined
  /**
   * True when the alarm's threshold, return level and values are differences
   * between two readings (a differential rule's gap) rather than readings: a
   * temperature difference then shows with no offset (10 °C is 18 °F, not 50 °F).
   */
  readonly valuesAreDifferences?: (alarm: AlarmDetailRecord) => boolean | undefined
}

/**
 * A condition a pack's device is in that its list card calls out beside its
 * alarms: a red line with an icon, only while the condition holds.
 */
export interface DeviceCardFlag {
  /** The line's words ("Valve open"). */
  readonly label: string
  /** Drawn beside the words, which name the condition; it is hidden from a screen reader. */
  readonly icon: ComponentType<{
    size?: number
    color?: string
    'aria-hidden'?: 'true'
  }>
}

/**
 * A node's row as the device list holds it: the framework's summary fields
 * and every field the gateway sent, which the pack narrows itself.
 */
export interface DeviceCardRecord {
  readonly [field: string]: unknown
}

/**
 * How the console draws one asset tag type a pack declares: its name on a
 * badge, in the map's legend and in a tag's tooltip, and the hex colour of
 * its badge and map marker.
 */
export interface AssetTagTypePresentation {
  /** The type's name on screen ("Inspection"). */
  readonly label: string
  /** A hex colour (`'#c8508f'`), drawn as a fill and a stroke. */
  readonly color: string
}

/**
 * A composable web pack — the unit an app's composition root registers. Every
 * contribution is optional so a pack can add only what it needs, and a no-pack
 * app (the demo shell) is simply an empty registry.
 */
export interface WebPack {
  readonly id: string
  readonly deviceKinds?: readonly DeviceKindDefinition[]
  /**
   * The pack's pages. Each app mounts them inside its signed-in layout, after
   * its own routes and before its catch-all (`getModuleRoutes`). Lazy route
   * objects keep a page's code out of the boot bundle.
   */
  readonly routes?: readonly RouteObject[]
  readonly navSections?: readonly NavSection[]
  /**
   * Fleet-derived query roots the pack owns, refreshed with core's own after
   * every write and every device confirmation of one.
   *
   * Core keeps the roots every product has; a pack's aggregate surfaces --
   * a pump mode chart, a flow total -- are invisible from here, and a root
   * left unregistered waits out its own poll clock while the rows beside it
   * already show the write. Contributing the root is what keeps one screen
   * from disagreeing with itself.
   */
  readonly aggregateRoots?: readonly (readonly unknown[])[]
  /**
   * Roots of the pack's reads of one device's current state, refreshed with
   * core's own device reads at the same moments.
   *
   * A root rather than a per-device key: a write's variables have no common
   * shape to read the device from, and only mounted queries refetch, which in
   * practice is the device page the operator wrote from.
   */
  readonly deviceStateRoots?: readonly (readonly unknown[])[]
  /**
   * Anything else the pack's reads show that a write changes as it is
   * accepted, refreshed after every write (not on a device's confirmation).
   */
  readonly postWriteRoots?: readonly (readonly unknown[])[]
  /**
   * Read-only annotations for the generic device Properties tab, keyed by the
   * feature-set name they annotate (`'node'`, …).
   *
   * Keyed by FEATURE SET rather than device kind because that is the axis the
   * annotation actually varies on: a fleet-wide broadcast value is the same
   * whichever kind is displaying the `node` set, and every kind that has the
   * set wants it. A `DeviceKindDefinition` slot would make each kind restate
   * the same entry.
   *
   * Propless: an annotation fetches whatever it displays, which is what keeps
   * the pack's endpoints out of the generic tab's data layer.
   */
  readonly propertyAnnotations?: Record<string, ComponentType>
  /**
   * Save guards for the generic device Properties tab, keyed by the
   * feature-set name they guard. Each is a hook the row calls with its
   * node, property and reported value; a non-null answer is a wrapper the
   * row routes its save through instead of writing directly. The platform's
   * console asks it on its Settings tab too, which saves the same properties.
   *
   * For a property whose write the pack knows needs a question first — a
   * confirmation, a warning about a flow in progress — without the generic
   * tab naming that flow.
   */
  readonly propertySaveGuards?: Record<string, PropertySaveGuard>
  /**
   * Facts the pack adds to the Identity card on every device's Config tab,
   * under the device's name and type, in this order; the platform's console
   * draws them under the name on its Settings tab's Device card.
   *
   * For something the pack knows about any device it serves, such as a
   * profile the device has been given, that the generic card cannot name.
   * Propless, like a kind's `configCards`: a fact reads the device off the
   * router outlet context (`{ device }`: the platform console's device view
   * model, or the device record of the console that hosts it) and fetches
   * whatever it displays.
   */
  readonly deviceIdentityFacts?: readonly ComponentType[]
  /**
   * The name of a numbered sensor channel on the boards the pack's devices
   * carry (`'A1'` for channel 0, say), or `undefined` for a channel the pack
   * does not name.
   *
   * A generic alarm row names the channel an alarm is on. It reads the name
   * off the device's own sensor list when its caller has one, then from
   * here, and shows `CH<n>` when no pack names the channel.
   */
  readonly sensorChannelLabel?: (channelId: number) => string | undefined
  /**
   * How the console draws the alarm types the pack's devices raise, by the
   * type's wire name. Alarm types are an open vocabulary: the gateway learns
   * a pack's types from the pack, and so does the console.
   */
  readonly alarmTypes?: Readonly<Record<string, AlarmTypePresentation>>
  /**
   * What the pack adds to an alarm's detail: cards, rows and wording for the
   * fields its alarm threshold source gives its alarms, and the alarm's value
   * now. Without it an alarm's detail reads generically.
   */
  readonly alarmDetail?: AlarmDetailContribution
  /**
   * The conditions the pack's devices are in that their list card calls out
   * beside their alarms, read off the device's row: none for a device the pack
   * has nothing to say about. Without it a card's footer holds its alarms only.
   */
  readonly deviceCardFlags?: (device: DeviceCardRecord) => readonly DeviceCardFlag[]
  /**
   * How the console draws the asset tag types the pack declares to the
   * gateway, by the type's wire name. The types are the pack's, so the
   * console learns their names and colours from it; a type no pack describes
   * is drawn in a neutral colour under its own words.
   */
  readonly assetTagTypes?: Readonly<Record<string, AssetTagTypePresentation>>
  readonly dashboardTiles?: readonly DashboardTile[]
  /** Settings-page sections the pack owns (e.g. pump installation defaults). */
  readonly settingsSections?: readonly SettingsSection[]
  /** Opt-in theme extension (e.g. a pack's own colour palette). */
  readonly theme?: MantineThemeOverride
}
