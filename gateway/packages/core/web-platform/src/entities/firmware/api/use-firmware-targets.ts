// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * The kinds a rollout targets, as the gateway serves them (GET
 * /api/v1/firmware/targets): the image targets in the order the product's
 * packs list them, then the application bundles. Over the platform client;
 * kept out of the entity's pure barrel, which an app with its own client
 * loads too.
 */

import { useQuery } from '@tanstack/react-query'
import { z } from 'zod'

import { fetchResource } from '../../../shared/lib/api-client'
import { firmwareTargetsQuery } from './firmware-targets.query'

const get = (path: string): Promise<unknown> => fetchResource(path, z.unknown())

export function useFirmwareTargets() {
  return useQuery(firmwareTargetsQuery(get))
}
