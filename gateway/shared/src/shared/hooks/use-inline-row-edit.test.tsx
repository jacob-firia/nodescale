// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import { describe, expect, it, vi } from 'vitest'
import { act, renderHook } from '@testing-library/react'

import { useInlineRowEdit } from './use-inline-row-edit'

describe('useInlineRowEdit', () => {
  it('starts in idle state', () => {
    const { result } = renderHook(() =>
      useInlineRowEdit({ initialValue: 42, onSave: vi.fn() })
    )
    expect(result.current.editing).toBe(false)
    expect(result.current.editValue).toBe(42)
    expect(result.current.isSaving).toBe(false)
  })

  it('handleStartEdit flips to editing and seeds editValue from initialValue', () => {
    const { result } = renderHook(() =>
      useInlineRowEdit({ initialValue: 'abc', onSave: vi.fn() })
    )
    act(() => result.current.handleStartEdit())
    expect(result.current.editing).toBe(true)
    expect(result.current.editValue).toBe('abc')
  })

  it('handleSave calls onSave and clears editing', async () => {
    const onSave = vi.fn().mockResolvedValue(undefined)
    const { result } = renderHook(() =>
      useInlineRowEdit({ initialValue: 0, onSave })
    )
    act(() => result.current.handleStartEdit())
    act(() => result.current.setEditValue(7))
    await act(async () => {
      await result.current.handleSave()
    })
    expect(onSave).toHaveBeenCalledWith(7)
    expect(result.current.editing).toBe(false)
  })

  it('handleCancel discards edit', () => {
    const { result } = renderHook(() =>
      useInlineRowEdit({ initialValue: 0, onSave: vi.fn() })
    )
    act(() => result.current.handleStartEdit())
    act(() => result.current.setEditValue(99))
    act(() => result.current.handleCancel())
    expect(result.current.editing).toBe(false)
  })

  it('initialValue as a function is lazily evaluated', () => {
    const factory = vi.fn(() => ({ x: 1 }))
    renderHook(() =>
      useInlineRowEdit({ initialValue: factory, onSave: vi.fn() })
    )
    expect(factory).toHaveBeenCalledTimes(1)
  })

  // The hook deliberately re-throws onSave rejections so callers can show a
  // toast/banner, but it must still clear isSaving and keep editing=true so
  // the user can correct the value and retry without losing their edits.
  it('keeps editing=true and clears isSaving when onSave rejects', async () => {
    const onSave = vi.fn().mockRejectedValue(new Error('boom'))
    const { result } = renderHook(() =>
      useInlineRowEdit({ initialValue: 0, onSave })
    )
    act(() => result.current.handleStartEdit())
    act(() => result.current.setEditValue(42))
    await act(async () => {
      await expect(result.current.handleSave()).rejects.toThrow('boom')
    })
    expect(result.current.editing).toBe(true)
    expect(result.current.isSaving).toBe(false)
    expect(result.current.editValue).toBe(42)
  })
})
