// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import { afterEach, describe, expect, test, vi } from 'vitest'
import { copyToClipboard } from './clipboard'

function stubTextarea() {
  const textarea = {
    value: '',
    style: {} as Record<string, string>,
    focus: vi.fn(),
    select: vi.fn(),
  }
  vi.stubGlobal('document', {
    createElement: vi.fn(() => textarea),
    body: { appendChild: vi.fn(), removeChild: vi.fn() },
    execCommand: vi.fn(() => true),
  })
  return textarea
}

afterEach(() => {
  vi.unstubAllGlobals()
})

describe('copyToClipboard', () => {
  test('uses navigator.clipboard.writeText in a secure context', async () => {
    const writeText = vi.fn().mockResolvedValue(undefined)
    vi.stubGlobal('navigator', { clipboard: { writeText } })
    const execCommand = vi.fn()
    vi.stubGlobal('document', { execCommand })

    expect(await copyToClipboard('hello')).toBe(true)
    expect(writeText).toHaveBeenCalledWith('hello')
    expect(execCommand).not.toHaveBeenCalled()
  })

  test('falls back to execCommand when navigator.clipboard is absent (insecure HTTP context)', async () => {
    vi.stubGlobal('navigator', {}) // no clipboard — the gateway served over plain HTTP
    const textarea = stubTextarea()

    expect(await copyToClipboard('blob')).toBe(true)
    expect(textarea.value).toBe('blob')
    expect(document.execCommand).toHaveBeenCalledWith('copy')
  })

  test('falls back to execCommand when writeText rejects', async () => {
    vi.stubGlobal('navigator', {
      clipboard: { writeText: vi.fn().mockRejectedValue(new Error('denied')) },
    })
    stubTextarea()

    expect(await copyToClipboard('x')).toBe(true)
    expect(document.execCommand).toHaveBeenCalledWith('copy')
  })

  test('returns false when the execCommand fallback fails', async () => {
    vi.stubGlobal('navigator', {})
    stubTextarea()
    ;(document.execCommand as ReturnType<typeof vi.fn>).mockReturnValue(false)

    expect(await copyToClipboard('x')).toBe(false)
  })
})
