// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * A count and its noun, singular for one: "1 data point", "12 data points".
 *
 * For nouns whose plural adds "s". Pass `pluralWord` for any other.
 */
export function countNoun(
  count: number,
  word: string,
  pluralWord = `${word}s`
): string {
  return `${count.toLocaleString()} ${count === 1 ? word : pluralWord}`
}
