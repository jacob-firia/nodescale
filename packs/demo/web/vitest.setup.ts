// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

// The '/vitest' side-effect import is kept for its TypeScript Assertion
// augmentation, but its runtime self-registration lands on a different expect
// instance under vitest 4 in this pnpm workspace and never reaches test files
// (Invalid Chai property: toBeInTheDocument). Register the matchers explicitly
// via expect.extend so the jest-dom
// matchers persist into the test workers.
import '@testing-library/jest-dom/vitest'
import * as jestDomMatchers from '@testing-library/jest-dom/matchers'
import { afterEach, expect, vi } from 'vitest'
import { cleanup } from '@testing-library/react'

expect.extend(jestDomMatchers)

// Tests import { describe, it, expect } from 'vitest' explicitly (globals off),
// so @testing-library/react's auto-cleanup — which only
// registers when a global afterEach exists — does not run. Register it here so
// the DOM is torn down between tests.
afterEach(() => {
  cleanup()
})

// Mantine v8 jsdom mocks — only needed when running in the jsdom environment.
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

  const storageMock = {
    getItem: vi.fn(),
    setItem: vi.fn(),
    removeItem: vi.fn(),
    clear: vi.fn(),
    length: 0,
    key: vi.fn(),
  }
  Object.defineProperty(window, 'localStorage', { value: storageMock })
  Object.defineProperty(window, 'sessionStorage', { value: storageMock })
}
