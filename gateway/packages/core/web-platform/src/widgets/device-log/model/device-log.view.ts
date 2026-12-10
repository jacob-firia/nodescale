// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * What the device log card shows, from the gateway's answer: one row per
 * record (newest first, as the gateway sends them), a "records lost" row where
 * the node's ring overwrote records the gateway never read, and a one-line
 * footer on the reader.
 */

import { Timestamp } from '../../../shared/lib/timestamp'

import type {
  NodeLogReaderStatus,
  NodeLogRecord,
  NodeLogResponse,
} from '../../../shared/api/generated/types.gen'

/** A level's badge: the gateway's word and a colour, worst first. */
const LEVEL_COLORS: Readonly<Record<string, string>> = {
  CRITICAL: 'red',
  ERROR: 'orange',
  WARNING: 'yellow',
}

export interface DeviceLogRecordRow {
  readonly kind: 'record'
  readonly key: string
  readonly level: string
  readonly levelColor: string
  readonly source: string
  /** The node's clock in the site timezone, or "uptime 12m 3s" for a boot the gateway did not see. */
  readonly when: string
  /** "Received 12:04:31 10/20/2026": when the gateway read it. */
  readonly receivedTitle: string
  /** The decoded line; null when the gateway's dictionary has no format for the token. */
  readonly text: string | null
  /** For an undecoded record: its token and raw arguments, in hex. */
  readonly raw: string
  readonly truncated: boolean
  /** Other decodings of a token two formats share; empty for most records. */
  readonly alternatives: readonly string[]
}

export interface DeviceLogLostRow {
  readonly kind: 'lost'
  readonly key: string
  /** "3 records lost". */
  readonly label: string
}

export type DeviceLogRow = DeviceLogRecordRow | DeviceLogLostRow

/** `12m 3s`, `2h 5m`, `3d 4h`, `45s`: the two largest units of an uptime. */
export function formatUptimeMs(ms: number): string {
  const total = Math.max(0, Math.floor(ms / 1000))
  const days = Math.floor(total / 86_400)
  const hours = Math.floor((total % 86_400) / 3_600)
  const minutes = Math.floor((total % 3_600) / 60)
  const seconds = total % 60
  if (days > 0) return `${days}d ${hours}h`
  if (hours > 0) return `${hours}h ${minutes}m`
  if (minutes > 0) return `${minutes}m ${seconds}s`
  return `${seconds}s`
}

function recordKey(record: NodeLogRecord): string {
  return `${record.ringId}:${record.seq}`
}

function toRecordRow(record: NodeLogRecord): DeviceLogRecordRow {
  return {
    kind: 'record',
    key: recordKey(record),
    level: record.level,
    levelColor: LEVEL_COLORS[record.level] ?? 'gray',
    source: record.source,
    when:
      record.time !== null
        ? record.time.format('absolute')
        : `uptime ${formatUptimeMs(record.uptimeMs)}`,
    receivedTitle: `Received ${record.receivedAt.format('absolute')}`,
    text: record.text,
    raw: record.argsHex ? `${record.token} ${record.argsHex}` : record.token,
    truncated: record.truncated,
    alternatives: record.alternatives,
  }
}

/**
 * The card's rows. Records arrive newest first; `lostBefore` counts records
 * the node overwrote before this one, so its marker goes just below it, between
 * it and the older record the gateway did read.
 */
export function toDeviceLogRows(
  records: readonly NodeLogRecord[]
): DeviceLogRow[] {
  const rows: DeviceLogRow[] = []
  for (const record of records) {
    rows.push(toRecordRow(record))
    if (record.lostBefore > 0) {
      rows.push({
        kind: 'lost',
        key: `${recordKey(record)}:lost`,
        label: `${record.lostBefore} record${record.lostBefore === 1 ? '' : 's'} lost`,
      })
    }
  }
  return rows
}

export interface DeviceLogFooter {
  /** "Last checked Nov 16, 2026, 10:34:20 AM", and the failures when there are any. */
  readonly line: string
  /** "4 reads · 1 failed · 142 formats": the reader's counts, for a tooltip. */
  readonly detail: string
}

/**
 * The footer: when the reader last checked the node, as a date and time, so
 * it reads the same in a screenshot as on screen; failed reads beside it,
 * since they explain an empty log; the counts behind them on hover. With no
 * reader (the gateway stores logs but does not read nodes), it says so.
 */
export function toDeviceLogFooter(
  reader: NodeLogReaderStatus | null,
  formats: number,
  now: number = Date.now()
): DeviceLogFooter {
  const formatsText = `${formats} format${formats === 1 ? '' : 's'}`
  if (!reader) {
    return { line: 'The gateway is not reading node logs', detail: formatsText }
  }
  const failed = `${reader.lgetFailures} failed`
  const checked =
    reader.lastCheckAgoSec === null
      ? 'Not checked yet'
      : `Last checked ${new Timestamp(now - reader.lastCheckAgoSec * 1000).format('datetime')}`
  return {
    line: reader.lgetFailures > 0 ? `${checked} · ${failed}` : checked,
    detail: [
      `${reader.lgets} read${reader.lgets === 1 ? '' : 's'}`,
      failed,
      formatsText,
    ].join(' · '),
  }
}

export interface DeviceLogViewModel {
  readonly rows: readonly DeviceLogRow[]
  readonly isEmpty: boolean
  readonly footer: DeviceLogFooter
}

export function toDeviceLogViewModel(
  response: NodeLogResponse,
  now: number = Date.now()
): DeviceLogViewModel {
  return {
    rows: toDeviceLogRows(response.records),
    isEmpty: response.records.length === 0,
    footer: toDeviceLogFooter(response.reader, response.formats, now),
  }
}
