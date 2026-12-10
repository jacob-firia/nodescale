// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import { defineConfig } from 'vitest/config'
import { playwright } from '@vitest/browser-playwright'

export default defineConfig({
  test: {
    projects: [
      {
        extends: true,
        test: {
          name: 'unit',
          environment: 'node',
          include: ['src/**/*.test.ts'],
          exclude: ['**/node_modules/**'],
          setupFiles: ['./vitest.setup.ts'],
        },
      },
      {
        extends: true,
        test: {
          name: 'jsdom',
          environment: 'jsdom',
          include: ['src/**/*.test.tsx'],
          exclude: ['**/node_modules/**', 'src/**/*.browser.test.tsx'],
          setupFiles: ['./vitest.setup.ts'],
        },
      },
      {
        extends: true,
        test: {
          name: 'browser',
          include: ['src/**/*.browser.test.tsx'],
          exclude: ['**/node_modules/**'],
          testTimeout: 15000,
          // Real Chromium per test file — cap concurrent contexts so a full or
          // `--all` run can't fan out to every core and exhaust RAM (vitest
          // defaults maxWorkers to all cores for `run`). Raise on a high-RAM box.
          maxWorkers: 2,
          browser: {
            enabled: true,
            provider: playwright(),
            instances: [{ browser: 'chromium' }],
            // Vitest opens a window outside CI; to watch a run, pass
            // `--browser.headless=false`.
            headless: true,
          },
          setupFiles: ['./vitest.browser-setup.ts'],
        },
      },
    ],
  },
})
