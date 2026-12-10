// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import { describe, expect, it } from 'vitest'

import { minimumRole } from '../../../shared/lib/roles'
import {
  CONNECT_AGENT_OPERATION,
  endpointState,
  mcpUrl,
} from './connect-agent.rules'

describe('mcpUrl', () => {
  it('puts /mcp on the console origin', () => {
    expect(mcpUrl('https://gateway.local')).toBe('https://gateway.local/mcp')
    expect(mcpUrl('http://192.168.1.20:8080/')).toBe(
      'http://192.168.1.20:8080/mcp'
    )
  })
})

describe('endpointState', () => {
  it('is running only when a request with no token is refused for a bearer token', () => {
    expect(endpointState(401, 'Bearer')).toBe('running')
    expect(endpointState(401, 'Bearer realm="gateway"')).toBe('running')
  })

  it('is not running for no route, another challenge, or a page answering the path', () => {
    expect(endpointState(404, null)).toBe('not-running')
    expect(endpointState(401, 'Basic')).toBe('not-running')
    expect(endpointState(401, null)).toBe('not-running')
    expect(endpointState(200, null)).toBe('not-running')
  })
})

describe('the page gate', () => {
  it('is reading your own agent key, which every role may do', () => {
    expect(CONNECT_AGENT_OPERATION).toBe('GET /api/v1/me/agent-key')
    expect(minimumRole(CONNECT_AGENT_OPERATION)).toBe('viewer')
  })
})
