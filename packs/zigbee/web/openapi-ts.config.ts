// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import { defineConfig } from '@hey-api/openapi-ts'
import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'

// The Zigbee page's typed API, generated from the reference application's
// committed OpenAPI snapshot (the product that composes the Zigbee pack) and
// filtered to the pack's own operations, under /api/v1/zigbee. Hermetic: no
// live backend. After changing the pack's routes, refresh the snapshot, then
// re-run `pnpm generate:api`.
const SNAPSHOT = resolve(
  import.meta.dirname,
  '../../../gateway/gateway-server/tests/snapshots/demo.openapi.json'
)
const PREFIX = '/api/v1/zigbee'

const spec = JSON.parse(readFileSync(SNAPSHOT, 'utf-8')) as {
  paths: Record<string, Record<string, unknown>>
}
const operations = Object.entries(spec.paths)
  .filter(([path]) => path.startsWith(PREFIX))
  .flatMap(([path, methods]) =>
    Object.keys(methods).map(method => `${method.toUpperCase()} ${path}`)
  )

export default defineConfig({
  input: SNAPSHOT,
  output: { path: './src/generated' },
  parser: { filters: { operations: { include: operations } } },
  // The plugin set of the apps' own clients, so the shapes match.
  plugins: [{ name: '@hey-api/typescript', enums: 'javascript' }, 'zod'],
  postProcess: ['prettier'],
})
