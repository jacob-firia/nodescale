// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * How far below the top of the window a section lands when the page scrolls
 * to it, and where the side list sticks: the height of whatever the console
 * keeps stuck over the page (its header band) plus the gap it leaves under
 * it. The page sets it, because only the console knows its own header;
 * unset, it is 0 and a section lands at the top of the window.
 */
export const SCROLL_OFFSET = 'var(--settings-scroll-offset, 0px)'
