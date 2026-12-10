// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * The product's own words for node statuses in the device list: the
 * table's status pill and the cards' status. The list container provides it
 * from its options; with no provider every status keeps its default word.
 */

import { createContext, useContext } from 'react'

import type { NodeStatusKey } from '../../../entities/node/ui/node-status-config'

export type NodeStatusLabels = Partial<Record<NodeStatusKey, string>>

const NO_LABELS: NodeStatusLabels = {}

/** The list's words when `showSetupStatus` is on: `pending` is a node still being set up. */
export const SETUP_STATUS_LABELS: NodeStatusLabels = { pending: 'Setup' }

export const AssetStatusLabelsContext =
  createContext<NodeStatusLabels>(NO_LABELS)

export function useAssetStatusLabels(): NodeStatusLabels {
  return useContext(AssetStatusLabelsContext)
}
