// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import { defineConfig } from 'vitest/config'

// Two tiers:
//   unit         *.test.ts against a scripted gateway (src/testing/fake-host.ts)
//   integration  *.it.test.ts against a real gateway-server running the
//                reference application's mock fleet, booted once by
//                vitest.it-globalsetup.ts; the stdio test also builds dist/.
//                The eval fixtures (evals/) run in both: their drift guard in
//                unit, the fixtures themselves in integration.
export default defineConfig({
  test: {
    projects: [
      {
        test: {
          name: 'unit',
          environment: 'node',
          include: ['src/**/*.test.ts', 'evals/**/*.test.ts'],
          exclude: ['src/**/*.it.test.ts', 'evals/**/*.it.test.ts'],
        },
      },
      {
        test: {
          name: 'integration',
          environment: 'node',
          include: ['src/**/*.it.test.ts', 'evals/**/*.it.test.ts'],
          globalSetup: ['./vitest.it-globalsetup.ts'],
          testTimeout: 120_000,
          hookTimeout: 300_000,
          fileParallelism: false,
        },
      },
    ],
  },
})
