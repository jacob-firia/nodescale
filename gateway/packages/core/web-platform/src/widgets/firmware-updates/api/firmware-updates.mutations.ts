// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * What the firmware screens change, through the app's `FirmwareApi`. Each
 * mutation refreshes the reads it moves; failures reach the screen that asked
 * (in the gateway's words, `errorWords`), never a toast it cannot place.
 */

import { useMutation, useQueryClient } from '@tanstack/react-query'

import type {
  FirmwareSettingsInput,
  FirmwareSettingsResponse,
  FirmwareUploadResponse,
  MulticastUpdateActionResponse,
} from '../../../shared/api/generated/types.gen'
import {
  zCreateRolloutResponse,
  zFirmwareSettingsResponse,
  zFirmwareUploadResponse,
  zMulticastUpdateActionResponse,
  zRolloutActionResponse,
} from '../../../shared/api/generated/zod.gen'
import type { BroadcastRequest, RolloutRequest } from '../model/update-plan'
import { useFirmwareApi } from './firmware-api'
import { firmwareUpdatesKeys } from './firmware-updates.queries'

/** Upload one `.gbl` image or `.fpk` bundle, replacing one of the same name. */
export function useUploadFirmware() {
  const api = useFirmwareApi()
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: async (file: File): Promise<FirmwareUploadResponse> => {
      const form = new FormData()
      form.append('file', file)
      return zFirmwareUploadResponse.parse(
        await api.upload('/firmware/upload?overwrite=true', form)
      )
    },
    onSettled: () =>
      queryClient.invalidateQueries({ queryKey: firmwareUpdatesKeys.library() }),
  })
}

/** Delete one library entry; a bundle's version is `<app>@<version>`. */
export function useDeleteFirmware() {
  const api = useFirmwareApi()
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: async (entry: {
      readonly processor: string
      readonly version: string
    }): Promise<void> => {
      await api.send(
        'DELETE',
        `/firmware/${encodeURIComponent(entry.processor)}/${encodeURIComponent(entry.version)}`
      )
    },
    onSettled: () =>
      queryClient.invalidateQueries({ queryKey: firmwareUpdatesKeys.library() }),
  })
}

/** Save the gateway's firmware settings; resolves to the settings now in force. */
export function useSaveFirmwareSettings() {
  const api = useFirmwareApi()
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: async (
      settings: FirmwareSettingsInput
    ): Promise<FirmwareSettingsResponse> =>
      zFirmwareSettingsResponse.parse(
        await api.send('POST', '/firmware/settings', settings)
      ),
    onSuccess: answer =>
      queryClient.setQueryData(firmwareUpdatesKeys.settings(), answer),
  })
}

/** Start a rollout; resolves to its id. */
export function useStartRollout() {
  const api = useFirmwareApi()
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: async (request: RolloutRequest): Promise<string> =>
      zCreateRolloutResponse.parse(
        await api.send('POST', '/firmware/rollouts', request)
      ).rolloutId,
    onSuccess: () =>
      queryClient.invalidateQueries({ queryKey: firmwareUpdatesKeys.rollouts() }),
  })
}

export type RolloutAction =
  | 'pause'
  | 'resume'
  | 'cancel'
  | 'retry-failed'
  | 'approve-next-stage'

export function useRolloutAction(rolloutId: string) {
  const api = useFirmwareApi()
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: async (action: RolloutAction): Promise<string> =>
      zRolloutActionResponse.parse(
        await api.send(
          'POST',
          `/firmware/rollouts/${encodeURIComponent(rolloutId)}/${action}`
        )
      ).status,
    onSettled: () =>
      queryClient.invalidateQueries({ queryKey: firmwareUpdatesKeys.rollouts() }),
  })
}

/** Start a multicast update: each kind it carries is sent and applied in turn. */
export function useStartBroadcast() {
  const api = useFirmwareApi()
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: async (
      request: BroadcastRequest
    ): Promise<MulticastUpdateActionResponse> =>
      zMulticastUpdateActionResponse.parse(
        await api.send('POST', '/firmware/multicast/update/start', request)
      ),
    onSettled: () =>
      queryClient.invalidateQueries({ queryKey: firmwareUpdatesKeys.broadcast() }),
  })
}

/**
 * What the operator can do to a live update: pause it, resume it, end its
 * current step's sending so the nodes that have the image install it now, or
 * cancel it.
 */
export type UpdateAction = 'pause' | 'resume' | 'apply-now' | 'cancel'

export function useUpdateAction() {
  const api = useFirmwareApi()
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: async (
      action: UpdateAction
    ): Promise<MulticastUpdateActionResponse> =>
      zMulticastUpdateActionResponse.parse(
        await api.send('POST', `/firmware/multicast/update/${action}`)
      ),
    onSettled: () =>
      queryClient.invalidateQueries({ queryKey: firmwareUpdatesKeys.broadcast() }),
  })
}
