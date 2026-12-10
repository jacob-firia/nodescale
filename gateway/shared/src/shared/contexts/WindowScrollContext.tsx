// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import { createContext, useContext } from 'react'

/**
 * True when the surrounding L2 layout scrolls the *document* (the mobile
 * window-scroll model) instead of an inner container. DataTable reads this to
 * decide whether to flow its rows into the document scroll — so iOS 26 Safari
 * composites them behind the translucent bottom toolbar — or keep its own inner
 * scroller.
 *
 * Defaults to false: anything rendered outside a window-scroll layout (a wizard
 * step, a drawer/sheet overlay, the desktop shell) keeps the inner-scroll
 * behavior. Only the window-scroll L2 layouts (SimplePageLayout,
 * TabbedSectionLayout, DeviceDetailLayout) provide `true`, and only on mobile.
 */
const WindowScrollContext = createContext(false)

export const WindowScrollProvider = WindowScrollContext.Provider

export function useWindowScroll(): boolean {
  return useContext(WindowScrollContext)
}
