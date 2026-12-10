// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * Device-registry core — standalone unit tests (node).
 *
 * Proves the registry's invariants against package-local fixtures (a
 * fake generic VM schema, fake role flags) so the test — like the package —
 * imports nothing from an app:
 *   - an empty registry still resolves `'unknown'` and validates every device
 *     via the terminal generic VM variant (a no-pack app must not throw);
 *   - `resolveDeviceKind` walks by descending priority and never blanks;
 *   - capability overlays splice tabs into a base kind without a wire kind;
 *   - `createUnknownDeviceKind` wraps an app's generic renderings unchanged.
 */
import type { ComponentType } from 'react'
import type { PageHeaderTab } from '@iot/ui/atoms'
import { z } from 'zod'
import { describe, expect, test } from 'vitest'

import {
  UNKNOWN_DEVICE_KIND,
  createUnknownDeviceKind,
  createWebRegistry,
  deviceViewModelUnion,
  resolveDetailTabs,
  resolveDeviceBadge,
  resolveDeviceKind,
  resolveOverviewView,
  widestDetailTabs,
  type DeviceKindDefinition,
  type DeviceRoleFlags,
  type WebPack,
} from './index'

// --- test doubles -----------------------------------------------------------

/** A no-op component — icons / views only need to be referenced, not rendered. */
const NoView: ComponentType = () => null

/**
 * A stand-in for an app's generic device VM schema (`zGenericNodeViewModel`)
 * — the terminal `'unknown'` variant every composed union appends. Keeping it a
 * fixture is what lets the package test stay app-free.
 */
const zGenericFixture = z.object({ kind: z.literal('unknown') })

/** The generic renderings an app feeds `createUnknownDeviceKind`. */
const UNKNOWN_TABS_FIXTURE: readonly PageHeaderTab[] = [
  { value: 'overview', label: 'Overview' },
]
const unknownDeviceKind = createUnknownDeviceKind({
  vmSchema: zGenericFixture,
  detailTabs: UNKNOWN_TABS_FIXTURE,
  overviewView: NoView,
})

/**
 * Build a device record carrying a role map; every role defaults false so a
 * test opts in.
 *
 * The role names below (`alpha`, `beta`, `gamma`, `overlay`) are deliberately
 * invented. Core owns the resolution MECHANISM and no vocabulary — a product's
 * role names live in its pack, and pinning core's behaviour to them here would
 * assert the coupling the registry exists to remove. The names only need to be
 * distinct and priority-ordered.
 */
function role(overrides: Partial<Record<string, boolean>> = {}): {
  roles: DeviceRoleFlags
} {
  return {
    roles: {
      alpha: false,
      beta: false,
      gamma: false,
      overlay: false,
      ...overrides,
    },
  }
}

/** Build a minimal kind definition; `kind` also seeds the VM schema discriminant. */
function makeDef(
  kind: string,
  extra: Partial<DeviceKindDefinition> = {}
): DeviceKindDefinition {
  return {
    kind,
    featureSets: [],
    label: kind,
    icon: NoView,
    vmSchema: z.object({ kind: z.literal(kind) }),
    detailTabs: [{ value: 'overview', label: 'Overview' }],
    overviewView: NoView,
    listFilters: { typeOption: { value: kind, label: kind } },
    ...extra,
  }
}

const pack = (id: string, deviceKinds: DeviceKindDefinition[]): WebPack => ({
  id,
  deviceKinds,
})

// --- empty registry ---------------------------------------------------------

describe('empty registry', () => {
  test('resolveDeviceKind falls back to "unknown" with no definitions', () => {
    expect(resolveDeviceKind(role({ alpha: true }), [])).toBe('unknown')
  })

  test('a fresh registry holds no packs or kinds', () => {
    const registry = createWebRegistry(zGenericFixture)
    expect(registry.packs).toEqual([])
    expect(registry.deviceKinds()).toEqual([])
    expect(registry.deviceKind('unknown')).toBeUndefined()
    expect(registry.packViewModelSchemas()).toEqual([])
  })

  test('the composed union is exactly the generic variant, and it is terminal', () => {
    const union = createWebRegistry(zGenericFixture).deviceViewModelUnion()
    expect(union.discriminator).toBe('kind')
    expect(union.options).toHaveLength(1)
    // Terminal == last; with no packs it is also the only option.
    expect(union.options.at(-1)).toBe(zGenericFixture)
    expect(union.optionsMap.has('unknown')).toBe(true)
  })

  test('the standalone composer degrades identically with no pack schemas', () => {
    const union = deviceViewModelUnion([], zGenericFixture)
    expect(union.options).toHaveLength(1)
    expect(union.options.at(-1)).toBe(zGenericFixture)
  })

  test('the "unknown" discriminant is accepted (routes to generic), a bogus one is not', () => {
    const union = deviceViewModelUnion([], zGenericFixture)
    // 'unknown' is a recognized variant, so a match routes to it (the fixture
    // schema requires only `kind`, so it parses).
    const known = union.safeParse({ kind: 'unknown' })
    expect(known.success).toBe(true)
    // An unregistered kind IS rejected at the discriminant.
    const bogus = union.safeParse({ kind: 'does-not-exist' })
    expect(bogus.success).toBe(false)
    if (!bogus.success) {
      expect(
        bogus.error.issues.some(i => i.code === 'invalid_union_discriminator')
      ).toBe(true)
    }
  })
})

// --- registration + union composition --------------------------------------

describe('pack registration', () => {
  test('registered kinds are looked up by kind; last registration wins', () => {
    const registry = createWebRegistry(zGenericFixture)
    const pumpA = makeDef('pump', { label: 'Pump A' })
    const pumpB = makeDef('pump', { label: 'Pump B' })
    registry.registerPack(pack('a', [pumpA]))
    registry.registerPack(pack('b', [pumpB, makeDef('valve')]))

    expect(registry.packs).toHaveLength(2)
    expect(registry.deviceKind('pump')?.label).toBe('Pump B')
    expect(registry.deviceKind('valve')?.label).toBe('valve')
    expect(registry.deviceKind('nope')).toBeUndefined()
  })

  test('pack VM schemas compose with the generic variant kept terminal', () => {
    const registry = createWebRegistry(zGenericFixture)
    registry.registerPack(pack('acme', [makeDef('pump'), makeDef('valve')]))

    const union = registry.deviceViewModelUnion()
    expect(union.options).toHaveLength(3) // pump + valve + generic
    // Generic is appended last — terminal.
    expect(union.options.at(-1)).toBe(zGenericFixture)
    expect(union.optionsMap.has('pump')).toBe(true)
    expect(union.optionsMap.has('valve')).toBe(true)
    expect(union.optionsMap.has('unknown')).toBe(true)
  })

  test('a definition carrying the generic "unknown" schema is not double-added', () => {
    // The core unknown definition's vmSchema IS the generic; registering it
    // must not duplicate the terminal variant (which would make zod throw).
    const registry = createWebRegistry(zGenericFixture)
    registry.registerPack(pack('core', [unknownDeviceKind]))
    expect(registry.packViewModelSchemas()).toEqual([])
    const union = registry.deviceViewModelUnion()
    expect(union.options).toHaveLength(1)
    expect(union.options.at(-1)).toBe(zGenericFixture)
  })
})

// --- priority ordering ------------------------------------------------------

describe('resolveDeviceKind priority ordering', () => {
  const pump = makeDef('pump', {
    resolve: { roleFlag: 'alpha', priority: 10 },
  })
  const valve = makeDef('valve', {
    resolve: { roleFlag: 'beta', priority: 5 },
  })
  // Registration order deliberately puts the LOWER priority first to prove the
  // sort — not array position — decides the winner.
  const defs = [valve, pump]

  test('the highest-priority matching flag wins when several match', () => {
    expect(
      resolveDeviceKind(role({ alpha: true, beta: true }), defs)
    ).toBe('pump')
  })

  test('a lower-priority-only match still resolves to that kind', () => {
    expect(resolveDeviceKind(role({ beta: true }), defs)).toBe('valve')
  })

  test('no matching flag falls back to "unknown"', () => {
    expect(resolveDeviceKind(role({ gamma: true }), defs)).toBe(
      'unknown'
    )
  })

  test('a definition without a resolve rule is never claimed by role', () => {
    const noResolve = makeDef('pump') // no `resolve`
    expect(resolveDeviceKind(role({ alpha: true }), [noResolve])).toBe(
      'unknown'
    )
  })
})

// --- capability overlays ----------------------------------------------------

describe('capability overlay tab insertion', () => {
  const flowTab: PageHeaderTab = { value: 'flow', label: 'Flow' }
  const FlowView: ComponentType = () => null
  const pumpWithFlow = makeDef('pump', {
    detailTabs: [
      { value: 'overview', label: 'Overview' },
      { value: 'system', label: 'System' },
    ],
    capabilities: [
      {
        flag: 'overlay',
        label: 'Flow Meter',
        insertTabs: [flowTab],
        overviewView: FlowView,
      },
    ],
  })

  test('the base tabs are unchanged when the capability flag is off', () => {
    const tabs = resolveDetailTabs(pumpWithFlow, role({ alpha: true }))
    expect(tabs.map(t => t.value)).toEqual(['overview', 'system'])
  })

  test('the capability tab is spliced in after Overview when the flag is on', () => {
    const tabs = resolveDetailTabs(
      pumpWithFlow,
      role({ alpha: true, overlay: true })
    )
    expect(tabs.map(t => t.value)).toEqual(['overview', 'flow', 'system'])
  })

  test('an active capability overrides the base Overview view', () => {
    expect(resolveOverviewView(pumpWithFlow, role({ alpha: true }))).toBe(
      pumpWithFlow.overviewView
    )
    expect(
      resolveOverviewView(
        pumpWithFlow,
        role({ alpha: true, overlay: true })
      )
    ).toBe(FlowView)
  })
})

// --- device-type badge ------------------------------------------------------

describe('resolveDeviceBadge', () => {
  const BaseIcon: ComponentType = () => null
  const CapIcon: ComponentType = () => null

  const styled = makeDef('pump', {
    label: 'Pump',
    color: 'blue',
    icon: BaseIcon,
  })

  test("uses the kind's own colour, icon, and label with no capability active", () => {
    expect(resolveDeviceBadge(styled, role({ alpha: true }))).toEqual({
      label: 'Pump',
      color: 'blue',
      icon: BaseIcon,
    })
  })

  test('omits the colour when the kind names none', () => {
    const plain = makeDef('plain', { label: 'Plain', icon: BaseIcon })
    const badge = resolveDeviceBadge(plain, role())
    expect(badge).toEqual({ label: 'Plain', icon: BaseIcon })
    expect('color' in badge).toBe(false)
  })

  test('an active capability overrides colour, icon, and label', () => {
    const withCap = makeDef('pump', {
      label: 'Pump',
      color: 'blue',
      icon: BaseIcon,
      capabilities: [
        {
          flag: 'overlay',
          label: 'Flow Meter',
          color: 'grape',
          icon: CapIcon,
        },
      ],
    })
    expect(
      resolveDeviceBadge(withCap, role({ alpha: true, overlay: true }))
    ).toEqual({ label: 'Flow Meter', color: 'grape', icon: CapIcon })
  })

  test('an inactive capability leaves the base badge alone', () => {
    const withCap = makeDef('pump', {
      label: 'Pump',
      color: 'blue',
      icon: BaseIcon,
      capabilities: [{ flag: 'overlay', color: 'grape', icon: CapIcon }],
    })
    expect(resolveDeviceBadge(withCap, role({ alpha: true }))).toEqual({
      label: 'Pump',
      color: 'blue',
      icon: BaseIcon,
    })
  })

  test('capability fields override independently', () => {
    // A relabelling overlay that names no icon keeps the base kind's glyph —
    // otherwise an overlay could only restyle by respecifying everything.
    const relabelOnly = makeDef('pump', {
      label: 'Pump',
      color: 'blue',
      icon: BaseIcon,
      capabilities: [{ flag: 'overlay', label: 'Flow Meter' }],
    })
    expect(
      resolveDeviceBadge(
        relabelOnly,
        role({ alpha: true, overlay: true })
      )
    ).toEqual({ label: 'Flow Meter', color: 'blue', icon: BaseIcon })
  })

  test('the last active capability wins', () => {
    // Matches resolveOverviewView's precedence: declaration order, last wins.
    const twoCaps = makeDef('pump', {
      label: 'Pump',
      icon: BaseIcon,
      capabilities: [
        { flag: 'overlay', color: 'grape' },
        { flag: 'beta', color: 'cyan' },
      ],
    })
    expect(
      resolveDeviceBadge(
        twoCaps,
        role({ overlay: true, beta: true })
      ).color
    ).toBe('cyan')
  })

  test("the core unknown kind badges neutrally so it can't read as a status", () => {
    expect(resolveDeviceBadge(unknownDeviceKind, role())).toMatchObject({
      label: 'Unknown',
      color: 'gray',
    })
  })
})

// --- loading-sentinel tab set ----------------------------------------------

describe('widestDetailTabs', () => {
  const twoTabs = [
    { value: 'overview', label: 'Overview' },
    { value: 'system', label: 'System' },
  ]
  const fourTabs = [
    ...twoTabs,
    { value: 'config', label: 'Config' },
    { value: 'properties', label: 'Properties' },
  ]

  test('an empty registry yields an empty list rather than throwing', () => {
    expect(widestDetailTabs([])).toEqual([])
  })

  test('it returns the definition with the most tabs', () => {
    const wide = makeDef('wide', { detailTabs: fourTabs })
    const result = widestDetailTabs([
      makeDef('narrow', { detailTabs: twoTabs }),
      wide,
      makeDef('single'),
    ])
    expect(result).toBe(wide.detailTabs)
  })

  test('order of registration does not change the winner', () => {
    const wide = makeDef('wide', { detailTabs: fourTabs })
    const narrow = makeDef('narrow', { detailTabs: twoTabs })
    expect(widestDetailTabs([wide, narrow])).toBe(
      widestDetailTabs([narrow, wide])
    )
  })

  test('a tie keeps the first registered', () => {
    const first = makeDef('first', { detailTabs: [...twoTabs] })
    const second = makeDef('second', { detailTabs: [...twoTabs] })
    expect(widestDetailTabs([first, second])).toBe(first.detailTabs)
  })

  test('the winning set still starts at Overview, so activeTab is unchanged', () => {
    const tabs = widestDetailTabs([
      makeDef('narrow', { detailTabs: twoTabs }),
      makeDef('wide', { detailTabs: fourTabs }),
    ])
    expect(tabs[0]?.value).toBe('overview')
  })
})

// --- core "unknown" definition ---------------------------------------------

describe('core unknown definition', () => {
  test('it is the one core-owned kind, with no role-claim rule', () => {
    expect(unknownDeviceKind.kind).toBe(UNKNOWN_DEVICE_KIND)
    expect(unknownDeviceKind.kind).toBe('unknown')
    expect(unknownDeviceKind.resolve).toBeUndefined()
  })

  test('it wraps the app-supplied generic renderings unchanged', () => {
    expect(unknownDeviceKind.detailTabs).toBe(UNKNOWN_TABS_FIXTURE)
    expect(unknownDeviceKind.detailTabs[0]?.value).toBe('overview')
    expect(unknownDeviceKind.overviewView).toBe(NoView)
    expect(unknownDeviceKind.vmSchema).toBe(zGenericFixture)
    expect(unknownDeviceKind.listFilters.typeOption.value).toBe('unknown')
  })
})
