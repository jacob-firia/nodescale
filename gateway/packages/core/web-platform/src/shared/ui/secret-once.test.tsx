// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import userEvent from '@testing-library/user-event'

import { cleanup, renderWithProviders, screen } from '../test-utils/render'
import { MANUAL_COPY_HINT, SecretOnce } from './secret-once'

const LINE = 'claude mcp add --transport http -s user gw http://192.168.1.20/mcp --header "Authorization: Bearer ' + 'x'.repeat(120) + '"'

function stubContext({ secure, clipboard, exec }: { secure: boolean; clipboard?: (t: string) => Promise<void>; exec?: boolean | 'throw' }) {
  vi.stubGlobal('isSecureContext', secure)
  Object.defineProperty(navigator, 'clipboard', { configurable: true, value: clipboard ? { writeText: clipboard } : undefined })
  const execCommand = vi.fn(() => {
    if (exec === 'throw') throw new Error('refused')
    return exec ?? false
  })
  Object.defineProperty(document, 'execCommand', { configurable: true, value: execCommand })
  return execCommand
}

beforeEach(() => {
  window.getSelection()?.removeAllRanges()
})
afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

describe('SecretOnce', () => {
  it('copies through the clipboard API in a secure context and shows it was copied', async () => {
    const writeText = vi.fn(() => Promise.resolve())
    const exec = stubContext({ secure: true, clipboard: writeText })
    renderWithProviders(<SecretOnce variant="code" label="code" value="K7QM-2XPA-9TRD" />)
    await userEvent.click(screen.getByRole('button', { name: 'Copy code' }))
    expect(writeText).toHaveBeenCalledWith('K7QM-2XPA-9TRD')
    expect(exec).not.toHaveBeenCalled()
    expect(await screen.findByLabelText('Copy code')).toBeInTheDocument()
    expect(screen.queryByText(MANUAL_COPY_HINT)).toBeNull()
  })

  it('on plain http (no clipboard API) selects the text and copies the selection', async () => {
    const exec = stubContext({ secure: false, exec: true })
    renderWithProviders(<SecretOnce variant="line" label="the line" value={LINE} />)
    await userEvent.click(screen.getByRole('button', { name: 'Copy the line' }))
    expect(exec).toHaveBeenCalledWith('copy')
    expect(screen.queryByText(MANUAL_COPY_HINT)).toBeNull()
  })

  it('uses a clipboard API the page is offered, whatever the context reports', async () => {
    // Test environments and some embedded browsers leave isSecureContext unset; the API's
    // presence decides, as a browser only offers it where it works.
    const writeText = vi.fn(() => Promise.resolve())
    const exec = stubContext({ secure: false, clipboard: writeText })
    renderWithProviders(<SecretOnce variant="code" label="code" value="K7QM-2XPA-9TRD" />)
    await userEvent.click(screen.getByRole('button', { name: 'Copy code' }))
    expect(writeText).toHaveBeenCalledWith('K7QM-2XPA-9TRD')
    expect(exec).not.toHaveBeenCalled()
  })

  it('falls back to the selection when the clipboard API refuses', async () => {
    const exec = stubContext({ secure: true, clipboard: () => Promise.reject(new Error('denied')), exec: true })
    renderWithProviders(<SecretOnce variant="code" label="code" value="K7QM-2XPA-9TRD" />)
    await userEvent.click(screen.getByRole('button', { name: 'Copy code' }))
    expect(exec).toHaveBeenCalledWith('copy')
  })

  it.each([false, 'throw'] as const)('when the browser will not copy (%s) it leaves the text selected and says how to copy', async exec => {
    stubContext({ secure: false, exec })
    renderWithProviders(<SecretOnce variant="code" label="code" value="K7QM-2XPA-9TRD" />)
    await userEvent.click(screen.getByRole('button', { name: 'Copy code' }))
    expect(await screen.findByText(MANUAL_COPY_HINT)).toBeInTheDocument()
    expect(window.getSelection()?.toString()).toBe('K7QM-2XPA-9TRD')
  })

  it('keeps a one-time code on one line, to be read off the screen whole', () => {
    stubContext({ secure: true })
    renderWithProviders(<SecretOnce variant="code" label="code" value="K7QM-2XPA-9TRD" />)
    expect(screen.getByText('K7QM-2XPA-9TRD')).toHaveStyle({ whiteSpace: 'nowrap' })
  })

  it('wraps a long line instead of widening the page, and keeps every character', () => {
    stubContext({ secure: true })
    const { container } = renderWithProviders(<SecretOnce variant="line" label="the line" value={LINE} />)
    const pre = container.querySelector('pre')!
    expect(pre).toHaveStyle({ whiteSpace: 'pre-wrap', overflowWrap: 'anywhere' })
    expect(pre.textContent).toBe(LINE)
    expect(pre).toHaveAttribute('data-ph-mask')
    // Every space is a place the line may break: none sits inside a word that never wraps.
    const words = [...pre.querySelectorAll('span')]
    expect(words).toHaveLength(LINE.split(' ').length)
    for (const w of words) expect(w.textContent).not.toContain(' ')
    for (const w of words.slice(1)) expect(w.previousSibling?.textContent).toBe(' ')
  })

  it('shows the shown-once note and a field title when given', () => {
    stubContext({ secure: true })
    renderWithProviders(
      <>
        <SecretOnce variant="code" label="code" value="K7QM-2XPA-9TRD" note="It is shown only now." />
        <SecretOnce variant="field" title="MCP URL" label="MCP URL" value="http://192.168.1.20/mcp" />
      </>,
    )
    expect(screen.getByText('It is shown only now.')).toBeInTheDocument()
    expect(screen.getByText('MCP URL')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Copy MCP URL' })).toBeInTheDocument()
  })
})
