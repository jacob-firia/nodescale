// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * Device-kind resolution + capability overlays.
 *
 * `resolveDeviceKind` walks the registered definitions by DESCENDING `resolve.priority` and
 * returns the first kind whose `roleFlag` is set on the device, falling back to
 * `'unknown'` — it NEVER blanks. The capability helpers layer standardized
 * behavior (a capability overlay) onto a base kind without a distinct wire
 * kind.
 *
 * Every helper takes a whole device record and projects its `roles` map out
 * through `roleFlagsOf`, so callers pass what they already hold. The map is the
 * open `DeviceRoleFlags` record (see `contract.ts`), which keeps these helpers
 * free of any app's role vocabulary — the role NAMES are the pack's, declared
 * on each kind's `resolve.roleFlag` and each capability's `flag`.
 */
import type { ComponentType } from 'react'
import type { PageHeaderTab } from '@iot/ui/atoms'

import type {
  DeviceKind,
  DeviceKindDefinition,
  DeviceRoleEvidence,
  DeviceRoleFlags,
} from './contract'

type ResolvableDefinition = DeviceKindDefinition & {
  resolve: NonNullable<DeviceKindDefinition['resolve']>
}

/**
 * The role map carried by a device record, as `roles` — the open
 * `Record<roleName, boolean>` the API serves on every device-bearing schema.
 *
 * Callers hold whole device records, not bare flag maps, so every helper below
 * projects the map out through here rather than indexing the record directly.
 * `roles` is core's own vocabulary (`DeviceRoleFlags` in `contract.ts`), not a
 * product's, so naming it here couples core to the contract it defines and to
 * nothing else — the ROLE NAMES inside stay the pack's.
 *
 * A record without `roles` yields an empty map, which resolves to `'unknown'`
 * and activates no capability. That is the same answer a device carrying no
 * role gives, and the right one for a surface holding a partial record.
 *
 * Exported because a pack's own resolver sits on the same seam and receives the
 * same evidence: `installActiveDeviceRegistry`'s `resolveDefinition` is handed
 * whatever record the call site holds, including `{}`. A pack that indexes
 * `evidence.roles` directly instead of projecting through here crashes on that
 * case, so the tolerance lives in one place rather than once per pack.
 */
export function roleFlagsOf(evidence: DeviceRoleEvidence): DeviceRoleFlags {
  const roles = evidence['roles']
  return typeof roles === 'object' && roles !== null
    ? (roles as DeviceRoleFlags)
    : {}
}

/**
 * Resolve a device's kind from its roles. Definitions with a `resolve` rule are
 * considered by descending priority; the first matching `roleFlag` wins. With
 * no match — or an empty registry — the result is `'unknown'`.
 */
export function resolveDeviceKind(
  role: DeviceRoleEvidence,
  definitions: readonly DeviceKindDefinition[]
): DeviceKind {
  const flags = roleFlagsOf(role)
  const ordered = definitions
    .filter((d): d is ResolvableDefinition => d.resolve != null)
    .sort((a, b) => b.resolve.priority - a.resolve.priority)
  for (const def of ordered) {
    if (flags[def.resolve.roleFlag]) return def.kind
  }
  return 'unknown'
}

/**
 * The effective detail tabs for a device: the definition's base `detailTabs`
 * with each active capability's `insertTabs` spliced in right after the first
 * (Overview) tab — the same splice as a hand-built
 * `[...BASE_TABS.slice(0, 1), extra, ...BASE_TABS.slice(1)]`.
 * Capabilities are applied in declaration order so their inserts stack.
 */
export function resolveDetailTabs(
  definition: DeviceKindDefinition,
  role: DeviceRoleEvidence
): readonly PageHeaderTab[] {
  const flags = roleFlagsOf(role)
  let tabs: readonly PageHeaderTab[] = definition.detailTabs
  for (const cap of definition.capabilities ?? []) {
    if (!flags[cap.flag] || !cap.insertTabs?.length) continue
    const [first, ...rest] = tabs
    tabs = first ? [first, ...cap.insertTabs, ...rest] : [...cap.insertTabs]
  }
  return tabs
}

/**
 * The widest `detailTabs` among the registered definitions — most entries wins,
 * ties keep registration order. Empty registry gives an empty list.
 *
 * Device detail needs *a* tab list before the device payload arrives, and the
 * app cannot name a kind to supply it: hard-coding one ("use the pump tabs
 * while loading") asserts that one product kind is a sensible stand-in for every
 * device, which is exactly the coupling the registry exists to remove. "Widest
 * registered" is the kind-agnostic spelling — it reserves the most header width,
 * so the strip settles inward once the real kind resolves rather than jumping
 * outward.
 *
 * Deliberately not load-bearing. While the device query is pending the layout
 * renders a skeleton, not the strip, so the only reader is `activeTab`
 * derivation — and that takes `tabs[0]`, which is Overview for every kind. The
 * requirement is really just "non-empty and plausible".
 */
export function widestDetailTabs(
  definitions: readonly DeviceKindDefinition[]
): readonly PageHeaderTab[] {
  let widest: readonly PageHeaderTab[] = []
  for (const def of definitions) {
    if (def.detailTabs.length > widest.length) widest = def.detailTabs
  }
  return widest
}

/**
 * A device-type badge: the colour + icon + label triple the accessible-badge
 * pattern needs, so no colour or glyph is load-bearing on its own.
 */
export interface DeviceBadge {
  readonly label: string
  readonly icon: ComponentType<{ size?: number }>
  /** Absent when neither the kind nor an active capability names one. */
  readonly color?: string
}

/**
 * The effective type badge for a device: the definition's own colour/icon/label,
 * with each active capability's overrides layered on in declaration order — the
 * same last-active-wins rule `resolveOverviewView` uses, and for the same
 * reason (a more specific capability should win over the base kind).
 *
 * Fields override independently: an overlay that supplies a label and colour
 * but no icon keeps the base kind's glyph.
 *
 * This exists so a generic surface can badge a device's type without a
 * `kind === 'pump' ? 'blue' : …` switch — such a switch would also have to
 * special-case each capability, which is not a kind at all.
 */
export function resolveDeviceBadge(
  definition: DeviceKindDefinition,
  // A whole device record, as every caller holds — `roleFlagsOf` projects the
  // `roles` map out. Requiring a flag `Pick` here would make each badge site
  // project the app's role vocabulary by hand, the coupling the registry removes.
  role: DeviceRoleEvidence
): DeviceBadge {
  const flags = roleFlagsOf(role)
  let label = definition.label
  let icon = definition.icon
  let color = definition.color

  for (const cap of definition.capabilities ?? []) {
    if (!flags[cap.flag]) continue
    label = cap.label ?? label
    icon = cap.icon ?? icon
    color = cap.color ?? color
  }

  return color === undefined ? { label, icon } : { label, icon, color }
}

/**
 * The effective Overview view for a device: the definition's base
 * `overviewView`, overridden by the LAST active capability that supplies one
 * (so a more specific capability wins over the base kind).
 */
export function resolveOverviewView(
  definition: DeviceKindDefinition,
  role: DeviceRoleEvidence
): ComponentType {
  const flags = roleFlagsOf(role)
  let view = definition.overviewView
  for (const cap of definition.capabilities ?? []) {
    if (flags[cap.flag] && cap.overviewView) view = cap.overviewView
  }
  return view
}
