// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import { useEffect, useRef } from 'react'
import { Link } from 'react-router-dom'
import { ArrowLeft } from 'lucide-react'
import { ActionIcon, Box, Group, Tabs, Text, Title } from '@mantine/core'
import styles from './PageHeader.module.css'

const DESCRIPTION_GAP = 4

export interface PageHeaderTab {
  value: string
  label: string
  icon?: React.ReactNode
}

export interface PageHeaderProps {
  /** Zone 1: breadcrumb trail (collapsible). Takes precedence over backButton. */
  breadcrumbs?: React.ReactNode
  /** Zone 1 alt: back navigation link (collapsible). Ignored if breadcrumbs provided.
   * When `inline` is true, renders the arrow left of the title in a single row instead of Zone 1 above. */
  backButton?: { label: string; to: string; inline?: boolean } | undefined
  /** Zone 2: page title (collapsible). Accepts a string or ReactNode (e.g. title + badge). */
  title: React.ReactNode
  /** Zone 2: description below title (collapsible) */
  description?: React.ReactNode
  /** Zone 2: right-side actions (collapsible) */
  actions?: React.ReactNode
  /** Zone 3: tab definitions (always visible) */
  tabs?: readonly PageHeaderTab[]
  /** Currently active tab value */
  activeTab?: string
  /** Called when a tab is selected */
  onTabChange?: (value: string) => void
  /**
   * The id of the region the tabs switch (the page content below the header). Every tab names it
   * in `aria-controls`; without it, each tab names a panel of its own that is never mounted.
   */
  tabsControl?: string
  /** Controls collapse of zones 1-2 (managed by PageLayout) */
  collapsed?: boolean
  /** When true, hides the entire header (all zones). Used by wizard pages on mobile. */
  hidden?: boolean
}

export function PageHeader({
  breadcrumbs,
  backButton,
  title,
  description,
  actions,
  tabs,
  activeTab,
  onTabChange,
  tabsControl,
  collapsed = false,
  hidden = false,
}: PageHeaderProps) {
  const activeTabRef = useRef<HTMLButtonElement>(null)

  // Auto-scroll active tab into view when it changes
  useEffect(() => {
    if (activeTabRef.current) {
      activeTabRef.current.scrollIntoView({
        behavior: 'smooth',
        block: 'nearest',
        inline: 'nearest',
      })
    }
  }, [activeTab])

  const handleTabChange = (value: string | null) => {
    if (value && onTabChange) {
      onTabChange(value)
    }
  }

  if (hidden) return null

  const isInlineBack = backButton?.inline === true
  const zone1 =
    breadcrumbs ??
    (!isInlineBack && backButton ? (
      <Group gap="xs">
        <ActionIcon
          component={Link}
          to={backButton.to}
          variant="subtle"
          size="sm"
          aria-label={backButton.label}
        >
          <ArrowLeft size={16} />
        </ActionIcon>
        <Text size="sm" c="dimmed">
          {backButton.label}
        </Text>
      </Group>
    ) : null)

  return (
    <Box className={(tabs ? styles['root'] : styles['rootBordered']) ?? ''}>
      {/* Zones 1-2: Collapsible header */}
      <div
        className={styles['collapsible']}
        {...(collapsed ? { 'data-collapsed': true } : {})}
      >
        <div className={styles['collapsibleInner']}>
          <Box p="md" pb={tabs ? 'sm' : 'md'}>
            {zone1 && <Box mb="md">{zone1}</Box>}

            <Group justify="space-between" align="flex-start">
              {isInlineBack && backButton ? (
                <Group gap="xs" style={{ flex: 1, minWidth: 0 }}>
                  <ActionIcon
                    component={Link}
                    to={backButton.to}
                    variant="subtle"
                    size="md"
                    aria-label={backButton.label}
                  >
                    <ArrowLeft size={20} />
                  </ActionIcon>
                  <Title
                    order={2}
                    style={{ overflow: 'hidden', textOverflow: 'ellipsis' }}
                  >
                    {title}
                  </Title>
                </Group>
              ) : (
                <Box style={{ flex: 1, minWidth: 0 }}>
                  <Title
                    order={2}
                    style={{ overflow: 'hidden', textOverflow: 'ellipsis' }}
                  >
                    {title}
                  </Title>
                  {description && <Box mt={DESCRIPTION_GAP}>{description}</Box>}
                </Box>
              )}
              {actions}
            </Group>
            {isInlineBack && description && (
              <Box mt={DESCRIPTION_GAP}>{description}</Box>
            )}
          </Box>
        </div>
      </div>

      {/* Zone 3: Tabs (always visible) */}
      {tabs && (
        <Tabs
          value={activeTab ?? null}
          onChange={handleTabChange}
          variant="default"
          style={{ overflow: 'hidden' }}
        >
          <Tabs.List className={styles['tabList'] ?? ''} px="md">
            {tabs.length > 0 &&
              tabs.map(tab => (
                <Tabs.Tab
                  key={tab.value}
                  value={tab.value}
                  leftSection={tab.icon}
                  ref={tab.value === activeTab ? activeTabRef : undefined}
                  {...(tabsControl ? { 'aria-controls': tabsControl } : {})}
                >
                  {tab.label}
                </Tabs.Tab>
              ))}
          </Tabs.List>
        </Tabs>
      )}
    </Box>
  )
}
