// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import { defineConfig } from 'vitest/config'
import path from 'path'
import { NO_EXTRA_PACKS } from './extra-web-packs.config'

export default defineConfig({
  resolve: {
    alias: {
      '@': path.resolve(__dirname, './src'),
      // Tests run with no extra packs whatever the environment names; a test
      // that wants some mocks this module.
      '@extra-web-packs': NO_EXTRA_PACKS,
    },
  },
  test: {
    projects: [
      {
        extends: true,
        test: {
          name: 'unit',
          environment: 'node',
          include: ['src/**/*.test.ts'],
          setupFiles: ['./vitest.setup.ts'],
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
            'src/**/*.e2e.test.tsx',
            'src/**/*.e2e-auth.test.tsx',
            'src/**/*.e2e-roles.test.tsx',
            'src/**/*.e2e-alarms.test.tsx',
          ],
          // These tests render whole Mantine screens (the app layout, the
          // change-password dialog, the design-system page) through React's
          // development build in jsdom. They are CPU-bound, so on a machine
          // shared with other builds or test runs they slow several-fold and
          // cross vitest's 5 s default, failing tests that pass alone.
          testTimeout: 15000,
          setupFiles: ['./vitest.setup.ts'],
        },
      },
      {
        extends: true,
        test: {
          // Renders the console's screens against a real reference-application
          // gateway-server on the `learned_app` fleet. One server, one scenario:
          // a file needing another fleet gets its own project.
          name: 'e2e',
          environment: 'jsdom',
          include: ['src/**/*.e2e.test.tsx'],
          exclude: ['**/node_modules/**'],
          testTimeout: 30000,
          hookTimeout: 60000,
          fileParallelism: false,
          globalSetup: ['./vitest.e2e-globalsetup.ts'],
          setupFiles: ['./vitest.setup.ts', './vitest.e2e-setup.ts'],
        },
      },
      {
        extends: true,
        test: {
          // A gateway-server of its own with login on and no user, as a new
          // gateway boots: the sign-in page and the first owner's claim.
          name: 'e2e-auth',
          environment: 'jsdom',
          include: ['src/**/*.e2e-auth.test.tsx'],
          exclude: ['**/node_modules/**'],
          testTimeout: 30000,
          hookTimeout: 60000,
          fileParallelism: false,
          globalSetup: ['./vitest.e2e-auth-globalsetup.ts'],
          setupFiles: ['./vitest.setup.ts', './vitest.e2e-auth-setup.ts'],
        },
      },
      {
        extends: true,
        test: {
          // A gateway-server of its own with login on and one user per role:
          // every screen as each role, and what each role is offered.
          name: 'e2e-roles',
          environment: 'jsdom',
          include: ['src/**/*.e2e-roles.test.tsx'],
          exclude: ['**/node_modules/**'],
          testTimeout: 30000,
          hookTimeout: 60000,
          fileParallelism: false,
          globalSetup: ['./vitest.e2e-roles-globalsetup.ts'],
          setupFiles: ['./vitest.setup.ts', './vitest.e2e-roles-setup.ts'],
        },
      },
      {
        extends: true,
        test: {
          // A gateway-server of its own on the `learned_app` fleet, login off:
          // the Alarms page raises and acknowledges an app's alarm, which
          // needs the bundle uploaded and must not leak into the e2e project.
          name: 'e2e-alarms',
          environment: 'jsdom',
          include: ['src/**/*.e2e-alarms.test.tsx'],
          exclude: ['**/node_modules/**'],
          testTimeout: 30000,
          hookTimeout: 60000,
          fileParallelism: false,
          globalSetup: ['./vitest.e2e-alarms-globalsetup.ts'],
          setupFiles: ['./vitest.setup.ts', './vitest.e2e-alarms-setup.ts'],
        },
      },
    ],
  },
})
