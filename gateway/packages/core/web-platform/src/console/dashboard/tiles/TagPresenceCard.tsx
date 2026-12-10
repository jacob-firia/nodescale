// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import type { ReactElement } from 'react'
import type { CSSProperties } from 'react'
import { Group, Text } from '@mantine/core'
import { IconTag } from '@tabler/icons-react'
import { InfoCard } from '@iot/ui/atoms'
import { ToneBadge } from '../../ui/ToneBadge'
import classes from './TagPresenceCard.module.css'
import type { TagPresenceViewModel } from './tag-presence.vm'

export interface TagPresenceCardProps {
  readonly vm: TagPresenceViewModel
  readonly loading?: boolean
}

/**
 * Tier-2 asset-tag card: which tags are present, their type and freshness, in
 * columns read top to bottom; over six tags, five and a count of the rest.
 */
export function TagPresenceCard({
  vm,
  loading,
}: TagPresenceCardProps): ReactElement {
  if (loading) {
    return <InfoCard title="Asset Tags" icon={IconTag} iconAccent loading />
  }
  return (
    <InfoCard
      title="Asset Tags"
      subtitle={vm.summaryLabel}
      icon={IconTag}
      iconAccent
    >
      {vm.isEmpty ? (
        <Text size="sm" c="dimmed">
          No asset tags detected
        </Text>
      ) : (
        <div
          className={classes['grid']}
          style={
            {
              '--tag-rows': Math.ceil(
                (vm.rows.length + (vm.moreCount > 0 ? 1 : 0)) / 2
              ),
            } as CSSProperties
          }
        >
          {vm.rows.map(row => (
            <Group key={row.id} justify="space-between" wrap="nowrap" gap="sm">
              <div style={{ minWidth: 0 }}>
                <Text size="sm" fw={500} truncate>
                  {row.name}
                </Text>
                <Text size="xs" c="dimmed">
                  {(row.typeLabel ?? 'Uncommissioned') +
                    ' · ' +
                    row.observedByLabel}
                </Text>
              </div>
              <ToneBadge tone={row.tone} label={row.freshnessLabel} />
            </Group>
          ))}
          {vm.moreCount > 0 && (
            <Text size="sm" c="dimmed">
              +{vm.moreCount} more
            </Text>
          )}
        </div>
      )}
    </InfoCard>
  )
}
