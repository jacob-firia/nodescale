// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import { Box } from '@mantine/core'
import type { SettingsSectionProps } from '../domain/settings-layout.types'
import { SettingsCard } from './SettingsCard'
import { SCROLL_OFFSET } from './scroll-offset'

export function SettingsSection({
  id,
  label,
  icon,
  description,
  status,
  bare = false,
  children,
}: SettingsSectionProps) {
  if (bare)
    return (
      <Box id={id} style={{ scrollMarginTop: SCROLL_OFFSET }}>
        {children}
      </Box>
    )

  return (
    <SettingsCard
      id={id}
      label={label}
      icon={icon}
      description={description}
      status={status}
    >
      {children}
    </SettingsCard>
  )
}

SettingsSection._settingsType = 'section' as const
