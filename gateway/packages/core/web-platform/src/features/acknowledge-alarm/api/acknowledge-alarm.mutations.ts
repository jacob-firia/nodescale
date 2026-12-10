// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * useAcknowledgeAlarm Hook
 *
 * Mutation for acknowledging an alarm.
 */

import { useMutation, useQueryClient } from '@tanstack/react-query'
import { mutateResource } from '../../../shared/lib/api-client'
import { zAcknowledgeAlarmResponse } from '../../../shared/api/generated/zod.gen'
import { alarmKeys } from '../../../entities/alarm/api/alarm.keys'
import { showErrorToast } from '../../../shared/lib/toast'

interface AcknowledgeAlarmParams {
  alarmId: string
}

/**
 * Hook for acknowledging an alarm.
 *
 * The acknowledging user is derived server-side from the authenticated session.
 *
 * @returns Mutation for acknowledging alarms
 */
export function useAcknowledgeAlarm() {
  const queryClient = useQueryClient()

  return useMutation({
    mutationFn: ({ alarmId }: AcknowledgeAlarmParams) =>
      mutateResource(
        `/alarms/${alarmId}/acknowledge`,
        'POST',
        zAcknowledgeAlarmResponse,
        {}
      ),
    meta: { successMessage: 'Alarm acknowledged' },
    onSuccess: async () => {
      // Force immediate refetch of all alarm queries
      // Using alarmKeys.all (['alarms']) matches ALL alarm queries
      // including ['alarms', 'list', { filters, sort, page, pageSize }]
      await queryClient.refetchQueries({ queryKey: alarmKeys.all })
    },
    onError: (error) => {
      showErrorToast(error, { errorMessage: 'Failed to acknowledge alarm' })
    },
  })
}
