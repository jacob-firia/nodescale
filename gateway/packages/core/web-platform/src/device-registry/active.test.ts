// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import { afterEach, describe, expect, it } from 'vitest'
import { z } from 'zod'

import type { DeviceKindDefinition } from './contract'
import {
  activeDeviceKind,
  installActiveDeviceRegistry,
  resetActiveDeviceRegistry,
  resolveDeviceKindDefinition,
} from './active'

const zFakeUnion = z.object({ kind: z.string(), id: z.string() })
const pumpDef = { kind: 'pump' } as unknown as DeviceKindDefinition
const unknownDef = { kind: 'unknown' } as unknown as DeviceKindDefinition

/**
 * A shell's registry wrapper: a device record in, definition out; never blanks.
 *
 * The role name is deliberately made-up — core has no vocabulary of its own and
 * this asserts the installer indirection, not any product's roles.
 */
function installShell(): void {
  installActiveDeviceRegistry({
    resolveDefinition: device =>
      (device['roles'] as Record<string, boolean>)?.['widget']
        ? pumpDef
        : unknownDef,
    deviceKind: kind => (kind === 'pump' ? pumpDef : undefined),
    deviceKinds: () => [],
    viewModelUnion: () => zFakeUnion,
  })
}

afterEach(() => {
  resetActiveDeviceRegistry()
})

describe('the not-installed state', () => {
  it('resolves to undefined rather than throwing', () => {
    expect(resolveDeviceKindDefinition({ roles: { widget: true } })).toBeUndefined()
  })

  it('looks up a wire kind as undefined rather than throwing', () => {
    expect(activeDeviceKind('pump')).toBeUndefined()
  })
})

describe('once a shell installs its registry', () => {
  it('resolves a device to the definition its role flags claim', () => {
    installShell()
    expect(resolveDeviceKindDefinition({ roles: { widget: true } })).toBe(pumpDef)
  })

  it("falls back to the shell's unknown definition, not undefined", () => {
    installShell()
    expect(resolveDeviceKindDefinition({})).toBe(unknownDef)
  })

  it('looks a definition up by wire kind', () => {
    installShell()
    expect(activeDeviceKind('pump')).toBe(pumpDef)
  })

  it('reports an unregistered wire kind as undefined', () => {
    installShell()
    expect(activeDeviceKind('flow_meter')).toBeUndefined()
  })
})

describe('re-installation', () => {
  it('lets the last installed registry win', () => {
    installShell()
    installActiveDeviceRegistry({
      resolveDefinition: () => unknownDef,
      deviceKind: () => undefined,
      deviceKinds: () => [],
      viewModelUnion: () => zFakeUnion,
    })
    expect(resolveDeviceKindDefinition({ roles: { widget: true } })).toBe(unknownDef)
  })

  it('returns to the not-installed state after a reset', () => {
    installShell()
    resetActiveDeviceRegistry()
    expect(resolveDeviceKindDefinition({ roles: { widget: true } })).toBeUndefined()
  })
})
