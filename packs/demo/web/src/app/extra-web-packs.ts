// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * The packs a repository that builds this app adds to it: none, here.
 *
 * The reference application composes no pack of its own on the web. A
 * repository that builds it with packs of its own (a radio module's page, say)
 * names, at build time, a module of this one's shape in the
 * `GATEWAY_WEB_EXTRA_PACKS` environment variable, and `vite.config.ts` puts that
 * module in this one's place: `register-packs` imports `@extra-web-packs`.
 */
import type { WebPack } from '@iot/web-platform'
import type { Role } from '@iot/web-platform/shared/lib/roles'

/** What the app hands the extra packs: how they reach the gateway and who is signed in. */
export interface ExtraWebPackContext {
  /** The gateway's `/api`; read on every call. */
  readonly apiBase: () => string
  /** The signed-in user's role, or null when none is known; a React hook. */
  readonly useRole: () => Role | null
}

/** The extra packs, in the order their pages join the rail. */
export function extraWebPacks(
  _context: ExtraWebPackContext
): readonly WebPack[] {
  return []
}
