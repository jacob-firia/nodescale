// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import type { ReactNode } from 'react'
import { ActionIcon, Tooltip } from '@mantine/core'
import { useElementSize } from '@mantine/hooks'
import { IconChevronsLeft, IconChevronsRight } from '@tabler/icons-react'

import { ProfileMenu, type ProfileMenuProps } from './profile-menu'
import classes from './rail-dock.module.css'

/** Where the dock is drawn: the rail open, the rail collapsed, or the phone's drawer. */
export type RailDockLayout = 'rail' | 'upright' | 'drawer'

/** The size a console's theme control takes in each layout. */
export const RAIL_DOCK_CONTROL_SIZE: Readonly<Record<RailDockLayout, number | 'md' | 'lg'>> = {
  rail: 'md',
  upright: 'lg',
  drawer: 44,
}

/**
 * The icon a dock control draws at the size its layout gives it: 18 px in
 * the open rail, 20 px in the upright dock, 24 px in the drawer's 44 px
 * thumb target. A console's theme control uses it too, so the two icons in
 * a dock always match.
 */
export function railDockIconSize(size: number | 'md' | 'lg'): number {
  if (size === 44) return 24
  return size === 'lg' ? 20 : 18
}

export interface RailDockProps {
  /** Whose account the button opens. */
  account: Omit<ProfileMenuProps, 'compact' | 'menuWidth' | 'menuZIndex'>
  layout?: RailDockLayout
  /**
   * The console's own theme control, drawn at the size the layout gives it
   * (44 px in the drawer, where it is a thumb target).
   */
  renderTheme?: (size: number | 'md' | 'lg') => ReactNode
  /** Collapse or expand the rail; the drawer does not collapse, so it has none. */
  onToggleCollapse?: () => void
  /**
   * The account menu's stacking level: a dock inside a layer drawn over the
   * page (a drawer) gives one above that layer, or the menu opens under it.
   */
  menuZIndex?: number
}

/**
 * The rail's footer dock: every control at the foot of the rail in one
 * bordered box, so none is hidden in a menu. Open: the account button (name,
 * role, chevron), a hairline, the theme control and collapse. Collapsed, the
 * dock stands upright: expand, theme, a hairline, then the initial alone. In
 * the phone's drawer: the account button, a hairline and the theme control.
 */
export function RailDock({
  account,
  layout = 'rail',
  renderTheme,
  onToggleCollapse,
  menuZIndex,
}: RailDockProps) {
  // Re-measured as the rail resizes, so the menu stays as wide as the dock.
  const { ref, width } = useElementSize<HTMLDivElement>()
  const dockWidth = width ? ref.current?.offsetWidth : undefined
  const size = RAIL_DOCK_CONTROL_SIZE[layout]
  const theme = renderTheme?.(size)
  const upright = layout === 'upright'
  const collapse = onToggleCollapse && layout !== 'drawer' && (
    <CollapseButton
      expanded={!upright}
      size={size}
      onToggle={onToggleCollapse}
    />
  )

  if (upright) {
    return (
      <div className={classes.uprightFrame}>
        <div className={classes.upright} data-rail-dock="upright">
          {collapse}
          {theme}
          <div aria-hidden className={classes.hairline} />
          <ProfileMenu {...account} compact menuZIndex={menuZIndex} />
        </div>
      </div>
    )
  }

  return (
    <div ref={ref} className={classes.dock} data-rail-dock={layout}>
      <ProfileMenu
        {...account}
        menuWidth={dockWidth}
        menuZIndex={menuZIndex}
      />
      {theme && (
        <>
          <div aria-hidden className={classes.hairline} />
          {theme}
        </>
      )}
      {collapse && (
        <>
          <div aria-hidden className={classes.gap} />
          {collapse}
        </>
      )}
    </div>
  )
}

function CollapseButton({
  expanded,
  size,
  onToggle,
}: {
  readonly expanded: boolean
  readonly size: number | 'md' | 'lg'
  readonly onToggle: () => void
}) {
  const label = expanded ? 'Collapse sidebar' : 'Expand sidebar'
  const Icon = expanded ? IconChevronsLeft : IconChevronsRight
  return (
    <Tooltip label={label} position="right">
      <ActionIcon
        variant="subtle"
        size={size}
        onClick={onToggle}
        aria-label={label}
      >
        <Icon size={railDockIconSize(size)} aria-hidden />
      </ActionIcon>
    </Tooltip>
  )
}
