// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * The device terminal against a stubbed command endpoint (jsdom): a command and
 * its output, error lines, history, the quick commands, clearing, and the real
 * online state.
 */
import { afterEach, describe, expect, it, vi } from 'vitest'
import { cleanup, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'

import { envelope, stubApi } from '../../test-utils/api-stub'
import { renderWithApp } from '../../test-utils/render'
import { TerminalView } from './TerminalView'

afterEach(cleanup)

const CMD = 'POST /v1/nodes/N-9/cmd'

function renderTerminal(isOnline = true) {
  renderWithApp(
    <TerminalView
      deviceId="N-9"
      deviceName="Loading Dock"
      macAddress="00:1b:22:00:00:09"
      isOnline={isOnline}
      gateway="gateway-01"
    />
  )
}

afterEach(() => {
  vi.unstubAllGlobals()
})

describe('TerminalView', () => {
  it('runs a command and shows its output and duration, without escape bytes', async () => {
    const user = userEvent.setup()
    const cmd = vi.fn((_: unknown) => ({
      status: 200,
      body: envelope({
        output: '\r\nmode = \x1b[97;100mwisun\x1b[0m',
        durationMs: 412,
      }),
    }))
    stubApi({ [CMD]: body => cmd(body) })
    renderTerminal()

    await user.type(screen.getByRole('textbox', { name: 'Command' }), 'net{Enter}')
    expect(cmd).toHaveBeenCalledWith({ command: 'net' })
    expect(await screen.findByText('wisun')).toBeInTheDocument()
    expect(screen.getByText('> net')).toBeInTheDocument()
    expect(screen.getByText('(412 ms)', { exact: false })).toBeInTheDocument()
    expect(screen.getByRole('log').textContent).not.toContain('\x1b')
    // The first test pays for the module graph; a loaded machine needs longer.
  }, 15_000)

  it("shows a failure as [status] and the gateway's detail", async () => {
    const user = userEvent.setup()
    stubApi({
      [CMD]: {
        status: 504,
        body: { title: 'Gateway Timeout', detail: 'node did not answer' },
      },
    })
    renderTerminal()
    await user.type(screen.getByRole('textbox', { name: 'Command' }), 'mem{Enter}')
    expect(
      await screen.findByText('[504] node did not answer')
    ).toBeInTheDocument()
  })

  it('walks the command history with the arrow keys', async () => {
    const user = userEvent.setup()
    stubApi({
      [CMD]: { status: 200, body: envelope({ output: 'ok', durationMs: 1 }) },
    })
    renderTerminal()
    const input = screen.getByRole('textbox', { name: 'Command' })

    await user.type(input, 'net{Enter}')
    await screen.findAllByText('ok', { exact: false })
    await user.type(input, 'mem{Enter}')
    await screen.findByText('> mem')

    await user.click(input)
    await user.keyboard('{ArrowUp}')
    expect(input).toHaveValue('mem')
    await user.keyboard('{ArrowUp}')
    expect(input).toHaveValue('net')
    await user.keyboard('{ArrowDown}{ArrowDown}')
    expect(input).toHaveValue('')
  })

  it('runs a quick command and clears the output', async () => {
    const user = userEvent.setup()
    const cmd = vi.fn((_: unknown) => ({
      status: 200,
      body: envelope({ output: 'Neighbors: 0;', durationMs: 5 }),
    }))
    stubApi({ [CMD]: body => cmd(body) })
    renderTerminal()

    await user.click(screen.getByRole('button', { name: /^Run nb:/ }))
    expect(cmd).toHaveBeenCalledWith({ command: 'nb' })
    expect(await screen.findByText('Neighbors: 0;')).toBeInTheDocument()

    await user.click(screen.getByRole('button', { name: 'Clear' }))
    expect(screen.queryByText('Neighbors: 0;')).not.toBeInTheDocument()
  })

  it('opens with a banner naming the node and its gateway, and how to start', () => {
    stubApi({})
    renderTerminal()
    expect(screen.getByText('Online')).toBeInTheDocument()
    expect(screen.getByText('· Loading Dock @ 00:1b:22:00:00:09')).toBeInTheDocument()
    const log = screen.getByRole('log')
    expect(log).toHaveTextContent(
      'Connected to Loading Dock (00:1b:22:00:00:09) through gateway-01.'
    )
    expect(log).toHaveTextContent(
      'Type ? for help, or pick a quick command above.'
    )
  })

  it('names the quick commands in words, in the console Button, under a label', () => {
    stubApi({})
    renderTerminal()
    const group = screen.getByRole('group', { name: 'Quick commands' })
    const help = within(group).getByRole('button', {
      name: 'Run ?: List the commands',
    })
    expect(help).toHaveTextContent('Help')
    expect(
      within(group).getByRole('button', { name: /^Run nb:/ })
    ).toHaveTextContent('Neighbors')
  })

  it('shows the real online state and stops input while offline', () => {
    stubApi({})
    renderTerminal(false)
    expect(screen.getByText('Offline')).toBeInTheDocument()
    expect(screen.getByRole('log')).toHaveTextContent(
      'Loading Dock (00:1b:22:00:00:09) is offline'
    )
    expect(screen.getByRole('textbox', { name: 'Command' })).toBeDisabled()
    expect(screen.getByRole('button', { name: /^Run net:/ })).toBeDisabled()
  })
})
