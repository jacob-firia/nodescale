// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import { afterEach, describe, expect, it } from 'vitest'

import { renderWithProviders, screen, cleanup } from '../test-utils/render'
import { signInAs, signOut } from '../test-utils/sign-in-as'
import { useCan } from '../hooks/use-can'
import { Can } from './can'

afterEach(() => {
  cleanup()
  signOut()
})

function Upload() {
  return (
    <Can do="POST /api/v1/firmware/upload" fallback={<span>no upload</span>}>
      <button type="button">Upload</button>
    </Can>
  )
}

function Ack() {
  return <span>{useCan('POST /api/v1/alarms/{alarm_id}/acknowledge') ? 'can ack' : 'cannot ack'}</span>
}

describe('Can and useCan', () => {
  it.each([
    ['viewer', false, 'cannot ack'],
    ['operator', true, 'can ack'],
    ['owner', true, 'can ack'],
  ] as const)('a %s: upload shown %s, %s', (role, upload, ack) => {
    signInAs(role)
    renderWithProviders(
      <>
        <Upload />
        <Ack />
      </>
    )
    expect(screen.queryByRole('button', { name: 'Upload' }) !== null).toBe(upload)
    expect(screen.queryByText('no upload') !== null).toBe(!upload)
    expect(screen.getByText(ack)).toBeInTheDocument()
  })

  it('shows the control before a user is known, for the gateway to decide', () => {
    renderWithProviders(<Upload />)
    expect(screen.getByRole('button', { name: 'Upload' })).toBeInTheDocument()
  })

  it('follows a change of user without a remount', () => {
    signInAs('owner')
    const { rerender } = renderWithProviders(<Upload />)
    expect(screen.getByRole('button', { name: 'Upload' })).toBeInTheDocument()
    signInAs('viewer')
    rerender(<Upload />)
    expect(screen.queryByRole('button', { name: 'Upload' })).toBeNull()
  })
})
