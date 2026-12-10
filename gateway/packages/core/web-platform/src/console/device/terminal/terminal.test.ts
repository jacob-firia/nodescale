// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import { describe, expect, it } from 'vitest'

import {
  QUICK_COMMANDS,
  normalizeOutput,
  pushHistory,
  stepHistory,
  terminalBanner,
} from './terminal.rules'

describe('command history', () => {
  const history = pushHistory(pushHistory([], 'net'), 'nb') // newest first

  it('keeps the newest command first', () => {
    expect(history).toEqual(['nb', 'net'])
  })

  it('walks back with Up and stops at the oldest', () => {
    const one = stepHistory(history, -1, 'up')
    expect(one).toEqual({ index: 0, input: 'nb' })
    const two = stepHistory(history, one!.index, 'up')
    expect(two).toEqual({ index: 1, input: 'net' })
    expect(stepHistory(history, two!.index, 'up')).toEqual({
      index: 1,
      input: 'net',
    })
  })

  it('walks forward with Down to an empty line', () => {
    expect(stepHistory(history, 1, 'down')).toEqual({ index: 0, input: 'nb' })
    expect(stepHistory(history, 0, 'down')).toEqual({ index: -1, input: '' })
    expect(stepHistory(history, -1, 'down')).toEqual({ index: -1, input: '' })
  })

  it('does nothing on Up with no history', () => {
    expect(stepHistory([], -1, 'up')).toBeNull()
  })
})

describe('QUICK_COMMANDS', () => {
  it("covers the firmware's everyday commands", () => {
    expect(QUICK_COMMANDS.map(c => c.command)).toEqual([
      '?',
      'net',
      'nb',
      'mem',
      'dm',
      'app',
    ])
  })
})

describe('normalizeOutput', () => {
  it("turns the firmware's CRLF into LF and drops its opening break", () => {
    expect(normalizeOutput('\r\nNeighbors: 0\r\nnext')).toBe(
      'Neighbors: 0\nnext'
    )
    expect(normalizeOutput('plain')).toBe('plain')
  })
})

describe('QUICK_COMMANDS', () => {
  it('names every quick command in words, not by its acronym', () => {
    expect(QUICK_COMMANDS.map(q => q.label)).toEqual([
      'Help',
      'Network',
      'Neighbors',
      'Memory',
      'Data model',
      'App status',
    ])
  })
})

describe('terminalBanner', () => {
  const device = { deviceName: 'Cold Storage A', deviceId: 'env-cold-a' }

  it('opens with the node, the gateway it is reached through, and what to expect', () => {
    expect(
      terminalBanner({ ...device, gateway: 'gateway-01', isOnline: true })
    ).toEqual([
      'Connected to Cold Storage A (env-cold-a) through gateway-01.',
      'Commands go straight to the node; a reply can take a few seconds over the mesh.',
    ])
  })

  it('says "this gateway" when the hostname is not known', () => {
    expect(
      terminalBanner({ ...device, gateway: null, isOnline: true })[0]
    ).toBe('Connected to Cold Storage A (env-cold-a) through this gateway.')
  })

  it('says the node is offline instead of connected', () => {
    expect(
      terminalBanner({ ...device, gateway: 'gateway-01', isOnline: false })
    ).toEqual([
      'Cold Storage A (env-cold-a) is offline; gateway-01 has not heard from it lately.',
      'Commands are off until it is back on the mesh.',
    ])
  })
})
