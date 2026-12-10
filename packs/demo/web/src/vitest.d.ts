// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import 'vitest'
import type { TestingLibraryMatchers } from '@testing-library/jest-dom/matchers'

/**
 * jest-dom's own `@testing-library/jest-dom/vitest` augmentation does not merge
 * into vitest 4's `Assertion` when it is only referenced through the tsconfig
 * `types` array in this workspace (bundler resolution + `verbatimModuleSyntax`).
 * Declare it locally instead, so `.toBeInTheDocument()` and the other jest-dom
 * matchers type-check. Runtime registration still comes from the
 * side-effect import in `vitest.setup.ts`.
 */
declare module 'vitest' {
  interface Assertion<T = any> extends TestingLibraryMatchers<any, T> {}
  interface AsymmetricMatchersContaining extends TestingLibraryMatchers<
    any,
    unknown
  > {}
}
