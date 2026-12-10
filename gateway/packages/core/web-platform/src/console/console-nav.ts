// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import {
  IconAlertTriangle,
  IconDownload,
  IconLayoutDashboard,
  IconList,
  IconMap,
  IconPlugConnected,
  IconSettings,
} from '@tabler/icons-react'

import { CONNECT_AGENT_OPERATION } from '../widgets/connect-agent'
import { AlarmsNavBadge } from './alarms/alarms-nav-badge'
import type { ConsoleNavItem } from './console-config'
import { usersNavItem } from './users/users-nav-item'

/**
 * The rail to the console's own pages: a dashboard, the fleet, alarms,
 * firmware, settings, people and agents. The packs' pages follow it.
 */
export const consoleNav: readonly ConsoleNavItem[] = [
  { to: '/', label: 'Dashboard', icon: IconLayoutDashboard },
  // The fleet as two views, a list and a map, each its own item so either is one click away.
  { to: '/devices', label: 'Site List', icon: IconList },
  { to: '/devices/map', label: 'Site Map', icon: IconMap },
  {
    to: '/alarms',
    label: 'Alarms',
    icon: IconAlertTriangle,
    badge: AlarmsNavBadge,
  },
  { to: '/firmware', label: 'Firmware', icon: IconDownload },
  { to: '/settings', label: 'Settings', icon: IconSettings },
  usersNavItem,
  // Every signed-in person has an agent key of their own, so every role the
  // gateway lets read one sees it.
  {
    to: '/agents',
    label: 'Connect an Agent',
    icon: IconPlugConnected,
    operation: CONNECT_AGENT_OPERATION,
  },
]
