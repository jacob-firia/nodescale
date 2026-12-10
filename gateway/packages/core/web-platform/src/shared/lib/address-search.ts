// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * Punctuation-insensitive matching for device identifier search.
 *
 * A technician standing at a unit identifies the unit in front of them
 * by whatever identifier is legible: the name someone gave it, the node id
 * the dashboard shows, or the hardware address printed on the label. The
 * address is the only one guaranteed to exist on an uncommissioned unit, and
 * it is the one that gets written down three different ways — `34:10:F4…` off
 * a USB console, `34-10-F4…` off a spreadsheet, `3410F4…` off a label. None of
 * those can be the one true form the operator has to type.
 *
 * Mirrors `matches_address_search` in
 * `gateway-server/src/core/shared/search/address_match.py` case-for-case, so a
 * surface that filters client-side behaves identically to one that filters
 * server-side. Change one, change both.
 */

/** Characters that separate the bytes of a hardware address. */
const ADDRESS_SEPARATORS = /[:\-. ]/g

const stripSeparators = (value: string): string =>
  value.replace(ADDRESS_SEPARATORS, '')

/**
 * True if `needle` appears in any haystack, ignoring address punctuation.
 *
 * The raw substring test runs first and unchanged, so plain name search keeps
 * behaving as it always has; only if that misses do both sides get their
 * address punctuation stripped and get compared again.
 *
 * An all-separator needle (`":::"`) is suppressed on the stripped pass — it
 * would otherwise match every haystack. It can still match raw, exactly as any
 * other substring would.
 *
 * Callers pass the search term as typed; casing and trimming are handled here.
 */
export function matchesAddressSearch(
  needle: string,
  ...haystacks: ReadonlyArray<string | null | undefined>
): boolean {
  const lowered = needle.trim().toLowerCase()
  const bareNeedle = stripSeparators(lowered)

  return haystacks.some(value => {
    if (!value) return false
    const haystack = value.toLowerCase()
    if (haystack.includes(lowered)) return true
    return (
      bareNeedle.length > 0 && stripSeparators(haystack).includes(bareNeedle)
    )
  })
}
