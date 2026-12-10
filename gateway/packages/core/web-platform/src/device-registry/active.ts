// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * The app's composed device registry, as seen from generic code.
 *
 * `createWebRegistry` is deliberately app-shaped — it is seeded with an app's
 * generic view-model schema, and the display-kind → wire-kind mapping in front
 * of it is the app's too — so the composed instance cannot live here. But
 * generic surfaces need to resolve a device's kind: a list row that renders
 * whatever metric the kind contributes, a side sheet that hosts the kind's
 * panel, a map popup that hosts its summary. Without a seam, every one of those
 * has to import the app that composed the registry, which pins otherwise
 * generic widgets to a single shell and blocks them from ever moving into a
 * package.
 *
 * So the app INSTALLS its registry here once, and generic code reads it back
 * through these accessors. The direction is the same one the registry itself
 * uses — the app supplies the app-shaped values, the library holds the
 * contract — only inverted: there the app hands core a schema, here it hands
 * core a lookup.
 *
 * NOT INSTALLED IS A SUPPORTED STATE. Both accessors return `undefined`, which
 * every call site already handles: a missing slot means "this kind contributes
 * nothing here", and the surface renders its no-slot fallback. That is what
 * makes a generic widget renderable in isolation — a core or pack test can
 * mount one without booting an app shell, and gets the fallback rendering
 * rather than a crash. The cost is that a shell which forgets to install sees
 * degraded content rather than an error, so each shell pins the install with a
 * test.
 *
 * A module-level holder rather than React context, because the consumers are
 * not all components: the alarm filter config is a plain function called during
 * render-prop construction. A context would also force every isolated widget
 * test to mount a provider, which is exactly the setup burden the `undefined`
 * fallback exists to avoid.
 */
import type { ZodTypeAny } from 'zod'

import type {
  DeviceKind,
  DeviceKindDefinition,
  DeviceRoleEvidence,
} from './contract'
import { resolveDeviceBadge } from './resolve'
import { UNKNOWN_DEVICE_LABEL } from './unknown-kind'

/**
 * The lookups a shell exposes to generic code. Both are already methods on the
 * shell's registry wrapper; this interface is the subset generic surfaces use,
 * named separately so core does not depend on `WebRegistry` shape beyond it.
 */
export interface ActiveDeviceRegistry {
  /**
   * The kind DEFINITION for a device, resolved from its role flags. The app
   * owns this mapping because the display-kind axis it resolves through is the
   * app's (a device carrying a capability overlay resolves to its base kind's
   * definition, for instance).
   * Falls back to the app's `'unknown'` definition, so it never returns
   * `undefined` once installed.
   */
  resolveDefinition(device: DeviceRoleEvidence): DeviceKindDefinition
  /** The definition registered under a wire kind, or `undefined` if none. */
  deviceKind(kind: DeviceKind): DeviceKindDefinition | undefined
  /**
   * Every registered kind definition, in registration order.
   *
   * Here so that generic surfaces which must ENUMERATE kinds — a device-type
   * filter dropdown, most of all — can build their options from what is
   * actually registered. Without it, core had to hard-code a list of product
   * device types to offer, which is the exact coupling the registry exists to
   * remove: the options named one product's devices, could not include a kind
   * a new pack contributed, and offered kinds a no-pack shell has none of.
   */
  deviceKinds(): readonly DeviceKindDefinition[]
  /**
   * The composed device view-model union — the registered kinds' schemas with
   * the shell's own generic variant appended terminally.
   *
   * Here for the same reason the two lookups are: the device-VM list fetch is
   * generic (one endpoint, one cache), but the schema it
   * validates against is entirely composed from app-shaped parts. Without this,
   * core's fetch has to import the pack schemas by name, which is exactly the
   * coupling the registry exists to remove.
   */
  viewModelUnion(): ZodTypeAny
}

let active: ActiveDeviceRegistry | undefined

/**
 * Install the shell's composed registry. Called once, at module evaluation of
 * the shell's registry module, so that importing that module is enough — no
 * boot-order assumption for consumers, and a widget test that pulls the shell's
 * registry in transitively gets a populated one.
 *
 * Last call wins. A shell installs exactly once; tests that need a different
 * composition install their own and restore afterwards.
 */
export function installActiveDeviceRegistry(
  registry: ActiveDeviceRegistry
): void {
  active = registry
}

/** Uninstall, returning to the not-installed state. For test teardown. */
export function resetActiveDeviceRegistry(): void {
  active = undefined
}

/**
 * The kind definition for a device, or `undefined` when no shell has installed
 * a registry. Call sites reach straight through for a slot
 * (`resolveDeviceKindDefinition(device)?.listDetailPanel`) and render their
 * no-slot fallback when it is absent.
 */
export function resolveDeviceKindDefinition(
  device: DeviceRoleEvidence
): DeviceKindDefinition | undefined {
  return active?.resolveDefinition(device)
}

/**
 * Every registered kind definition, or an empty list when no shell has
 * installed a registry. Empty is the honest answer for both cases a caller
 * cares about — no registry and no packs — and both mean "offer no kinds".
 */
export function activeDeviceKinds(): readonly DeviceKindDefinition[] {
  return active?.deviceKinds() ?? []
}

/**
 * The definition registered under a wire kind, or `undefined` when absent or
 * when no shell has installed a registry.
 */
export function activeDeviceKind(
  kind: DeviceKind
): DeviceKindDefinition | undefined {
  return active?.deviceKind(kind)
}

/**
 * The composed device VM union, or `undefined` when no shell has installed a
 * registry. The device-VM fetch falls back to a shape that validates only the
 * two fields generic code itself reads — see `useDeviceViewModels`.
 */
export function activeDeviceViewModelUnion(): ZodTypeAny | undefined {
  return active?.viewModelUnion()
}

/**
 * A device's type label — "Pump", "Flow Meter", "Sensor" — from the registry
 * rather than from a table core keeps.
 *
 * Every one of those strings is a product's word for a product's device, so
 * core owning a `kind → label` map would mean core owning product vocabulary;
 * the kinds already declare their own `label`, and a capability overlay
 * already declares the label it displays under instead, so such a map would be
 * a second copy that could only drift. `resolveDeviceBadge` applies the
 * overlay, which is how a device with an active capability reads under that
 * capability's label rather than under the base wire kind it resolves to.
 *
 * Returns `UNKNOWN_DEVICE_LABEL` when no shell has installed a registry, which
 * is the same thing an unrecognised device shows — a surface with no registry
 * behind it has no information about the device, not different information.
 */
export function resolveDeviceTypeLabel(device: DeviceRoleEvidence): string {
  const definition = active?.resolveDefinition(device)
  return definition
    ? resolveDeviceBadge(definition, device).label
    : UNKNOWN_DEVICE_LABEL
}
