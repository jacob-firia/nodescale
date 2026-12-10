// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

// The side-effect import provides the TypeScript augmentation that adds
// `toBeVisible`, `toBeDisabled`, `toBeInTheDocument`, etc. to vitest's
// `Assertion` interface. Its runtime `expect.extend` call is a no-op for us
// because it resolves `import {expect} from 'vitest'` to the platform-root
// hoisted vitest (older version) — a different instance from the one this
// package's tests use. We redo the extension manually below against OUR
// vitest so the matchers actually work at runtime.
import '@testing-library/jest-dom/vitest'
import { expect, vi } from 'vitest'
import * as jestDomMatchers from '@testing-library/jest-dom/matchers'

expect.extend(jestDomMatchers)

// Mantine v8 jsdom mocks — only needed when running in jsdom environment
if (typeof window !== 'undefined') {
  const { getComputedStyle } = window
  window.getComputedStyle = elt => getComputedStyle(elt)
  window.HTMLElement.prototype.scrollIntoView = () => {}

  // An EMPTY query matches, because the CSSOM spec says an empty media query
  // list is equivalent to `all` — `matchMedia('')` reports `matches: true` in
  // every real browser. That is not a curiosity here: mantine-datatable gates
  // each column on `useMediaQuery(column.visibleMediaQuery || '')`, so a table
  // whose columns declare no media query asks this mock about `''` once per
  // column. Answering `false` for everything hid every column, and the table
  // rendered a header row and one body row per record with no cells inside
  // them — invisible in a browser tier, and the reason several jsdom/e2e suites
  // could never find the text a DataTable was showing.
  //
  // Everything else stays `false`, which keeps the viewport hooks
  // (`useIsMobile`, `useIsTablet`) reporting desktop as they always have.
  Object.defineProperty(window, 'matchMedia', {
    writable: true,
    value: vi.fn().mockImplementation((query: string) => {
      const normalized = query.trim().toLowerCase()
      return {
        matches: normalized === '' || normalized === 'all',
        media: query,
        onchange: null,
        addListener: vi.fn(),
        removeListener: vi.fn(),
        addEventListener: vi.fn(),
        removeEventListener: vi.fn(),
        dispatchEvent: vi.fn(),
      }
    }),
  })

  class ResizeObserver {
    observe() {}
    unobserve() {}
    disconnect() {}
  }
  window.ResizeObserver = ResizeObserver
}
