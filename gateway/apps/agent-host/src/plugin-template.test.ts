// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * The agent plugin's connection template. Its target is one value, the
 * gateway's MCP URL, which the user gives and which has no default: pointing
 * the plugin somewhere else is setting that value, never editing the entry.
 * The token is the other value, kept in the credential store.
 */
import { describe, expect, it } from 'vitest'

import {
  placeholders,
  pluginOptions,
  pluginServers,
  resolve,
  resolvedServer,
} from './plugin-template.testing.js'

describe("the agent plugin's MCP entry", () => {
  it('is one Streamable HTTP server, nodescale', () => {
    const servers = pluginServers()
    expect(Object.keys(servers)).toEqual(['nodescale'])
    expect(servers['nodescale']?.type).toBe('http')
  })

  it('takes its whole target from one option, required and empty by default', () => {
    expect(pluginServers()['nodescale']?.url).toBe('${user_config.gateway_url}')
    const url = pluginOptions()['gateway_url']
    expect(url?.required).toBe(true)
    expect(url).not.toHaveProperty('default')
    expect(url?.sensitive).not.toBe(true)
  })

  it('sends the token as a bearer header from a sensitive option', () => {
    expect(pluginServers()['nodescale']?.headers).toEqual({
      Authorization: 'Bearer ${user_config.agent_token}',
    })
    const token = pluginOptions()['agent_token']
    expect(token?.sensitive).toBe(true)
    expect(token?.required).toBe(true)
    expect(token).not.toHaveProperty('default')
  })

  it('declares every option it uses and uses every option it declares', () => {
    const server = pluginServers()['nodescale']
    const used = new Set([
      ...placeholders(server?.url ?? ''),
      ...Object.values(server?.headers ?? {}).flatMap(placeholders),
    ])
    expect([...used].sort()).toEqual(Object.keys(pluginOptions()).sort())
  })

  it('connects wherever the one value points', () => {
    for (const target of [
      'https://gateway.example/mcp',
      'http://127.0.0.1:8080/mcp',
    ]) {
      const { url, headers } = resolvedServer('nodescale', {
        gateway_url: target,
        agent_token: 'tok',
      })
      expect(url.href).toBe(new URL(target).href)
      expect(headers).toEqual({ Authorization: 'Bearer tok' })
    }
  })

  it('refuses to build an entry with a value missing', () => {
    expect(() => resolve('${user_config.gateway_url}', {})).toThrow(
      /gateway_url/
    )
  })
})
