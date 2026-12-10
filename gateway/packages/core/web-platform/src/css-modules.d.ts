// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

// Ambient CSS-modules declaration. This package holds no styles of its own, but
// its `tsc --noEmit` pulls `@iot/ui` source through the type checker (the
// contract imports `PageHeaderTab` from `@iot/ui/atoms`), and those atoms import
// `*.module.css`. Mirrors `shared/src/css-modules.d.ts` so the typecheck
// resolves them without depending on `vite/client` (this package's tsconfig sets
// `types: []`).
declare module '*.module.css' {
  const classes: Record<string, string>
  export default classes
}
