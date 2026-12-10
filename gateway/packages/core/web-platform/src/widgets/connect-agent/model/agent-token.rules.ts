// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * The line a person pastes into a terminal to add this gateway to Claude
 * Code. Nothing in it comes from what a person typed: the address is the
 * console's own, and the key and the server's name are the gateway's; each is
 * checked against the characters a shell reads specially before it goes in.
 */

/**
 * The line a person pastes once into a terminal to add this gateway to Claude
 * Code, with their agent key in its Authorization header. It removes any entry
 * of the same name first (its error, when there is none, goes nowhere), so
 * pasting it again on the same computer replaces the entry instead of failing,
 * and it adds at user scope, so Claude finds the gateway in every folder.
 *
 * The name is the one the gateway served with the key (its product's prefix
 * and its site's name, at most 32 characters), so every computer that pastes a
 * line for this gateway keeps it under the same name. Nothing a person wrote
 * reaches the shell: a name other than lower-case letters, digits and dashes,
 * and an address with any character a shell reads specially, are refused
 * rather than quoted.
 */
export function claudeAddLine(
  url: string,
  key: string,
  name: string,
  shell: AgentShell = 'posix'
): string {
  const href = new URL(url).href
  if (!SAFE_URL.test(href)) {
    throw new Error(`This address cannot go in a terminal line: ${href}`)
  }
  if (!SAFE_KEY.test(key)) {
    throw new Error('This key cannot go in a terminal line.')
  }
  if (!SAFE_NAME.test(name)) {
    throw new Error(`This name cannot go in a terminal line: ${name}`)
  }
  const discard = shell === 'powershell' ? '2>$null' : '2>/dev/null'
  return (
    `claude mcp remove -s user ${name} ${discard}; ` +
    `claude mcp add --transport http -s user ${name} ${href} --header "Authorization: Bearer ${key}"`
  )
}

/** The shell a pasted line runs in: PowerShell on Windows, else a POSIX shell. */
export type AgentShell = 'posix' | 'powershell'

/** Characters a URL may keep in the line: none of them is special to bash or PowerShell. */
const SAFE_URL = /^[A-Za-z0-9:/.[\]_~%-]+$/
/** A key is a signed token: base64url parts joined by dots. */
const SAFE_KEY = /^[A-Za-z0-9_-]+(\.[A-Za-z0-9_-]+)*$/
/** A server name: what the gateway serves, 1 to 32 lower-case letters, digits and dashes. */
const SAFE_NAME = /^[a-z0-9-]{1,32}$/

/** Which shell the person's computer pastes into, from the browser's user agent. */
export function shellFor(userAgent: string): AgentShell {
  return /Windows/.test(userAgent) ? 'powershell' : 'posix'
}
