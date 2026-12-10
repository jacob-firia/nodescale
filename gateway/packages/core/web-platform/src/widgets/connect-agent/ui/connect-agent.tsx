// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import type { ReactElement } from 'react'
import { Badge, Loader, Stack, Text } from '@mantine/core'
import { IconPlugConnected } from '@tabler/icons-react'
import { InfoCard } from '@iot/ui/atoms'

import { useCan } from '../../../shared/hooks/use-can'
import { RoleRestrictionNotice } from '../../../shared/ui/restriction-notice'
import { useMcpEndpoint } from '../api/mcp-endpoint.queries'
import {
  CONNECT_AGENT_OPERATION,
  type McpEndpointState,
} from '../model/connect-agent.rules'
import { SecretOnce } from '../../../shared/ui/secret-once'
import { MyAgentKeyCard } from './my-agent-key'

const STATE_BADGE: Record<
  McpEndpointState,
  { readonly color: string; readonly label: string }
> = {
  running: { color: 'green', label: 'Running' },
  'not-running': { color: 'gray', label: 'Not running' },
  remote: { color: 'gray', label: 'On the site network' },
}

function EndpointCard(): ReactElement {
  const { url, state, isLoading } = useMcpEndpoint()
  const badge = state ? STATE_BADGE[state] : undefined
  return (
    <InfoCard
      title="Agent Endpoint"
      icon={IconPlugConnected}
      iconAccent
      component="section"
      actions={
        isLoading ? (
          <Loader size="xs" aria-label="Checking the agent endpoint" />
        ) : badge ? (
          <Badge color={badge.color} variant="light">
            {badge.label}
          </Badge>
        ) : null
      }
    >
      {state === 'running' && (
        <Stack gap="sm">
          <Text size="sm">
            Claude connects to this gateway here. The line from your agent key
            sets this up for you.
          </Text>
          <SecretOnce variant="field" title="MCP URL" label="MCP URL" value={url} />
        </Stack>
      )}
      {state === 'not-running' && (
        <Text size="sm">
          This gateway is not running its agent host, so an assistant has
          nowhere to connect yet. The host runs when the gateway is deployed
          with the agent add-on; until then, an agent key has no endpoint to
          use.
        </Text>
      )}
      {state === 'remote' && (
        <Text size="sm">
          This console is open through a remote connection, which carries the
          console only. An assistant connects to the gateway&apos;s own address
          on the site network, at /mcp, when the gateway runs its agent host.
        </Text>
      )}
    </InfoCard>
  )
}

/**
 * Connect an agent: where Claude connects to this gateway, and the signed-in
 * person's own agent key, which lets Claude use the gateway as them. Every
 * role has a key of its own, so every role sees the page; the gate stays for
 * a gateway that does not serve agent keys, where the page says why.
 */
export function ConnectAgent(): ReactElement | null {
  const canConnect = useCan(CONNECT_AGENT_OPERATION)
  if (!canConnect) {
    return (
      <RoleRestrictionNotice operation={CONNECT_AGENT_OPERATION}>
        Each person makes their own agent key here.
      </RoleRestrictionNotice>
    )
  }
  return (
    <Stack gap="lg">
      <Text size="sm" c="dimmed">
        Your agent key lets Claude use this gateway as you, with your role. You
        have one key; use it on each of your computers.
      </Text>
      <EndpointCard />
      <MyAgentKeyCard />
    </Stack>
  )
}
