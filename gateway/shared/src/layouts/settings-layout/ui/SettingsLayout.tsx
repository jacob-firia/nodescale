// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import { useRef } from 'react'
import { Box, Flex, Stack } from '@mantine/core'
import { CardPaddingContext } from '../../../atoms/base-card'
import { useMediaQuery } from '@mantine/hooks'
import type { SettingsLayoutProps } from '../domain/settings-layout.types'
import { extractSections } from '../lib/extract-sections'
import { useScrollSpy } from '../hooks/use-scroll-spy'
import { useInitialSection } from '../hooks/use-initial-section'
import { SettingsNav } from './SettingsNav'
import { SettingsSection } from './SettingsSection'
import { SettingsGroup } from './SettingsGroup'
import { SCROLL_OFFSET } from './scroll-offset'

function useStableIds(ids: string[]): string[] {
  const ref = useRef(ids)
  const key = ids.join(',')
  const prevKey = ref.current.join(',')
  if (key !== prevKey) ref.current = ids
  return ref.current
}

function SettingsLayoutRoot({
  children,
  maxWidth = 672,
  initialSection,
  inset = true,
  cardPadding,
}: SettingsLayoutProps) {
  // The side list needs the width of a desktop: below 62em (a tablet held
  // upright, a phone) the cards stack full width, and the list would only
  // squeeze them.
  const isDesktop = useMediaQuery('(min-width: 62em)')

  const { navItems, sectionIds } = extractSections(children)
  const stableIds = useStableIds(sectionIds)

  const activeSection = useScrollSpy(stableIds)
  useInitialSection(initialSection)

  const contentPadding = inset ? ({ p: { base: 'sm', sm: 'md' } } as const) : {}
  const content = (
    <Stack gap="md">
      <CardPaddingContext.Provider value={cardPadding}>
        {children}
      </CardPaddingContext.Provider>
    </Stack>
  )

  if (isDesktop) {
    return (
      <Flex>
        <Box
          w={200}
          pos="sticky"
          style={{ alignSelf: 'flex-start', top: SCROLL_OFFSET }}
          {...(inset
            ? ({ pt: 'md', px: 'md' } as const)
            : ({ pr: 'xl' } as const))}
        >
          <SettingsNav navItems={navItems} activeSection={activeSection} />
        </Box>
        <Box flex={1} {...contentPadding}>
          <Box maw={maxWidth}>{content}</Box>
        </Box>
      </Flex>
    )
  }

  return (
    <Box maw={maxWidth} {...contentPadding}>
      {content}
    </Box>
  )
}

// Attach compound components
export const SettingsLayout = Object.assign(SettingsLayoutRoot, {
  Section: SettingsSection,
  Group: SettingsGroup,
})
