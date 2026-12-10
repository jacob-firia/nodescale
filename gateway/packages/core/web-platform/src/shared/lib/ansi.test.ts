// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import { describe, expect, it } from 'vitest'

import { parseAnsiSegments } from './ansi'

const HL = '\x1b[97;100m'
const RESET = '\x1b[0m'

describe('parseAnsiSegments', () => {
  it('returns a single non-highlight segment for plain text', () => {
    expect(parseAnsiSegments('vBat            25.566')).toEqual([
      { text: 'vBat            25.566', highlight: false },
    ])
  })

  it('returns an empty array for empty input', () => {
    expect(parseAnsiSegments('')).toEqual([])
  })

  it('tags a single highlighted value and the runs around it', () => {
    expect(parseAnsiSegments(`  batSocSet       [${HL}255${RESET}]\r\n`)).toEqual([
      { text: '  batSocSet       [', highlight: false },
      { text: '255', highlight: true },
      { text: ']\r\n', highlight: false },
    ])
  })

  it('handles multiple highlights in one string (pwr output shape)', () => {
    const input = `iChgSet ${HL}1.000${RESET} enChg ${HL}true${RESET}`
    expect(parseAnsiSegments(input)).toEqual([
      { text: 'iChgSet ', highlight: false },
      { text: '1.000', highlight: true },
      { text: ' enChg ', highlight: false },
      { text: 'true', highlight: true },
    ])
  })

  it('treats a reset with no prior highlight as a no-op', () => {
    expect(parseAnsiSegments(`abc${RESET}def`)).toEqual([
      { text: 'abc', highlight: false },
      { text: 'def', highlight: false },
    ])
  })

  it('keeps the trailing run highlighted when the reset is missing', () => {
    expect(parseAnsiSegments(`x${HL}y`)).toEqual([
      { text: 'x', highlight: false },
      { text: 'y', highlight: true },
    ])
  })

  it('strips an unknown SGR code without changing highlight state', () => {
    expect(parseAnsiSegments('red \x1b[31mtext\x1b[0m here')).toEqual([
      { text: 'red ', highlight: false },
      { text: 'text', highlight: false },
      { text: ' here', highlight: false },
    ])
  })

  it('never emits escape bytes in any segment text', () => {
    const segments = parseAnsiSegments(`a${HL}b${RESET}c\x1b[31md`)
    for (const seg of segments) {
      expect(seg.text).not.toContain('\x1b')
    }
  })
})
