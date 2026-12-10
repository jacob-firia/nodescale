// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * DeviceNameLink
 *
 * Click-through link rendered in device and alarm tables as the device-name
 * cell. Provides a direct path to the device detail page
 * (the console's device page, `devicePath`) so operators can bypass the row-click sidebar
 * drawer when they just want to jump straight to the device.
 *
 * The link stops click propagation so the surrounding row's `onClick`
 * (which normally opens the aside detail panel) does not also fire.
 *
 * Visual: blue, always-underlined Mantine `Anchor` — the universal
 * "this is a clickable link to another page" affordance. Pairs with
 * the table's row-click → drawer interaction without replacing it.
 */

import type { MouseEvent } from 'react'
import { Anchor } from '@mantine/core'
import { Link, useLocation } from 'react-router-dom'
import { useAccentColor } from '@iot/ui/theme'
import {
  DEFAULT_CONTEXT,
  withListState,
  type NavigationContext,
} from '../lib/navigation-context'
import { devicePath } from '../lib/device-path'

interface DeviceNameLinkProps {
  /** Node / device ID — the `:id` segment of the device page's path */
  readonly deviceId: string
  /** Display label (typically the device name like "N-1") */
  readonly name: string
  /** Optional navigation context for breadcrumb trails on the destination page */
  readonly navContext?: NavigationContext
  /** Optional font weight; defaults to 500 to match table-cell convention */
  readonly fw?: number
  /** Truncate to one line when overflowing the cell */
  readonly truncate?: boolean
}

/**
 * Render a device name as a blue, always-underlined link that navigates
 * directly to the device detail page, bypassing the row-click drawer.
 */
export function DeviceNameLink({
  deviceId,
  name,
  navContext,
  fw = 500,
  truncate,
}: DeviceNameLinkProps) {
  const accent = useAccentColor()
  // The list keeps its filter/sort/search/page state in the URL — stamp it
  // onto the deepest breadcrumb so Back restores the list as-left.
  //
  // Deliberately unconditional, not only when a caller passes a navContext:
  // otherwise one forgetful list would silently lose every operator's filters
  // on drill-in and nothing would fail. Falling back to the default trail
  // makes the persistence a property of the component rather than of each
  // caller remembering: the worst a forgetful caller gets is a generic
  // "Site List" breadcrumb label, not a discarded query string.
  const { search } = useLocation()

  // Stop the surrounding row's onClick from also firing — otherwise the
  // aside drawer would briefly open during navigation.
  const handleClick = (e: MouseEvent<HTMLAnchorElement>) => {
    e.stopPropagation()
  }

  return (
    <Anchor
      component={Link}
      to={devicePath(deviceId)}
      state={withListState(navContext ?? DEFAULT_CONTEXT, search)}
      onClick={handleClick}
      size="sm"
      fw={fw}
      c={accent}
      underline="always"
      {...(truncate && { truncate: 'end' as const })}
      aria-label={`Open ${name} details`}
      data-testid="device-name-link"
    >
      {name}
    </Anchor>
  )
}
