// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import 'vitest'
import type { TestingLibraryMatchers } from '@testing-library/jest-dom/matchers'

/**
 * As the demo console's: jest-dom's own `@testing-library/jest-dom/vitest`
 * augmentation names whichever `vitest` resolves from jest-dom's own folder,
 * and this workspace installs vitest 2 beside vitest 4, so it may miss this
 * package's vitest 4. Declared here, `vitest` is this package's own, and
 * `.toBeInTheDocument()` and the other jest-dom matchers type-check. Runtime
 * registration still comes from `vitest.setup.ts`.
 */
declare module 'vitest' {
  interface Assertion<T = any> extends TestingLibraryMatchers<any, T> {}
  interface AsymmetricMatchersContaining extends TestingLibraryMatchers<
    any,
    unknown
  > {}
}
