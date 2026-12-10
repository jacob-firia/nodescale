// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import { describe, expect, it } from 'vitest'

import { claudeAddLine, shellFor } from './agent-token.rules'

// The gateway address and server name the demo-agent-key-created board draws, and a key of a
// signed token's shape (base64url parts joined by dots). A real-looking token here would trip the
// secret scan.
const BOARD_URL = 'http://192.168.1.20:8787/mcp'
const BOARD_NAME = 'nodescale-north-warehouse'
const BOARD_KEY = 'eyJhbGciOiJFZERTQSJ9.board-key.signature'

describe('claudeAddLine', () => {
  it('removes any earlier entry, then adds the gateway at user scope under the served name, as the board draws it', () => {
    expect(claudeAddLine(BOARD_URL, BOARD_KEY, BOARD_NAME)).toBe(
      'claude mcp remove -s user nodescale-north-warehouse 2>/dev/null; ' +
        'claude mcp add --transport http -s user nodescale-north-warehouse http://192.168.1.20:8787/mcp ' +
        `--header "Authorization: Bearer ${BOARD_KEY}"`
    )
  })

  it("sends the remove step's error to $null in PowerShell, and nothing else changes", () => {
    expect(claudeAddLine(BOARD_URL, BOARD_KEY, BOARD_NAME, 'powershell')).toBe(
      'claude mcp remove -s user nodescale-north-warehouse 2>$null; ' +
        'claude mcp add --transport http -s user nodescale-north-warehouse http://192.168.1.20:8787/mcp ' +
        `--header "Authorization: Bearer ${BOARD_KEY}"`
    )
  })

  it('takes any name of 1 to 32 lower-case letters, digits and dashes', () => {
    for (const name of ['nodescale', 'a', 'x'.repeat(32), 'abcdefghijklmnop-cold-storage-no']) {
      expect(claudeAddLine(BOARD_URL, BOARD_KEY, name)).toContain(
        ` -s user ${name} ${BOARD_URL} `
      )
    }
  })

  it('refuses a name with a space, a quote, a shell character, a capital or 33 characters', () => {
    for (const name of [
      'nodescale north',
      "nodescale-o'hare",
      'nodescale-"x"',
      'nodescale;id',
      'nodescale-$(id)',
      'NodeScale',
      'x'.repeat(33),
      '',
    ]) {
      expect(() => claudeAddLine(BOARD_URL, BOARD_KEY, name)).toThrow()
    }
  })

  it('refuses an address or a key holding anything a shell would read', () => {
    for (const url of [
      'http://gw$(id).local/mcp',
      'http://gw.local/mcp;id',
      "http://gw.local/m'cp",
      'http://gw.local/mcp?a=1&b=2',
    ]) {
      expect(() => claudeAddLine(url, BOARD_KEY, BOARD_NAME)).toThrow()
    }
    // A character the address parser encodes reaches the line inert.
    expect(
      claudeAddLine('http://gw.local/`id`', BOARD_KEY, BOARD_NAME)
    ).toContain('http://gw.local/%60id%60 ')
    for (const key of ['a"b', 'a b', 'a;id', '$(id)', '']) {
      expect(() => claudeAddLine(BOARD_URL, key, BOARD_NAME)).toThrow()
    }
  })
})

describe('shellFor', () => {
  it('is PowerShell when the browser says Windows, else a POSIX shell', () => {
    expect(
      shellFor(
        'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/130 Safari/537.36'
      )
    ).toBe('powershell')
    expect(
      shellFor(
        'Mozilla/5.0 (Macintosh; Intel Mac OS X 14_6) AppleWebKit/605.1.15 Safari/605.1.15'
      )
    ).toBe('posix')
    expect(shellFor('Mozilla/5.0 (X11; Linux x86_64) Firefox/131.0')).toBe(
      'posix'
    )
  })
})
