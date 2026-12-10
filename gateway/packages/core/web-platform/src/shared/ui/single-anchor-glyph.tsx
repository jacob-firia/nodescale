// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * Dashed-circle glyph signalling "uncertain location — single anchor."
 *
 * Visual continuity: this is the same shape the site-map's single-anchor
 * tag chip carries as a corner badge (`asset-tag-chip-icons.ts`'s
 * `buildSingleAnchorBadge` plus `asset-tag-chip.module.css`'s `.badge-ring`
 * class). One shape, one meaning, two surfaces — the asset-tag table and
 * the site-map. Operators learn the cue once.
 *
 * Use it inline next to a `1` count in the Anchors column of `/tags/table`,
 * and anywhere else a tag whose position is approximate (single anchor)
 * needs a non-text cue.
 */

import type { CSSProperties } from 'react'

interface Props {
  /** Outer width/height in px. Defaults to 12 — matches a Tabler icon at size=12. */
  readonly size?: number
  /**
   * Stroke color. Defaults to `currentColor` so the glyph tints with the
   * surrounding text run (dimmed parent → dimmed glyph). Pass an explicit
   * color to override (e.g. semantic alarm tokens for a stale row).
   */
  readonly color?: string
  /** Optional aria-label override. Defaults to a description so the glyph is announced. */
  readonly 'aria-label'?: string
  readonly style?: CSSProperties
}

/**
 * Dashed-stroke circle, sized to slot inline next to a numeric or text run.
 *
 * The dasharray (2 1.5) and stroke-width (1.4 at viewBox 12) match the
 * site-map's badge-ring CSS so the visual rhythm is identical when the two
 * surfaces are seen side-by-side. The component is decorative-by-default
 * (`role="img" aria-label="…"`) — pair it with a Mantine `Tooltip` at the
 * call site for the full hover-explanation behaviour.
 */
export function SingleAnchorGlyph({
  size = 12,
  color,
  'aria-label': ariaLabel = 'Position approximate — single anchor',
  style,
}: Props): React.ReactElement {
  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 12 12"
      role="img"
      aria-label={ariaLabel}
      style={{ flexShrink: 0, ...style }}
    >
      <circle
        cx="6"
        cy="6"
        r="5"
        fill="none"
        stroke={color ?? 'currentColor'}
        strokeWidth="1.4"
        strokeDasharray="2 1.5"
      />
    </svg>
  )
}
