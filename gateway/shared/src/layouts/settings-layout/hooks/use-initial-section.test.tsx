// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { renderHook } from '@testing-library/react'
import {
  CHECK_MS,
  MAX_FOLLOW_MS,
  useInitialSection,
} from './use-initial-section'

let scrolls = 0

/** A section whose place on the page the test moves, as cards loading above it would. */
function addSection(top: number): { moveTo: (px: number) => void } {
  let place = top
  const section = document.createElement('section')
  section.id = 'diagnostics'
  Object.defineProperty(section, 'offsetTop', { get: () => place })
  section.scrollIntoView = () => {
    scrolls += 1
  }
  document.body.appendChild(section)
  return {
    moveTo: px => {
      place = px
    },
  }
}

beforeEach(() => {
  vi.useFakeTimers()
  scrolls = 0
})

afterEach(() => {
  vi.useRealTimers()
  document.body.innerHTML = ''
})

describe('useInitialSection', () => {
  it('scrolls to the section when the page opens', () => {
    addSection(100)
    renderHook(() => useInitialSection('diagnostics'))
    expect(scrolls).toBe(1)
  })

  it('scrolls again each time the section moves', () => {
    const section = addSection(100)
    renderHook(() => useInitialSection('diagnostics'))
    for (let i = 1; i <= 4; i += 1) {
      vi.advanceTimersByTime(2500)
      section.moveTo(100 + i * 50)
      vi.advanceTimersByTime(CHECK_MS)
    }
    expect(scrolls).toBe(5)
  })

  it('does not scroll again while the section stays put', () => {
    addSection(100)
    renderHook(() => useInitialSection('diagnostics'))
    vi.advanceTimersByTime(MAX_FOLLOW_MS - CHECK_MS)
    expect(scrolls).toBe(1)
  })

  it('follows the section into a container that replaced it', () => {
    addSection(100)
    renderHook(() => useInitialSection('diagnostics'))
    document.body.innerHTML = ''
    addSection(900)
    vi.advanceTimersByTime(CHECK_MS)
    expect(scrolls).toBe(2)
  })

  it('follows a card above that shrinks seconds after the page opens', () => {
    const section = addSection(4000)
    renderHook(() => useInitialSection('diagnostics'))
    vi.advanceTimersByTime(5000)
    section.moveTo(3800)
    vi.advanceTimersByTime(CHECK_MS)
    expect(scrolls).toBe(2)
  })

  it('stops following after the longest wait, however the page changes', () => {
    const section = addSection(100)
    renderHook(() => useInitialSection('diagnostics'))
    for (let t = 1000; t <= MAX_FOLLOW_MS; t += 1000) {
      section.moveTo(100 + t / 10)
      vi.advanceTimersByTime(1000)
    }
    const before = scrolls
    section.moveTo(5000)
    vi.advanceTimersByTime(1000)
    expect(scrolls).toBe(before)
  })

  it('never moves the page after the person scrolls', () => {
    const section = addSection(100)
    renderHook(() => useInitialSection('diagnostics'))
    window.dispatchEvent(new Event('wheel'))
    section.moveTo(400)
    vi.advanceTimersByTime(CHECK_MS * 2)
    expect(scrolls).toBe(1)
  })
})
