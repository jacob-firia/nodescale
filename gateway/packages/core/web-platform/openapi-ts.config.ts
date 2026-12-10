// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import { defineConfig } from '@hey-api/openapi-ts'
import { resolve } from 'path'

// Generate from the checked-in OpenAPI snapshot maintained by the
// gateway-server pytest snapshot test. Codegen is hermetic — no live
// backend required. Refresh the snapshot by running the gateway-server
// snapshot test, then re-run `pnpm generate:api`.
//
// THE INPUT IS THE DEMO SPEC, DELIBERATELY. Output lands in @iot/web-platform,
// so this client is what the GENERIC runtime types itself against — and the
// generic runtime must not know a schema that only one product's backend
// serves. `demo.openapi.json` is the gateway's product-neutral surface; a
// product's own operations are generated into its own package from its own
// snapshot.
//
// Flipping this input is what makes the boundary real rather than declared: a
// core module that reaches for a pack's schema now fails to compile instead of
// resolving it by accident. If that happens, the fix is to move the reader to
// the pack or invert the dependency through a registry slot — never to widen
// this spec.
export default defineConfig({
  input: resolve(
    import.meta.dirname,
    '../../../gateway-server/tests/snapshots/demo.openapi.json'
  ),
  output: {
    path: resolve(import.meta.dirname, 'src/shared/api/generated'),
  },
  plugins: [
    {
      name: '@hey-api/typescript',
      enums: 'javascript',
    },
    'zod',
  ],
  postProcess: ['prettier'],
})
