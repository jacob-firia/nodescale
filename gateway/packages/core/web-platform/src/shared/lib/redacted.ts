// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * Values the gateway hides from a role that may not see them.
 *
 * The server does the hiding: a hidden string keeps its field and arrives as
 * exactly six bullets (U+2022), a hidden list of addresses arrives as a list
 * holding one such entry, and a hidden number or object arrives as null. The
 * web only has to show it sensibly: as plain dimmed text, never copied,
 * linked, parsed as an address, or validated.
 */
export const REDACTED = '••••••'

/** Whether a value is the gateway's hidden-value marker. */
export function isRedacted(value: unknown): value is typeof REDACTED {
  return value === REDACTED
}

/** Whether any entry of a list is hidden (the server sends one marker for the list). */
export function anyRedacted(values: ReadonlyArray<unknown>): boolean {
  return values.some(isRedacted)
}
