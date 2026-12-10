// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import type { ReactElement } from 'react'
import { useParams } from 'react-router-dom'

import { RolloutDetail } from './rollout-detail'

/** The rollout screen at `firmwarePaths.rollout(id)`, its id from the route's `:rolloutId`. */
export function RolloutDetailRoute(): ReactElement {
  const { rolloutId = '' } = useParams()
  return <RolloutDetail rolloutId={rolloutId} />
}
