// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * The product's own words for marker statuses, read by every marker the page
 * draws. The page container provides it from its `statusLabels` option; with
 * no provider the markers use the default words.
 */

import { createContext, useContext } from 'react'

import type { MarkerStatusLabels } from '../model/site-map.presenters'

const NO_LABELS: MarkerStatusLabels = {}

export const SiteMapStatusLabelsContext =
  createContext<MarkerStatusLabels>(NO_LABELS)

export function useSiteMapStatusLabels(): MarkerStatusLabels {
  return useContext(SiteMapStatusLabelsContext)
}
