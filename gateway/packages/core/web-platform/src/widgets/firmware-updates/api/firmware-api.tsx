// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * The firmware screens' way to the gateway, as an app provides it.
 *
 * Each product's web app reaches its gateway through its own client (the demo
 * shell through its tunnel-aware client), so the screens name three calls and
 * the app supplies them with `FirmwareApiProvider`. Each returns the `data` of
 * the gateway's `{ meta, data }` envelope unparsed; the screens parse it with
 * the platform's own schemas, so they read one set of types whatever client
 * carried the request.
 */

import { createContext, useContext, useMemo, type ReactNode } from 'react'

import { NEUTRAL_BUNDLE_EXAMPLE } from '../../../entities/firmware'

export interface FirmwareApi {
  /** GET a path under `/api/v1` (e.g. `/firmware/available`). */
  readonly get: (path: string) => Promise<unknown>
  /** POST a JSON body, or DELETE, to a path under `/api/v1`. */
  readonly send: (
    method: 'POST' | 'DELETE',
    path: string,
    body?: unknown
  ) => Promise<unknown>
  /** POST a multipart form (a file upload) to a path under `/api/v1`. */
  readonly upload: (path: string, form: FormData) => Promise<unknown>
}

/** A device kind's product label ("Environmental sensor"), or null for none. */
export type KindLabel = (kind: string) => string | null

interface FirmwareContext {
  readonly api: FirmwareApi
  readonly kindLabel: KindLabel
  readonly bundleExample: string
}

const FirmwareApiContext = createContext<FirmwareContext | null>(null)

const NO_KIND_LABELS: KindLabel = () => null

/**
 * The app's client for the firmware screens, and optionally its names for
 * device kinds (the target table's Type column and filter); without them a
 * kind shows as the gateway's word for it. `bundleExample` is the bundle file
 * name the library shows as an example (the product's own application, say);
 * without it the example is a neutral one.
 */
export function FirmwareApiProvider({
  api,
  kindLabel = NO_KIND_LABELS,
  bundleExample = NEUTRAL_BUNDLE_EXAMPLE,
  children,
}: {
  readonly api: FirmwareApi
  readonly kindLabel?: KindLabel
  readonly bundleExample?: string
  readonly children: ReactNode
}): ReactNode {
  const value = useMemo(
    () => ({ api, kindLabel, bundleExample }),
    [api, kindLabel, bundleExample]
  )
  return (
    <FirmwareApiContext.Provider value={value}>
      {children}
    </FirmwareApiContext.Provider>
  )
}

function useFirmwareContext(): FirmwareContext {
  const context = useContext(FirmwareApiContext)
  if (!context) {
    throw new Error(
      'The firmware screens need a FirmwareApiProvider above them (the app supplies its client).'
    )
  }
  return context
}

export function useFirmwareApi(): FirmwareApi {
  return useFirmwareContext().api
}

/** A kind's label: the app's, else the gateway's word with underscores as spaces. */
export function useKindLabel(): (kind: string | null) => string {
  const { kindLabel } = useFirmwareContext()
  return kind => (kind === null ? '—' : (kindLabel(kind) ?? kind.replace(/_/g, ' ')))
}

/**
 * The gateway's words for a failed request: an app's error carries the
 * problem's `detail` when the gateway gave one, else its message stands.
 */
export function errorWords(error: unknown): string {
  if (typeof error === 'object' && error !== null) {
    const detail = (error as { readonly detail?: unknown }).detail
    if (typeof detail === 'string' && detail !== '') return detail
  }
  if (error instanceof Error && error.message !== '') return error.message
  return 'The gateway did not answer.'
}

/** The bundle file name the library gives as an example: the product's, or a neutral one. */
export function useBundleExample(): string {
  return useFirmwareContext().bundleExample
}
