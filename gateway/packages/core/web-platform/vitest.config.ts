// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import { defineConfig } from 'vitest/config'
import { playwright } from '@vitest/browser-playwright'

// Test tiers:
//
//   unit    — node, *.test.ts
//   jsdom   — jsdom, *.test.tsx (the e2e suffix excluded)
//   e2e     — jsdom, *.e2e.test.tsx. There is no `globalSetup`: the specs here mock
//             the transport outright and never reach a gateway-server. The
//             harness-backed e2e specs live in the app shells.
//
// The `browser` tier runs the *.browser.test.tsx files in real Chromium. They
// need it: each measures layout with getBoundingClientRect, which jsdom answers
// with zeros, and `vitest-browser-react` refuses to import outside browser mode
// at all, so the jsdom tier's glob excludes them.
//
// This package deliberately declares NO `@` alias. Its own files import each
// other relatively, so there is no vocabulary a consumer has to adopt in order
// to typecheck core's source, and a `@/…` import fails to resolve.
export default defineConfig({
  // Pre-bundle deps that browser-tier tests import lazily so Vitest's Chromium
  // runner doesn't trigger a mid-test Vite dep-optimization reload (leaflet via
  // the map suites; zustand via store-connected components under test).
  optimizeDeps: {
    include: [
      // The runner and the JSX factory are pre-bundled too: optimizing either
      // mid-run reloads the page, and a reload between the runner registering
      // and a test file importing it fails with "failed to find the runner".
      'react/jsx-dev-runtime',
      'react/jsx-runtime',
      'vitest-browser-react',
      'leaflet',
      'zustand',
      'zustand/middleware',
      'zustand/middleware/immer',
      'zustand/react/shallow',
    ],
  },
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
          name: 'scripts',
          environment: 'node',
          include: ['scripts/**/*.test.ts'],
          exclude: ['**/node_modules/**'],
        },
      },
      {
        extends: true,
        test: {
          name: 'jsdom',
          environment: 'jsdom',
          include: ['src/**/*.test.tsx'],
          exclude: [
            '**/node_modules/**',
            'src/**/*.browser.test.tsx',
            'src/**/*.e2e.test.tsx',
          ],
          setupFiles: ['./vitest.setup.ts'],
        },
      },
      {
        extends: true,
        test: {
          name: 'e2e',
          environment: 'jsdom',
          include: ['src/**/*.e2e.test.tsx'],
          exclude: ['**/node_modules/**'],
          testTimeout: 30000,
          hookTimeout: 30000,
          fileParallelism: false,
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
          // Its own scheduling group, because that cap is the point. Projects
          // sharing a group run under one worker budget, so vitest refuses to
          // start when they disagree on `maxWorkers`.
          sequence: { groupOrder: 1 },
          browser: {
            enabled: true,
            headless: true,
            viewport: { width: 1280, height: 720 },
            provider: playwright(),
            instances: [{ browser: 'chromium' }],
            expect: {
              toMatchScreenshot: {
                screenshotOptions: {
                  animations: 'disabled',
                  caret: 'hide',
                },
                comparatorOptions: {
                  threshold: 0.2,
                  allowedMismatchedPixelRatio: 0.01,
                },
              },
            },
          },
          setupFiles: ['./vitest.browser-setup.ts'],
        },
      },
    ],
  },
})
