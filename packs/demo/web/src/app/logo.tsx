// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * The reference console's logo: the mark and the name, the only file that draws them.
 *
 * The mark is the project's (`src/assets/logo/mark.svg`, and `mark-small.svg`, padded square,
 * for the collapsed rail); the name beside it is text, in the console's own type. Those files are
 * copies of the project's logo in `docs/assets/logo/`, the one the README shows, kept inside this
 * package because the console image builds from the package alone. The browser tab's icon,
 * `public/favicon.svg`, is a copy of `mark-small.svg`. `logo-files.test.ts` fails when a copy
 * differs from its original, so a new mark replaces the files in `docs/assets/logo/` and their
 * copies together, and this console takes it as it is. A logo that needs other markup replaces
 * this file: keep the two exports and their props (`BrandWordmarkComponentProps` and
 * `BrandMarkProps` from `@iot/ui/theme`), and `brand.ts`, the rail, the narrow-screen header, the
 * sign-in screens and the design page all take it.
 */

import { Box } from '@mantine/core'
import type { BrandMarkProps, BrandWordmarkComponentProps } from '@iot/ui/theme'

import mark from '../assets/logo/mark.svg'
import markSmall from '../assets/logo/mark-small.svg'

const NAME = 'NodeScale'

const HEIGHT_BY_SIZE = { sm: 28, md: 40, lg: 52 } as const

/** The mark and the name, for the rail, the slim header and the sign-in screens. */
export function Wordmark({
  size = 'md',
  as: Tag = 'h1',
}: BrandWordmarkComponentProps): React.ReactElement {
  const h = HEIGHT_BY_SIZE[size]
  return (
    // A heading may carry a name; a plain div may not, so as a div the logo is an image.
    <Tag
      role={Tag === 'div' ? 'img' : undefined}
      aria-label={NAME}
      style={{
        margin: 0,
        display: 'flex',
        alignItems: 'center',
        gap: Math.round(h * 0.3),
        lineHeight: 1,
        fontSize: Math.round(h * 0.62),
        fontWeight: 700,
        letterSpacing: '-0.01em',
        color: 'var(--mantine-color-text)',
      }}
    >
      <Box component="img" src={mark} alt="" h={h} w="auto" display="block" />
      {/* An inline block inside: the link around the logo underlines its text, and an
          underline does not reach into an inline block. */}
      <span aria-hidden="true">
        <span style={{ display: 'inline-block' }}>{NAME}</span>
      </span>
    </Tag>
  )
}

/** The mark alone, for the collapsed rail; `size` is its height in pixels. */
export function Mark({ size = 32 }: BrandMarkProps): React.ReactElement {
  return (
    <Box
      component="img"
      src={markSmall}
      alt={NAME}
      h={size}
      w="auto"
      display="block"
    />
  )
}
