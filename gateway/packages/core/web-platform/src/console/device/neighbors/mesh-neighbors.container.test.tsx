// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * The overview's mesh-neighbor card (jsdom): Read runs `nb` and renders the
 * table, an unrecognized reply falls back to its raw text, and a failure shows
 * its error line.
 */
import { afterEach, describe, expect, it, vi } from 'vitest'
import { cleanup, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'

import {
  signInAs,
  signOut,
} from '../../../shared/test-utils/sign-in-as'

import { envelope, stubApi } from '../../test-utils/api-stub'
import { renderWithApp } from '../../test-utils/render'
import { MeshNeighborsContainer } from './mesh-neighbors.container'

afterEach(cleanup)

const CMD = 'POST /v1/nodes/N-9/cmd'
const NB = [
  '',
  'Neighbors: 2; dBm: rsl in/out smoothed, rssi last packet',
  '  type    MAC                      rank   etx  rslIn rslOut  rssi  life s',
  '  parent  00:00:5E:EF:10:00:00:01    256   128    -62    -60    -61     120',
  '  child   00:00:5E:EF:10:00:00:02      -     -      -      -    -70    3600',
].join('\r\n')

afterEach(() => {
  vi.unstubAllGlobals()
  signOut()
})

describe('MeshNeighborsContainer', () => {
  it('reads the neighbor table with nb and renders it', async () => {
    const user = userEvent.setup()
    const cmd = vi.fn((_: unknown) => ({
      status: 200,
      body: envelope({ output: NB, durationMs: 830 }),
    }))
    stubApi({ [CMD]: body => cmd(body) })
    renderWithApp(<MeshNeighborsContainer deviceId="N-9" isOnline />)

    await user.click(screen.getByRole('button', { name: 'Read' }))
    expect(cmd).toHaveBeenCalledWith({ command: 'nb' })

    const table = await screen.findByRole('table')
    expect(
      within(table)
        .getAllByRole('columnheader')
        .map(h => h.textContent)
    ).toEqual([
      'Type',
      'MAC',
      'RPL rank',
      'ETX',
      'RSL in (dBm)',
      'RSL out (dBm)',
      'RSSI last (dBm)',
      'Lifetime (s)',
    ])
    expect(within(table).getByText('Parent')).toBeInTheDocument()
    expect(
      within(table).getByText('00:00:5E:EF:10:00:00:02')
    ).toBeInTheDocument()
    expect(within(table).getByText('3600')).toBeInTheDocument()
    expect(screen.getByText(/830 ms/)).toBeInTheDocument()
  })

  it('falls back to the raw text when the reply is not a neighbor table', async () => {
    const user = userEvent.setup()
    stubApi({
      [CMD]: {
        status: 200,
        body: envelope({ output: 'Unknown command: nb', durationMs: 3 }),
      },
    })
    renderWithApp(<MeshNeighborsContainer deviceId="N-9" isOnline />)
    await user.click(screen.getByRole('button', { name: 'Read' }))
    expect(await screen.findByText('Unknown command: nb')).toBeInTheDocument()
    expect(screen.queryByRole('table')).not.toBeInTheDocument()
  })

  it('shows a failed read as its error line', async () => {
    const user = userEvent.setup()
    stubApi({
      [CMD]: { status: 409, body: { detail: 'device offline' } },
    })
    renderWithApp(<MeshNeighborsContainer deviceId="N-9" isOnline />)
    await user.click(screen.getByRole('button', { name: 'Read' }))
    expect(await screen.findByText('[409] device offline')).toBeInTheDocument()
  })

  it('cannot read an offline device', () => {
    stubApi({})
    renderWithApp(<MeshNeighborsContainer deviceId="N-9" isOnline={false} />)
    expect(screen.getByRole('button', { name: 'Read' })).toBeDisabled()
  })

  it('below operator, offers no Read: nb runs on the operator command line', () => {
    signInAs('viewer')
    stubApi({})
    renderWithApp(<MeshNeighborsContainer deviceId="N-9" isOnline />)
    expect(screen.queryByRole('button', { name: 'Read' })).toBeNull()
    // It says what there is, not how to read what it cannot.
    expect(
      screen.getByText('No neighbor table has been read from this node.')
    ).toBeInTheDocument()
  })
})
