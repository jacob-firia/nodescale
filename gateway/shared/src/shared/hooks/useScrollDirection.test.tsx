// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import { afterEach, describe, expect, it } from 'vitest'
import { act, renderHook } from '@testing-library/react'
import { useScrollDirection } from './useScrollDirection'

function scrollWindowTo(y: number): void {
  Object.defineProperty(window, 'scrollY', { value: y, configurable: true })
  window.dispatchEvent(new Event('scroll'))
}

function renderOnWindow() {
  Object.defineProperty(document.documentElement, 'scrollHeight', {
    value: 10000,
    configurable: true,
  })
  return renderHook(() =>
    useScrollDirection({ current: null }, { useWindow: true })
  )
}

afterEach(() => {
  scrollWindowTo(0)
})

describe('useScrollDirection', () => {
  it('ignores the page scrolling itself before the person acts', () => {
    const { result } = renderOnWindow()
    act(() => scrollWindowTo(4000))
    expect(result.current).toBeNull()
  })

  it('reports the person scrolling down', () => {
    const { result } = renderOnWindow()
    act(() => {
      window.dispatchEvent(new Event('wheel'))
      scrollWindowTo(400)
    })
    expect(result.current).toBe('down')
  })

  it('measures the person from where the page left the scroll', () => {
    const { result } = renderOnWindow()
    act(() => scrollWindowTo(4000))
    act(() => {
      window.dispatchEvent(new Event('touchstart'))
      scrollWindowTo(3800)
    })
    expect(result.current).toBe('up')
  })
})
