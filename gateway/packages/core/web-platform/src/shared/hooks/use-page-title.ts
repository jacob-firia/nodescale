// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import { useEffect } from 'react'

/**
 * The application's name, the second half of every page's browser-tab title.
 * Each app registers its own product's name at boot (`registerAppName`), so
 * the framework names no product.
 */
let appName = ''

/** Sets the application name that page titles end with. Call once at boot. */
export function registerAppName(name: string): void {
  appName = name
}

/** "Page | App", or whichever half is set when the other is not. */
export function formatPageTitle(title?: string): string {
  if (title && appName) return `${title} | ${appName}`
  return title || appName
}

/**
 * Sets the document title for the page that calls it:
 * "Page Name | <app name>", or the app name alone when no title is given.
 *
 * @param title - The page-specific title (optional)
 */
export function usePageTitle(title?: string): void {
  useEffect(() => {
    document.title = formatPageTitle(title)
  }, [title])
}
