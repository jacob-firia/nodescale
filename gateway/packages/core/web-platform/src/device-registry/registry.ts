// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * Web pack registry.
 *
 * A passive, explicitly-populated container: an app's composition root calls
 * `registerPack` for each pack it wants (explicit registration over ambient
 * service-location). Core owns no composition root; this module
 * only stores contributions and answers lookups. A no-pack app is simply an
 * empty registry, which still resolves `'unknown'` and validates every device
 * via the terminal generic VM variant.
 *
 * The registry holds the app's generic view-model schema (the injected
 * `zGenericNodeViewModel`) so `deviceViewModelUnion()` can append it
 * terminally without this package importing an app's generated client.
 *
 * Later kinds registered under the same `kind` override earlier ones (last
 * registration wins) so a product can specialize a base pack's kind.
 */
import type { ZodTypeAny } from 'zod'

import type { DeviceKind, DeviceKindDefinition, WebPack } from './contract'
import { deviceViewModelUnion as composeViewModelUnion } from './vm-union'

export interface WebRegistry {
  /** Register a pack's contributions. Call once per pack, at composition. */
  registerPack(pack: WebPack): void
  /** Packs in registration order. */
  readonly packs: readonly WebPack[]
  /** Every registered device-kind definition. */
  deviceKinds(): readonly DeviceKindDefinition[]
  /** The definition registered for `kind`, or `undefined` if none. */
  deviceKind(kind: DeviceKind): DeviceKindDefinition | undefined
  /** Pack VM schemas (the non-generic kinds) for union composition. */
  packViewModelSchemas(): readonly ZodTypeAny[]
  /**
   * The composed device VM union: registered pack schemas + the terminal
   * generic variant. Safe on an empty registry (union == generic only).
   */
  deviceViewModelUnion(): ReturnType<typeof composeViewModelUnion>
}

/**
 * Create a fresh, empty web registry.
 *
 * @param genericViewModelSchema the app's generic device VM schema
 * (`zGenericNodeViewModel`), appended terminally to every composed union.
 */
export function createWebRegistry(
  genericViewModelSchema: ZodTypeAny
): WebRegistry {
  const packs: WebPack[] = []
  const kinds = new Map<DeviceKind, DeviceKindDefinition>()

  const packViewModelSchemas = (): readonly ZodTypeAny[] =>
    [...kinds.values()]
      // The generic `'unknown'` variant is appended terminally by the composer,
      // so it must not also be contributed as a pack schema (a duplicate 'kind'
      // discriminant would make z.discriminatedUnion throw).
      .filter(def => def.kind !== 'unknown')
      .map(def => def.vmSchema)

  return {
    registerPack(pack) {
      packs.push(pack)
      for (const def of pack.deviceKinds ?? []) {
        kinds.set(def.kind, def)
      }
    },
    get packs() {
      return packs
    },
    deviceKinds() {
      return [...kinds.values()]
    },
    deviceKind(kind) {
      return kinds.get(kind)
    },
    packViewModelSchemas,
    deviceViewModelUnion() {
      return composeViewModelUnion(
        packViewModelSchemas(),
        genericViewModelSchema
      )
    },
  }
}
