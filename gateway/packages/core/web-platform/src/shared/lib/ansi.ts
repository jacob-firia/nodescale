// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * ANSI segment parsing for firmware CLI output.
 *
 * The firmware CLI marks writable/settable property values with a single SGR
 * highlight pair — `\x1b[97;100m` (bright-white-on-grey) ... `\x1b[0m` (reset) —
 * the same cue its serial console shows. The gateway transports that text
 * verbatim, so the web terminal receives the raw escape bytes.
 *
 * `parseAnsiSegments` splits the text into runs tagged with whether the writable
 * highlight is active, so the terminal can style them instead of leaking escape
 * bytes. It recognizes only the one sequence the firmware emits; any other SGR
 * escape is consumed (stripped) without changing the highlight state, so an
 * unexpected code degrades to plain text rather than visible garbage.
 */

/** A run of CLI text and whether the writable-value highlight applies to it. */
export type AnsiSegment = { text: string; highlight: boolean }

/** SGR escape: ESC [ <params> m. Matching the ESC control byte is the intent. */
// eslint-disable-next-line no-control-regex
const SGR_RE = /\x1b\[([0-9;]*)m/g

/** Params the firmware emits to turn the writable highlight on. */
const HIGHLIGHT_ON = '97;100'

/**
 * Split CLI output into contiguous segments tagged by highlight state.
 *
 * Escape bytes never appear in any returned segment's `text`, so the rendered
 * output (and text selection / copy) is clean. Plain text returns a single
 * non-highlighted segment.
 */
export function parseAnsiSegments(input: string): AnsiSegment[] {
  const segments: AnsiSegment[] = []
  let highlight = false
  let lastIndex = 0

  const push = (text: string) => {
    if (text) segments.push({ text, highlight })
  }

  SGR_RE.lastIndex = 0
  let match: RegExpExecArray | null
  while ((match = SGR_RE.exec(input)) !== null) {
    push(input.slice(lastIndex, match.index))
    const params = match[1]
    if (params === HIGHLIGHT_ON) {
      highlight = true
    } else if (params === '0' || params === '') {
      highlight = false
    }
    // Any other SGR code is stripped without changing state.
    lastIndex = SGR_RE.lastIndex
  }
  push(input.slice(lastIndex))

  return segments
}
