// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

// As the reference console's setup: jest-dom's matchers registered
// explicitly (vitest 4 in this workspace misses its self-registration), the DOM
// cleaned between tests, and the jsdom shims Mantine needs.
import '@testing-library/jest-dom/vitest'
import * as jestDomMatchers from '@testing-library/jest-dom/matchers'
import { afterEach, expect, vi } from 'vitest'
import { cleanup } from '@testing-library/react'

expect.extend(jestDomMatchers)

afterEach(() => {
  cleanup()
})

if (typeof window !== 'undefined') {
  const { getComputedStyle } = window
  window.getComputedStyle = elt => getComputedStyle(elt)
  window.HTMLElement.prototype.scrollIntoView = () => {}
  Object.defineProperty(window, 'matchMedia', {
    writable: true,
    value: vi.fn().mockImplementation((query: string) => ({
      matches: query.trim() === '' || query.trim().toLowerCase() === 'all',
      media: query,
      onchange: null,
      addListener: vi.fn(),
      removeListener: vi.fn(),
      addEventListener: vi.fn(),
      removeEventListener: vi.fn(),
      dispatchEvent: vi.fn(),
    })),
  })
  window.ResizeObserver = class {
    observe() {}
    unobserve() {}
    disconnect() {}
  }
}
