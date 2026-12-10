// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import type { ReactElement } from 'react'
import { matchQueryStatus } from '@iot/ui/shared/lib/match-query-status'
import { useRollouts } from '../../../widgets/firmware-updates'
import { FirmwareRolloutCard } from './FirmwareRolloutCard'
import { toFirmwareRolloutViewModel } from './firmware-rollout.vm'

const EMPTY = toFirmwareRolloutViewModel([])

/** Firmware-rollout card: OTA status from `GET /firmware/rollouts`. */
export function FirmwareRolloutCardContainer(): ReactElement {
  const query = useRollouts()
  return matchQueryStatus(query, {
    pending: () => <FirmwareRolloutCard vm={EMPTY} loading />,
    error: () => <FirmwareRolloutCard vm={EMPTY} />,
    success: rollouts => (
      <FirmwareRolloutCard vm={toFirmwareRolloutViewModel(rollouts)} />
    ),
  })
}
