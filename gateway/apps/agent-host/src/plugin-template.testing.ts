// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * The agent plugin's MCP entry (`agent-plugin/.mcp.json`) as Claude Code
 * builds it: every `${user_config.KEY}` replaced by the value the user gave
 * for that option of `.claude-plugin/plugin.json`. The tests use it to check
 * the template's shape and to connect a client built from it.
 */
import { readFileSync } from 'node:fs'

const PLUGIN = new URL('../../../../agent-plugin/', import.meta.url)

export interface PluginOption {
  readonly type: string
  readonly title: string
  readonly description: string
  readonly required?: boolean
  readonly sensitive?: boolean
  readonly default?: unknown
}

export interface PluginServer {
  readonly type: string
  readonly url: string
  readonly headers?: Readonly<Record<string, string>>
}

function readJson(path: string): Record<string, unknown> {
  return JSON.parse(readFileSync(new URL(path, PLUGIN), 'utf8')) as Record<
    string,
    unknown
  >
}

/** The options the user gives when enabling the plugin. */
export function pluginOptions(): Record<string, PluginOption> {
  return (readJson('.claude-plugin/plugin.json')['userConfig'] ?? {}) as Record<
    string,
    PluginOption
  >
}

/** The plugin's MCP servers, unresolved. */
export function pluginServers(): Record<string, PluginServer> {
  return (readJson('.mcp.json')['mcpServers'] ?? {}) as Record<
    string,
    PluginServer
  >
}

const PLACEHOLDER = /\$\{user_config\.([A-Za-z_][A-Za-z0-9_]*)\}/g

/** The option names a string refers to. */
export function placeholders(text: string): string[] {
  return [...text.matchAll(PLACEHOLDER)].map(m => m[1] ?? '')
}

/** A string with each option replaced by its value; an option with no value throws. */
export function resolve(
  text: string,
  values: Readonly<Record<string, string>>
): string {
  return text.replace(PLACEHOLDER, (_, key: string) => {
    const value = values[key]
    if (value === undefined) throw new Error(`no value for user_config.${key}`)
    return value
  })
}

/** One server of the plugin, with the user's values in its URL and headers. */
export function resolvedServer(
  name: string,
  values: Readonly<Record<string, string>>
): { readonly url: URL; readonly headers: Record<string, string> } {
  const server = pluginServers()[name]
  if (!server) throw new Error(`the plugin has no server ${name}`)
  return {
    url: new URL(resolve(server.url, values)),
    headers: Object.fromEntries(
      Object.entries(server.headers ?? {}).map(([k, v]) => [
        k,
        resolve(v, values),
      ])
    ),
  }
}
