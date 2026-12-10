// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import { defineConfig } from 'vitest/config'

// Two tiers:
//   unit         *.test.ts against a scripted gateway
//   integration  *.it.test.ts against a real gateway-server running the
//                reference application's mock fleet, booted once by
//                vitest.it-globalsetup.ts
//   compose      *.compose.test.ts against a running gateway stack, which
//                deploy/tests/test_compose_base.sh --boot starts; skipped
//                without it
export default defineConfig({
  test: {
    projects: [
      {
        test: {
          name: 'unit',
          environment: 'node',
          include: ['src/**/*.test.ts'],
          exclude: ['src/**/*.it.test.ts', 'src/**/*.compose.test.ts'],
        },
      },
      {
        test: {
          name: 'integration',
          environment: 'node',
          include: ['src/**/*.it.test.ts'],
          globalSetup: ['./vitest.it-globalsetup.ts'],
          testTimeout: 120_000,
          hookTimeout: 300_000,
          fileParallelism: false,
        },
      },
      {
        test: {
          name: 'compose',
          environment: 'node',
          include: ['src/**/*.compose.test.ts'],
          testTimeout: 120_000,
        },
      },
    ],
  },
})
