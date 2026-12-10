// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * Ask before leaving a page with unsaved changes.
 *
 * Two ways out of a page lose a draft: an in-app navigation (a sidebar link,
 * Back, a tab) and leaving the app (closing the tab, reloading, typing a
 * URL). The router's `useBlocker` holds the first until the page asks the
 * operator; `beforeunload` makes the browser ask about the second, in its
 * own words, since a page cannot draw anything once the browser is leaving.
 *
 * Needs a data router (`createBrowserRouter` / `createMemoryRouter`), which
 * the app uses.
 */

import { useCallback, useEffect, useRef } from 'react'
import { useBlocker, type BlockerFunction } from 'react-router-dom'

interface UnsavedChangesGuard {
  /** A navigation is waiting for the operator to choose. */
  readonly blocked: boolean
  /** Go where the operator was going; the draft is lost. */
  readonly leave: () => void
  /** Stay on the page with the draft. */
  readonly stay: () => void
  /**
   * Let the page's own next navigation through without asking — after a
   * save, or once the operator has already agreed to discard. It stays let
   * through: the page is expected to be leaving.
   */
  readonly allowNavigation: () => void
}

export function useUnsavedChangesGuard(dirty: boolean): UnsavedChangesGuard {
  const allowed = useRef(false)

  const shouldBlock = useCallback<BlockerFunction>(
    ({ currentLocation, nextLocation }) =>
      dirty &&
      !allowed.current &&
      (currentLocation.pathname !== nextLocation.pathname ||
        currentLocation.search !== nextLocation.search),
    [dirty]
  )
  const blocker = useBlocker(shouldBlock)

  useEffect(() => {
    if (!dirty) return
    const onBeforeUnload = (event: BeforeUnloadEvent) => {
      if (allowed.current) return
      event.preventDefault()
      // Older browsers ask only when returnValue is set.
      event.returnValue = ''
    }
    window.addEventListener('beforeunload', onBeforeUnload)
    return () => window.removeEventListener('beforeunload', onBeforeUnload)
  }, [dirty])

  const leave = useCallback(() => blocker.proceed?.(), [blocker])
  const stay = useCallback(() => blocker.reset?.(), [blocker])
  const allowNavigation = useCallback(() => {
    allowed.current = true
  }, [])

  return {
    blocked: blocker.state === 'blocked',
    leave,
    stay,
    allowNavigation,
  }
}
