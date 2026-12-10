// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/** Whether a nav item's address holds the page shown: its path or one below it. */
function isUnder(pathname: string, to: string): boolean {
  return to === '/'
    ? pathname === '/'
    : pathname === to || pathname.startsWith(`${to}/`)
}

/**
 * The nav item the page belongs to: the one with the longest address that
 * holds it, so the site map lights Site Map and a device's page Site List.
 */
export function activeItem(
  pathname: string,
  items: readonly { readonly to: string }[]
): string | undefined {
  return items
    .filter(item => isUnder(pathname, item.to))
    .sort((a, b) => b.to.length - a.to.length)[0]?.to
}
