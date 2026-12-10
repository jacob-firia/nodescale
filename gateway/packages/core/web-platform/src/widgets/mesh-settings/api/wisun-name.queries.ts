// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * The Wi-SUN network name the border router's own configuration holds.
 *
 * A radio set up at gateway setup has no radio file, so the mesh settings
 * carry no Wi-SUN name; the name the mesh runs under is in the border
 * router's configuration, which this reads. Where that configuration is not
 * served (a gateway with radio files, or none that runs a border router) the
 * read fails and the name is unknown.
 */
import { useQuery } from '@tanstack/react-query'

import { fetchResource } from '../../../shared/lib/api-client'
import { zWisunNetworkView } from '@iot/web-platform/shared/api/generated/zod.gen'

async function fetchConfiguredName(radio: string): Promise<string | null> {
  const view = await fetchResource(
    `/gateway/meshes/${encodeURIComponent(radio)}/network`,
    zWisunNetworkView
  )
  return view.available ? view.name.configured : null
}

/** The Wi-SUN name in the border router's configuration for one radio's mesh. */
export function useConfiguredWisunName(
  radio: string,
  enabled: boolean
): string | null {
  const query = useQuery({
    queryKey: ['mesh-settings', radio, 'wisun-configured-name'],
    queryFn: () => fetchConfiguredName(radio),
    enabled,
    retry: false,
    staleTime: 1000 * 60,
  })
  return enabled ? (query.data ?? null) : null
}
