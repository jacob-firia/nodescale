// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * AlarmConditionBox Component
 *
 * Displays the alarm's condition: its device kind's sentence when the kind
 * words it, otherwise one generated from the record.
 */

import { Text } from '@mantine/core'
import { BaseCard } from '@iot/ui/atoms'
import { generateAlarmDescription } from '../model/alarm.rules'
import { useTemperatureFormatter } from '../../../shared/hooks/use-temperature-formatter'
import type { KindWordedAlarm } from '../model/alarm.rules'

interface AlarmConditionBoxProps {
  alarm: KindWordedAlarm
}

export function AlarmConditionBox({
  alarm,
}: AlarmConditionBoxProps): React.ReactElement {
  const tempFormatter = useTemperatureFormatter()
  // A kind's own sentence already names the reading and the threshold in
  // the operator's words; the generated one is for a record with only a label.
  const description = alarm.messageFromKind
    ? alarm.message
    : generateAlarmDescription(alarm, tempFormatter)

  return (
    <BaseCard p={{ base: 'md', lg: 'lg' }}>
      {/* A console may balance the sentence's lines through this token; the
          default wraps it as ordinary text. */}
      <Text style={{ textWrap: 'var(--ct-alarm-condition-text-wrap, wrap)' }}>
        {description}
      </Text>
    </BaseCard>
  )
}
