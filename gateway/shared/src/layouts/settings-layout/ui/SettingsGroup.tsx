// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import type { SettingsGroupProps } from '../domain/settings-layout.types'

export function SettingsGroup({ children }: SettingsGroupProps) {
  return <>{children}</>
}

SettingsGroup._settingsType = 'group' as const
