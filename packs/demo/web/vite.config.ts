// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import { defineConfig, loadEnv, searchForWorkspaceRoot } from 'vite'
import react from '@vitejs/plugin-react'
import path from 'path'
import { extraWebPacksModule } from './extra-web-packs.config'

// The core's pnpm workspace (its gateway/ folder), which lists this app,
// holds the shared .env.local, and holds the web platform and the fonts the
// app compiles from source. The app sits in the demo pack, outside that
// folder, so no search upward from here finds it.
const coreWorkspace = path.resolve(__dirname, '../../../gateway')

export default defineConfig(({ mode }) => {
  // process.env last: PM2 passes per-app ports (demo-gateway proxies to the
  // DEMO gateway-server, not the one the root .env.local names)
  const env = {
    ...loadEnv(mode, coreWorkspace, ''),
    ...loadEnv(mode, process.cwd(), ''),
    ...process.env,
  }

  // The dev server's port: VITE_DEMO_GATEWAY_PORT, which a checkout that runs
  // several dev servers at once sets in .env.local, or 5185.
  const demoPort = Number(env['VITE_DEMO_GATEWAY_PORT']) || 5185
  const apiPort = Number(env['VITE_API_PORT']) || 8000
  // The packs a repository that builds this app adds to it (extra-web-packs.config.ts).
  const extraPacks = extraWebPacksModule(env)

  return {
    base: './',
    plugins: [react()],
    resolve: {
      alias: {
        '@': path.resolve(__dirname, './src'),
        '@extra-web-packs': extraPacks,
      },
    },
    server: {
      host: true,
      port: demoPort,
      // The app, the core's workspace, and the extra packs' workspace, which
      // may sit outside both.
      fs: {
        allow: [
          __dirname,
          coreWorkspace,
          searchForWorkspaceRoot(path.dirname(extraPacks)),
        ],
      },
      proxy: {
        '/api': {
          target: `http://localhost:${apiPort}`,
          changeOrigin: true,
        },
      },
    },
    build: {
      outDir: 'dist',
      emptyOutDir: true,
      sourcemap: true,
    },
  }
})
