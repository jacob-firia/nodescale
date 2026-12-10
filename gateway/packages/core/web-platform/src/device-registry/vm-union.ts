// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * Device view-model union composer.
 *
 * `deviceViewModelUnion(packSchemas, genericSchema)` composes a
 * `z.discriminatedUnion('kind', …)` from the pack-contributed VM schemas with
 * the app's generic variant (`kind: 'unknown'`) ALWAYS TERMINAL. The terminal
 * generic is what lets a no-pack app still validate every device it fetches:
 * with zero pack schemas the union is `[generic]`, so an unknown device parses
 * and the app degrades to the unknown fallback instead of throwing.
 *
 * The generic variant is INJECTED, not imported: it is the app's own generated
 * `zGenericNodeViewModel`, and each app ships its own per-product generated
 * client. Passing it in keeps this composer — and the whole
 * `@iot/web-platform` package — free of any app import.
 *
 * The device registry (`registry.ts`) composes the union through it, so no
 * reader keeps a hand-built `z.discriminatedUnion` array of its own.
 */
import { z, type ZodDiscriminatedUnionOption, type ZodTypeAny } from 'zod'

/** A discriminated-union option keyed on the wire `kind` field. */
type KindUnionOption = ZodDiscriminatedUnionOption<'kind'>

/**
 * Compose the device VM union from pack VM schemas, appending the app's generic
 * `'unknown'` variant terminally. Pack schemas and the generic arrive loosely
 * typed (`ZodTypeAny` — the contract's `vmSchema` type); they are asserted to
 * the discriminated-union option shape at this one boundary, the sole place
 * where the accept-loose contract meets zod's strict non-empty-tuple requirement.
 */
export function deviceViewModelUnion(
  packSchemas: readonly ZodTypeAny[],
  genericSchema: ZodTypeAny
) {
  // The runtime array is always non-empty (the generic is appended), but its
  // inferred tuple type does not line up with zod's `[option, ...option[]]`
  // requirement, so this one bridging cast is unavoidable.
  const options = [...packSchemas, genericSchema] as unknown as [
    KindUnionOption,
    ...KindUnionOption[],
  ]
  return z.discriminatedUnion('kind', options)
}

/** The composed union type — one variant per registered kind + the generic. */
export type DeviceViewModelUnion = z.infer<
  ReturnType<typeof deviceViewModelUnion>
>
