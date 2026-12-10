// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * Firmware updates: one page of tabs (status, library, a new update, config),
 * and the screens that follow one update. Product-neutral: an app mounts the
 * screens at `firmwarePaths` (under `/firmware`) inside its
 * `FirmwareApiProvider`.
 *
 *   /firmware/:tab?               FirmwarePage (Status, or library|update|config)
 *   /firmware/broadcast           BroadcastDetail
 *   /firmware/rollouts/:rolloutId RolloutDetailRoute
 */

export {
  FirmwareApiProvider,
  errorWords,
  type FirmwareApi,
  type KindLabel,
} from './api/firmware-api'
export { firmwareUpdatesKeys, useRollouts } from './api/firmware-updates.queries'
export { firmwarePaths } from './ui/firmware-parts'
export { FirmwarePage } from './ui/firmware-page'
export { BroadcastDetail } from './ui/broadcast-detail'
export { RolloutDetail } from './ui/rollout-detail'
export { RolloutDetailRoute } from './ui/rollout-route'
