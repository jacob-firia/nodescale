// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import { Box, Title } from '@mantine/core'
import {
  isBrandWordmarkText,
  type BrandConfig,
  type BrandWordmarkSize,
} from '../../../theme/brand-config'

/**
 * Brand-config-driven wordmark.
 *
 * Renders whatever a product's `BrandConfig.wordmark` declares: a bespoke
 * wordmark component, which a product ships in its own package, is deferred
 * to wholesale, while a declarative `{ text, fontFamily }` spec is rendered
 * here.
 */

const FONT_SIZE_BY_SIZE: Record<
  BrandWordmarkSize,
  { base: string; sm: string }
> = {
  sm: { base: '1rem', sm: '1.25rem' },
  md: { base: '1.5rem', sm: '2rem' },
  lg: { base: '2rem', sm: '2.5rem' },
}

export interface BrandWordmarkProps {
  readonly brand: BrandConfig
  readonly size?: BrandWordmarkSize
  readonly as?: 'h1' | 'div'
}

export function BrandWordmark({
  brand,
  size = 'md',
  as = 'h1',
}: BrandWordmarkProps): React.ReactElement {
  const { wordmark } = brand

  // A product may ship a bespoke wordmark component; defer to it wholesale so
  // its own layout/animation/accent logic is preserved.
  if (!isBrandWordmarkText(wordmark)) {
    const Wordmark = wordmark
    return <Wordmark size={size} as={as} />
  }

  const fz = FONT_SIZE_BY_SIZE[size]
  const style = {
    fontFamily: wordmark.fontFamily ?? 'inherit',
    letterSpacing: '0.15em',
  } as const

  if (as === 'div') {
    return (
      <Box fz={fz} fw={700} style={style} aria-label={wordmark.text}>
        {wordmark.text}
      </Box>
    )
  }

  return (
    <Title order={1} fz={fz} style={style} aria-label={wordmark.text}>
      {wordmark.text}
    </Title>
  )
}
