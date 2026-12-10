// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import type { MantineSpacing } from '@mantine/core'

type IconComponent = (props: {
  size?: number | string
  stroke?: number
  className?: string
}) => React.ReactNode

export interface SettingsSectionProps {
  /** Unique ID — used for scroll spy and nav highlighting */
  id: string
  /** Label shown in sidebar nav and section heading */
  label: string
  /**
   * A shorter label for the side list, when the heading's would crowd it
   * ("Units" for a "Measurement Units" card). Default: `label`.
   */
  navLabel?: string
  /** Tabler icon for the nav item and section heading */
  icon: IconComponent
  /** Optional description shown below the section heading */
  description?: string
  /**
   * Optional node pinned to the right of the section heading.
   *
   * For a status the section carries as a whole rather than per field — a
   * count, a badge, a summary chip. It sits in the heading so it stays legible
   * when the section's own content is scrolled past.
   */
  status?: React.ReactNode
  /**
   * Draw the content without the section's own card and heading. For content
   * that is already one or more titled cards, so a card is never drawn inside
   * a card; the section keeps its id, its nav item and its place in the
   * scroll spy.
   */
  bare?: boolean
  /** Section content — self-contained component */
  children: React.ReactNode
}

export interface SettingsCardProps {
  /** The card's element id, for a card that is its own section's target. */
  id?: string | undefined
  /** The heading. */
  label: string
  /** Tabler icon drawn in the accent before the heading. */
  icon: IconComponent
  /** A line under the heading. */
  description?: string | undefined
  /** At the heading's far end: a status, or the card's one action. */
  status?: React.ReactNode
  children: React.ReactNode
}

export interface SettingsGroupProps {
  /** Group label shown as a separator in the sidebar nav */
  label: string
  /** SettingsLayout.Section children */
  children: React.ReactNode
}

export interface SettingsLayoutProps {
  /** Page heading displayed above the layout */
  title: string
  /** SettingsLayout.Section and SettingsLayout.Group children */
  children: React.ReactNode
  /** Content max-width in px. Default: 672 */
  maxWidth?: number
  /**
   * The id of a section to bring into view when the page opens, for a route
   * that links to one section of the page.
   */
  initialSection?: string
  /**
   * Whether the layout pads its own content. Default: true. A console whose
   * shell already pads the page turns it off, so the cards sit at the
   * shell's inset rather than inside a second one.
   */
  inset?: boolean
  /**
   * The padding of every card in the layout that names none of its own
   * (`BaseCard`). Default: the card's own.
   */
  cardPadding?: MantineSpacing
}

export type NavItem =
  | { type: 'group'; label: string }
  | { type: 'section'; id: string; label: string; icon: IconComponent }
