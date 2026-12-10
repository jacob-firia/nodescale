// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * The device page's device: GET /devices/{id}/view-model, validated against
 * the device union the app's registry composes (its kinds' variants and the
 * generic one), polled every 15 s. A 404 is an answer, not a transient
 * failure, so it is never retried.
 *
 * The page reads the fields every variant carries, the generic view model's;
 * a kind's own view narrows the same cached value to its variant.
 */
import { useQuery } from '@tanstack/react-query'
import type { z } from 'zod'

import { ApiError, fetchResource } from '../../shared/lib'
import { zGenericNodeViewModel } from '../../shared/api/generated/zod.gen'
import { activeDeviceViewModelUnion } from '../../device-registry/active'
import { deviceKeys } from '../../entities/device/api/device.keys'

const POLL_MS = 15_000

/** True when `error` is the gateway saying the device does not exist. */
export function isNotFoundError(error: unknown): boolean {
  return error instanceof ApiError && error.isNotFound()
}

/** One device as the device page reads it: the fields every variant carries. */
export type ConsoleDevice = z.output<typeof zGenericNodeViewModel>

/** The device page's polling: every 15 s, and a 404 never retried. */
export const devicePollOptions = {
  refetchInterval: POLL_MS,
  staleTime: POLL_MS - 1000,
  retry: (failureCount: number, error: Error) =>
    !isNotFoundError(error) && failureCount < 1,
} as const

export function useDeviceViewModel(id: string) {
  return useQuery({
    queryKey: deviceKeys.viewModel(id),
    queryFn: (): Promise<ConsoleDevice> =>
      fetchResource(
        `/devices/${encodeURIComponent(id)}/view-model`,
        // The app's union (its kinds and the generic variant, terminal), or
        // the generic view model alone when no app installed a registry.
        activeDeviceViewModelUnion() ?? zGenericNodeViewModel
      ),
    enabled: id !== '',
    ...devicePollOptions,
  })
}
