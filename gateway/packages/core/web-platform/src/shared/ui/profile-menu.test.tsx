// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import userEvent from '@testing-library/user-event'

import { renderWithProviders, screen, cleanup } from '../test-utils/render'
import { ChangePasswordItem } from './change-password-item'
import { ProfileMenu } from './profile-menu'

afterEach(cleanup)

describe('ProfileMenu', () => {
  it('is a button named by the person and their role, showing both', () => {
    renderWithProviders(
      <ProfileMenu
        username="alex.morgan"
        displayName="Alex Morgan"
        userRole="owner"
        onLogout={vi.fn()}
      />
    )
    const button = screen.getByRole('button', { name: 'Alex Morgan, Owner' })
    expect(button).toHaveTextContent('Alex Morgan')
    expect(button).toHaveTextContent('Owner')
    expect(button).toHaveAttribute('aria-haspopup', 'menu')
  })

  it('opens from the keyboard and signs out from it', async () => {
    const onLogout = vi.fn()
    renderWithProviders(
      <ProfileMenu
        username="alex.morgan"
        displayName="Alex Morgan"
        userRole="owner"
        onLogout={onLogout}
      />
    )
    await userEvent.tab()
    expect(
      screen.getByRole('button', { name: 'Alex Morgan, Owner' })
    ).toHaveFocus()
    await userEvent.keyboard('{Enter}')
    expect(await screen.findByText('Signed in as')).toBeInTheDocument()
    expect(screen.getByText('alex.morgan')).toBeInTheDocument()
    const signOut = screen.getByRole('menuitem', { name: 'Sign out' })
    signOut.focus()
    await userEvent.keyboard('{Enter}')
    expect(onLogout).toHaveBeenCalledOnce()
  })

  it("without the console's items holds only the header and Sign out", async () => {
    renderWithProviders(
      <ProfileMenu username="alex.morgan" onLogout={vi.fn()} />
    )
    await userEvent.click(screen.getByRole('button', { name: 'alex.morgan' }))
    const menu = await screen.findByRole('menu')
    expect(menu).toHaveTextContent(/^Signed in asalex\.morganSign out$/)
    expect(
      screen.getAllByRole('menuitem').map(item => item.textContent)
    ).toEqual(['Sign out'])
  })

  it('with Change password among its items offers it above Sign out, and opens it', async () => {
    const onChangePassword = vi.fn()
    const onLogout = vi.fn()
    renderWithProviders(
      <ProfileMenu
        username="riley.park"
        onLogout={onLogout}
        items={<ChangePasswordItem onClick={onChangePassword} />}
      />
    )
    await userEvent.click(screen.getByRole('button', { name: 'riley.park' }))
    expect(
      (await screen.findAllByRole('menuitem')).map(item => item.textContent)
    ).toEqual(['Change password', 'Sign out'])
    await userEvent.click(
      screen.getByRole('menuitem', { name: 'Change password' })
    )
    expect(onChangePassword).toHaveBeenCalledOnce()
    expect(onLogout).not.toHaveBeenCalled()
  })

  describe.each([
    ['a pointer', false, 'transparent'],
    ['the keyboard', true, ''],
  ])(
    'when %s brings focus to Change password',
    (_how, focusVisible, background) => {
      // jsdom counts every focus as visible; a browser does not after a pointer
      // opens the menu. Stand in for the browser's answer.
      beforeEach(() => {
        const matches = Element.prototype.matches
        vi.spyOn(Element.prototype, 'matches').mockImplementation(function (
          this: Element,
          selector: string
        ) {
          return selector === ':focus-visible'
            ? focusVisible
            : matches.call(this, selector)
        })
      })
      afterEach(() => vi.restoreAllMocks())

      it(`is ${focusVisible ? 'tinted' : 'not tinted'} until the pointer is on it, and tinted while it is`, async () => {
        renderWithProviders(
          <ProfileMenu
            username="riley.park"
            onLogout={vi.fn()}
            items={<ChangePasswordItem onClick={vi.fn()} />}
          />
        )
        await userEvent.click(
          screen.getByRole('button', { name: 'riley.park' })
        )
        const item = await screen.findByRole('menuitem', {
          name: 'Change password',
        })
        expect(item).toHaveFocus()
        expect(item.style.backgroundColor).toBe(background)
        await userEvent.hover(item)
        expect(item.style.backgroundColor).toBe('')
        await userEvent.unhover(item)
        expect(item.style.backgroundColor).toBe(background)
      })
    }
  )

  it('stands the username in for a missing name, and drops a missing role', () => {
    renderWithProviders(<ProfileMenu username="sam" onLogout={vi.fn()} />)
    const button = screen.getByRole('button', { name: 'sam' })
    expect(button).toHaveTextContent('sam')
  })

  it('holds the initial alone when compact, still named in full', () => {
    renderWithProviders(
      <ProfileMenu
        username="alex.morgan"
        displayName="Alex Morgan"
        userRole="viewer"
        onLogout={vi.fn()}
        compact
      />
    )
    const button = screen.getByRole('button', { name: 'Alex Morgan, Viewer' })
    expect(button).toHaveTextContent(/^A$/)
  })

  it('shows no tooltip while the menu is open', async () => {
    renderWithProviders(
      <ProfileMenu
        username="alex.morgan"
        displayName="Alex Morgan"
        userRole="owner"
        onLogout={vi.fn()}
        compact
      />
    )
    await userEvent.click(
      screen.getByRole('button', { name: 'Alex Morgan, Owner' })
    )
    expect(await screen.findByText('Signed in as')).toBeInTheDocument()
    expect(screen.queryByRole('tooltip')).toBeNull()
  })

  it('can be drawn open in place, leaving focus where it was', () => {
    renderWithProviders(
      <ProfileMenu
        username="alex.morgan"
        displayName="Alex Morgan"
        userRole="owner"
        onLogout={vi.fn()}
        shownOpen
      />
    )
    expect(screen.getByText('Signed in as')).toBeInTheDocument()
    expect(screen.getByRole('menuitem', { name: 'Sign out' })).not.toHaveFocus()
    expect(document.body).toHaveFocus()
  })

  it('holds only what a menu may hold once opened', async () => {
    renderWithProviders(
      <ProfileMenu username="alex.morgan" onLogout={vi.fn()} />
    )
    await userEvent.click(screen.getByRole('button', { name: 'alex.morgan' }))
    // A focusable element with no role of its own is not something a menu
    // may contain (axe's aria-required-children).
    expect(
      (await screen.findByRole('menu')).querySelectorAll(
        '[tabindex]:not([role])'
      )
    ).toHaveLength(0)
  })

  it('holds no focus placeholder when drawn in place, only what a menu may hold', () => {
    renderWithProviders(
      <ProfileMenu username="alex.morgan" onLogout={vi.fn()} shownOpen />
    )
    // A focusable element with no role of its own is not something a menu
    // may contain (axe's aria-required-children).
    expect(
      screen.getByRole('menu').querySelectorAll('[tabindex]:not([role])')
    ).toHaveLength(0)
  })
})
