// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * Whether the gateway's agent endpoint answers, asked the way an agent's
 * client first meets it: a request with no token.
 */
import { useQuery } from '@tanstack/react-query'

import { useEmbeddingStore } from '../../../app/stores/embedding-store'
import {
  endpointState,
  mcpUrl,
  type McpEndpointState,
} from '../model/connect-agent.rules'

export const mcpEndpointKeys = {
  all: ['mcp-endpoint'] as const,
  state: (url: string) => [...mcpEndpointKeys.all, url] as const,
}

async function probe(url: string): Promise<McpEndpointState> {
  try {
    // No cookie: the host must refuse what an agent with no token sends.
    const response = await fetch(url, { method: 'GET', credentials: 'omit' })
    return endpointState(
      response.status,
      response.headers.get('WWW-Authenticate')
    )
  } catch {
    return 'not-running'
  }
}

/** The endpoint's address and whether it answers there. */
export function useMcpEndpoint(origin: string = window.location.origin) {
  // Framed by a host page, the address bar is the host's, not the gateway's.
  const embedded = useEmbeddingStore(s => s.embedded)
  const url = mcpUrl(origin)
  const query = useQuery({
    queryKey: mcpEndpointKeys.state(url),
    queryFn: () => probe(url),
    enabled: !embedded,
    staleTime: 1000 * 30,
  })
  const state: McpEndpointState | undefined = embedded ? 'remote' : query.data
  return { url, state, isLoading: !embedded && query.isLoading }
}
