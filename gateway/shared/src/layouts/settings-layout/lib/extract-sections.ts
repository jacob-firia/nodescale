// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import React from 'react'
import type {
  NavItem,
  SettingsGroupProps,
  SettingsSectionProps,
} from '../domain/settings-layout.types'

/**
 * Walk SettingsLayout children and extract a flat nav model.
 * Identifies Section and Group components by their _settingsType marker.
 */
export function extractSections(children: React.ReactNode): {
  navItems: NavItem[]
  sectionIds: string[]
} {
  const navItems: NavItem[] = []
  const sectionIds: string[] = []

  React.Children.forEach(children, child => {
    if (!React.isValidElement(child)) return

    const type = child.type as { _settingsType?: string }

    if (type._settingsType === 'group') {
      const { label, children: groupChildren } =
        child.props as SettingsGroupProps
      navItems.push({ type: 'group', label })

      React.Children.forEach(groupChildren, groupChild => {
        if (!React.isValidElement(groupChild)) return
        const groupChildType = groupChild.type as { _settingsType?: string }
        if (groupChildType._settingsType === 'section') {
          const props = groupChild.props as SettingsSectionProps
          navItems.push({
            type: 'section',
            id: props.id,
            label: props.navLabel ?? props.label,
            icon: props.icon,
          })
          sectionIds.push(props.id)
        }
      })
    } else if (type._settingsType === 'section') {
      const props = child.props as SettingsSectionProps
      navItems.push({
        type: 'section',
        id: props.id,
        label: props.navLabel ?? props.label,
        icon: props.icon,
      })
      sectionIds.push(props.id)
    }
  })

  return { navItems, sectionIds }
}
