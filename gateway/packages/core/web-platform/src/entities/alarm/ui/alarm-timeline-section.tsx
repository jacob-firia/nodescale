// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * AlarmTimelineSection Component
 *
 * Displays a timeline for re-triggered alarms (occurrence count > 1).
 */

import { useState } from 'react'
import { IconChevronDown } from '@tabler/icons-react'
import { Button, Box, Timeline, Text, Stack } from '@mantine/core'
import type { AlarmDetail as Alarm } from '../../../shared/api/generated/types.gen'
import { useFormattedTimestamp } from '../../../shared/hooks'
import styles from './alarm-timeline-section.module.css'

interface AlarmTimelineSectionProps {
  alarm: Alarm
}

export function AlarmTimelineSection({
  alarm,
}: AlarmTimelineSectionProps): React.ReactElement | null {
  const [isExpanded, setIsExpanded] = useState(false)
  const timestampLabel = useFormattedTimestamp(alarm.timestamp, 'datetime')
  const previousRtnAtLabel = useFormattedTimestamp(
    alarm.previousRtnAt,
    'datetime'
  )
  const tripAtLabel = useFormattedTimestamp(alarm.tripAt, 'datetime')

  if (alarm.occurrenceCount <= 1) {
    return null
  }

  return (
    <Box
      pt="md"
      style={{ borderTop: '1px solid var(--mantine-color-default-border)' }}
    >
      <Button
        type="button"
        variant="subtle"
        fullWidth
        onClick={() => setIsExpanded(!isExpanded)}
        aria-expanded={isExpanded}
        aria-controls="alarm-timeline-content"
        rightSection={
          <IconChevronDown
            size={16}
            className={styles.chevron}
            style={{
              transform: isExpanded ? 'rotate(180deg)' : 'rotate(0deg)',
            }}
          />
        }
      >
        <Text size="sm" fw={500} c="dimmed">
          Re-triggered Alarm ({alarm.occurrenceCount} occurrences)
        </Text>
      </Button>

      {isExpanded && (
        <Timeline
          id="alarm-timeline-content"
          mt="md"
          bulletSize={24}
          lineWidth={2}
        >
          <Timeline.Item bullet={<></>} color="blue">
            <Stack gap="xs">
              <Text fw={500}>First Trip</Text>
              <Text c="dimmed" size="sm">
                {timestampLabel}
              </Text>
            </Stack>
          </Timeline.Item>

          {alarm.previousRtnAt && (
            <Timeline.Item bullet={<></>} color="blue">
              <Stack gap="xs">
                <Text fw={500}>Previous RTN</Text>
                <Text c="dimmed" size="sm">
                  {previousRtnAtLabel}
                </Text>
              </Stack>
            </Timeline.Item>
          )}

          <Timeline.Item bullet={<></>} color="red">
            <Stack gap="xs">
              <Text fw={500}>Re-triggered</Text>
              <Text c="dimmed" size="sm">
                {tripAtLabel ?? '—'}
              </Text>
            </Stack>
          </Timeline.Item>
        </Timeline>
      )}
    </Box>
  )
}
