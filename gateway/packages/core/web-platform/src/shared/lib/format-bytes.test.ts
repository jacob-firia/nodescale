// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import { describe, test, expect } from 'vitest'
import { formatBytes } from './format-bytes'

describe('formatBytes', () => {
  test('null returns N/A', () => expect(formatBytes(null)).toBe('N/A'))
  test('zero bytes', () => expect(formatBytes(0)).toBe('0 B'))
  test('bytes under 1KB', () => expect(formatBytes(500)).toBe('500 B'))
  test('exactly 1KB', () => expect(formatBytes(1024)).toBe('1.0 KB'))
  test('kilobytes', () => expect(formatBytes(2048)).toBe('2.0 KB'))
  test('exactly 1MB', () => expect(formatBytes(1048576)).toBe('1.0 MB'))
  test('megabytes', () => expect(formatBytes(5242880)).toBe('5.0 MB'))
})
