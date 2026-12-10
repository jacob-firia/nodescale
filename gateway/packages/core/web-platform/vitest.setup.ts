// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

// The tests in this package are written against one environment: these
// matchers, the timezone pin and the jsdom shims have to be in place for them
// to pass.
//
// The '/vitest' entry is kept for its TypeScript Assertion augmentation, but
// its runtime self-registration lands on a different expect instance under
// vitest 4 in this pnpm workspace and never reaches test files. Register the
// matchers explicitly via expect.extend — the same path vitest-axe uses,
// which is proven to persist into test workers.
import '@testing-library/jest-dom/vitest'
import * as jestDomMatchers from '@testing-library/jest-dom/matchers'
import { expect, vi, beforeEach } from 'vitest'
import * as matchers from 'vitest-axe/matchers'
import { setCurrentTimezone } from './src/shared/lib/timestamp'

expect.extend(jestDomMatchers)
expect.extend(matchers)

beforeEach(() => {
  setCurrentTimezone('UTC')
})

// Mantine v8 jsdom mocks — only needed when running in jsdom environment
if (typeof window !== 'undefined') {
  const { getComputedStyle } = window
  window.getComputedStyle = elt => getComputedStyle(elt)
  window.HTMLElement.prototype.scrollIntoView = () => {}
  // jsdom implements neither; WizardSidebarLayout scrolls content on step change
  window.HTMLElement.prototype.scrollTo = () => {}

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
