// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * The test cloud the integration tier's gateway trusts: vitest.it-globalsetup.ts
 * makes its keys and provides them under `agentHostItCloud`; the tests read
 * them with `inject`.
 */

export interface ItCloud {
  issuer: string
  audience: string
  /** Each key's id and its private half (PKCS#8 PEM). */
  keys: { kid: string; privateKeyPem: string }[]
}

declare module 'vitest' {
  export interface ProvidedContext {
    agentHostItCloud: ItCloud
  }
}
