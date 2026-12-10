// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import { existsSync } from 'fs'
import path from 'path'

/**
 * Where `@extra-web-packs` points: the module `GATEWAY_WEB_EXTRA_PACKS` names,
 * or the app's own `src/app/extra-web-packs.ts`, which adds no pack.
 *
 * The variable holds an absolute path to a module that exports
 * `extraWebPacks(context)` as that file does. A repository that builds the app
 * with packs of its own sets it for the build and the dev server; the app's own
 * tests never read it, so they run the same in any repository.
 */
export const EXTRA_WEB_PACKS_ENV = 'GATEWAY_WEB_EXTRA_PACKS'

/** The app's own module: no extra packs. */
export const NO_EXTRA_PACKS = path.resolve(
  __dirname,
  'src/app/extra-web-packs.ts'
)

export function extraWebPacksModule(
  env: Readonly<Record<string, string | undefined>>
): string {
  const named = env[EXTRA_WEB_PACKS_ENV]
  if (!named) return NO_EXTRA_PACKS
  if (!path.isAbsolute(named)) {
    throw new Error(
      `${EXTRA_WEB_PACKS_ENV} must be an absolute path, not ${named}`
    )
  }
  if (!existsSync(named)) {
    throw new Error(`${EXTRA_WEB_PACKS_ENV} names no file: ${named}`)
  }
  return named
}
