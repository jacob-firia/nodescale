// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/** Gateway answers for the device log card's tests, already parsed. */

import { zNodeLogRecord } from '../../../shared/api/generated/zod.gen'
import type {
  NodeLogReaderStatus,
  NodeLogRecord,
  NodeLogResponse,
} from '../../../shared/api/generated/types.gen'

/** One record as the gateway sends it on the wire (camelCase JSON). */
export function wireRecord(
  overrides: Partial<Record<keyof NodeLogRecord, unknown>> = {}
): Record<string, unknown> {
  return {
    ringId: 7,
    seq: 41,
    level: 'WARNING',
    source: 'core',
    uptimeMs: 723_000,
    time: '2026-10-20T14:03:12Z',
    receivedAt: '2026-10-20T14:03:20Z',
    text: 'net: parent lost, rejoining',
    token: '1a2b3c4d',
    argsHex: null,
    truncated: false,
    lostBefore: 0,
    alternatives: [],
    ...overrides,
  }
}

export function record(
  overrides: Partial<Record<keyof NodeLogRecord, unknown>> = {}
): NodeLogRecord {
  return zNodeLogRecord.parse(wireRecord(overrides))
}

export const READER: NodeLogReaderStatus = {
  ringId: 7,
  cursor: 42,
  lastCheckAgoSec: 12,
  watched: true,
  lgets: 4,
  lgetFailures: 1,
}

export function wireResponse(
  records: readonly Record<string, unknown>[],
  reader: NodeLogReaderStatus | null = READER,
  formats = 142
): Record<string, unknown> {
  return { records, reader, formats }
}

export function response(
  records: readonly NodeLogRecord[],
  reader: NodeLogReaderStatus | null = READER,
  formats = 142
): NodeLogResponse {
  return { records: [...records], reader, formats }
}
