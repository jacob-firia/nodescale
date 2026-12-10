// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import { afterEach, describe, expect, it, vi } from 'vitest'

import {
  renderWithProviders,
  screen,
  cleanup,
} from '../../../shared/test-utils/render'
import { signInAs, signOut } from '../../../shared/test-utils/sign-in-as'
import type { AlarmDetail as Alarm } from '../../../shared/api/generated/types.gen'
import { Timestamp } from '../../../shared/lib'
import { AlarmAcknowledgeButton } from './acknowledge-alarm-alarm-acknowledge-button'

afterEach(() => {
  cleanup()
  signOut()
  vi.unstubAllGlobals()
})

/** A phone's screen: the alarm detail's own breakpoint matches. */
function onAPhone() {
  const real = window.matchMedia
  vi.stubGlobal('matchMedia', (query: string) =>
    query === '(max-width: 48em)'
      ? { ...real(query), matches: true, media: query }
      : real(query)
  )
}

const REASON = "Your role can't change this; it needs the operator role."
// The line as a screen reader gets it: the role's name and "role" joined by a no-break space.
const SPOKEN = REASON.replace(' role.', '\u00a0role.')

// An alarm that returned to normal and waits to be acknowledged: the one state
// whose button a role decides.
const returned = {
  id: 'alarm-1',
  active: false,
  acknowledged: false,
  rtnAt: new Timestamp('2026-11-16T10:33:10Z'),
} as Alarm

describe('AlarmAcknowledgeButton', () => {
  it('a viewer sees Acknowledge disabled, with the reason on screen and read with the button', () => {
    signInAs('viewer')
    renderWithProviders(
      <AlarmAcknowledgeButton alarm={returned} onAcknowledge={() => {}} />
    )

    const button = screen.getByRole('button', { name: 'Acknowledge' })
    expect(button).toBeDisabled()
    expect(button).not.toHaveAttribute('title')
    expect(screen.getByText(REASON)).toBeVisible()
    expect(button).toHaveAccessibleDescription(SPOKEN)
  })

  it('an operator can acknowledge, with no reason line', () => {
    signInAs('operator')
    renderWithProviders(
      <AlarmAcknowledgeButton alarm={returned} onAcknowledge={() => {}} />
    )

    expect(screen.getByRole('button', { name: 'Acknowledge' })).toBeEnabled()
    expect(screen.queryByText(REASON)).toBeNull()
  })

  it('keeps the role\'s name with the word role, so the line never ends on "role." alone', () => {
    signInAs('viewer')
    renderWithProviders(
      <AlarmAcknowledgeButton alarm={returned} onAcknowledge={() => {}} />
    )

    expect(screen.getByText(REASON).textContent).toContain(
      'operator\u00a0role.'
    )
  })

  it('on a phone, is as tall as View Device above it', () => {
    onAPhone()
    signInAs('viewer')
    renderWithProviders(
      <AlarmAcknowledgeButton alarm={returned} onAcknowledge={() => {}} />
    )

    expect(screen.getByRole('button', { name: 'Acknowledge' })).toHaveAttribute(
      'data-size',
      'md'
    )
  })
})
