// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * Leaving a page with unsaved changes asks first, both inside the app (the
 * router waits) and when leaving it (the browser asks); a page with nothing
 * unsaved, or one that has just saved, lets the operator go at once.
 */

import { afterEach, describe, expect, it } from 'vitest'
import userEvent from '@testing-library/user-event'
import { cleanup, render, screen } from '@testing-library/react'
import { createMemoryRouter, Link, RouterProvider } from 'react-router-dom'
import { useUnsavedChangesGuard } from './use-unsaved-changes-guard'

afterEach(cleanup)

function Editor({ dirty }: { readonly dirty: boolean }) {
  const guard = useUnsavedChangesGuard(dirty)
  return (
    <div>
      <h1>Editor</h1>
      <Link to="/elsewhere">Elsewhere</Link>
      <button type="button" onClick={guard.allowNavigation}>
        Saved
      </button>
      {guard.blocked && (
        <div role="dialog" aria-label="Close without saving?">
          <button type="button" onClick={guard.stay}>
            Keep editing
          </button>
          <button type="button" onClick={guard.leave}>
            Close and discard
          </button>
        </div>
      )}
    </div>
  )
}

function renderEditor(dirty: boolean) {
  const router = createMemoryRouter(
    [
      { path: '/editor', element: <Editor dirty={dirty} /> },
      { path: '/elsewhere', element: <h1>Elsewhere</h1> },
    ],
    { initialEntries: ['/editor'] }
  )
  render(<RouterProvider router={router} />)
  return router
}

function leaveTheApp(): Event {
  const event = new Event('beforeunload', { cancelable: true })
  window.dispatchEvent(event)
  return event
}

describe('useUnsavedChangesGuard', () => {
  it('asks before an in-app navigation with unsaved changes', async () => {
    const user = userEvent.setup()
    const router = renderEditor(true)

    await user.click(screen.getByRole('link', { name: 'Elsewhere' }))

    expect(
      screen.getByRole('dialog', { name: 'Close without saving?' })
    ).toBeTruthy()
    expect(router.state.location.pathname).toBe('/editor')
  })

  it('stays with the draft when the operator keeps editing', async () => {
    const user = userEvent.setup()
    const router = renderEditor(true)

    await user.click(screen.getByRole('link', { name: 'Elsewhere' }))
    await user.click(screen.getByRole('button', { name: 'Keep editing' }))

    expect(screen.queryByRole('dialog')).toBeNull()
    expect(router.state.location.pathname).toBe('/editor')
  })

  it('goes on when the operator agrees to discard', async () => {
    const user = userEvent.setup()
    const router = renderEditor(true)

    await user.click(screen.getByRole('link', { name: 'Elsewhere' }))
    await user.click(screen.getByRole('button', { name: 'Close and discard' }))

    expect(router.state.location.pathname).toBe('/elsewhere')
  })

  it('lets the operator go at once with nothing unsaved', async () => {
    const user = userEvent.setup()
    const router = renderEditor(false)

    await user.click(screen.getByRole('link', { name: 'Elsewhere' }))

    expect(router.state.location.pathname).toBe('/elsewhere')
    expect(leaveTheApp().defaultPrevented).toBe(false)
  })

  it('lets the page leave after it saved', async () => {
    const user = userEvent.setup()
    const router = renderEditor(true)

    await user.click(screen.getByRole('button', { name: 'Saved' }))
    await user.click(screen.getByRole('link', { name: 'Elsewhere' }))

    expect(router.state.location.pathname).toBe('/elsewhere')
  })

  it('makes the browser ask before leaving the app with unsaved changes', () => {
    renderEditor(true)
    expect(leaveTheApp().defaultPrevented).toBe(true)
  })
})
