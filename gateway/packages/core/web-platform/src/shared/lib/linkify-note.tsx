// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * Turn phone numbers and URLs inside free-text notes into links.
 *
 * Notes are written by people standing in a field and read by people about to
 * drive to one. The single most common thing in them is a phone number, and the
 * difference between tapping it and copying it off a screen while holding a
 * ladder is the whole point of putting notes in the product.
 *
 * Linkified on **render**, never parsed on write: the stored note stays exactly
 * what the operator typed, so a parser that gets better later improves every
 * note ever written rather than only the new ones.
 */

import { Anchor } from '@mantine/core'
import type { ReactNode } from 'react'

/**
 * A URL, or a North American phone number in any of the shapes people type.
 *
 * Deliberately not an exhaustive phone grammar. A note is prose, and an
 * over-eager pattern that links part numbers and firmware versions would be
 * worse than one that occasionally leaves a number as text — a wrong link is a
 * wrong call placed from a field.
 */
const LINK_PATTERN =
  /(https?:\/\/[^\s<>"]+|www\.[^\s<>"]+|(?:\+1[-.\s]?)?\(?\d{3}\)?[-.\s]\d{3}[-.\s]\d{4})/g

const PHONE_TEST = /^(?:\+1[-.\s]?)?\(?\d{3}\)?[-.\s]\d{3}[-.\s]\d{4}$/

/** Trailing punctuation that belongs to the sentence, not the URL. */
const TRAILING_PUNCTUATION = /[.,;:!?)\]]+$/

/**
 * Split note text into plain strings and links.
 *
 * Returns an array so the caller renders it directly — no `dangerouslySet\
 * InnerHTML` anywhere near operator-authored text.
 */
export function linkifyNote(text: string): ReactNode[] {
  const parts = text.split(LINK_PATTERN)

  return parts.map((part, index) => {
    if (index % 2 === 0 || !part) return part

    if (PHONE_TEST.test(part)) {
      return (
        <Anchor key={index} href={`tel:${part.replace(/[^\d+]/g, '')}`}>
          {part}
        </Anchor>
      )
    }

    // "see https://wiki/x." — the full stop ends the sentence, not the URL.
    const trailing = TRAILING_PUNCTUATION.exec(part)?.[0] ?? ''
    const url = trailing ? part.slice(0, -trailing.length) : part
    const href = url.startsWith('http') ? url : `https://${url}`

    return (
      <span key={index}>
        <Anchor href={href} target="_blank" rel="noopener noreferrer">
          {url}
        </Anchor>
        {trailing}
      </span>
    )
  })
}
