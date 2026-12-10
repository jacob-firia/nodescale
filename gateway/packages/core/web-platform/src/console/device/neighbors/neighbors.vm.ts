// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * The node's neighbor table, read from its `nb` command. Pure: the parser and
 * the display rows live here so the card only renders and the parsing is
 * unit-testable in the node tier.
 *
 * On Wi-SUN the firmware prints (lines end `\r\n`; the first may be preceded
 * by one):
 *
 *   Neighbors: 2; dBm: rsl in/out smoothed, rssi last packet
 *     type    MAC                      rank   etx  rslIn rslOut  rssi  life s
 *     parent  00:00:5E:EF:10:00:00:01    256   128    -62    -60    -61     120
 *     child   00:00:5E:EF:10:00:00:02      -     -      -      -    -70    3600
 *
 * `-` is a value the node does not know. With no neighbors only the first line
 * is printed.
 *
 * On Thread `nb` is OpenThread's `neighbor table`, run on the node's Thread radio:
 *
 *   | Role | RLOC16 | Age | Avg RSSI | Last RSSI | LQ In |R|D|N| Extended MAC     | Version |
 *   +------+--------+-----+----------+-----------+-------+-+-+-+------------------+---------+
 *   |   R  | 0x1400 |   1 |      -56 |       -57 |     3 |1|1|1| 0200000000000001 |       5 |
 *   Done
 *
 * Its columns are read by their header, so a release that adds or reorders
 * some still parses. A node on no network prints `no network (...)`. Anything
 * else (a firmware that formats it differently, a truncated reply) is
 * `unparsed`, and the card shows the raw text rather than a wrong table.
 */

const DASH = '—'

export type NeighborType = 'parent' | 'alt' | 'child'

export interface MeshNeighbor {
  readonly type: NeighborType
  /** EUI-64, colon-separated as the node prints it. */
  readonly mac: string
  /** RPL rank; null when the node does not know it (a child has none). */
  readonly rank: number | null
  readonly etx: number | null
  /** Smoothed received signal level, into the node and back out (dBm). */
  readonly rslInDbm: number | null
  readonly rslOutDbm: number | null
  /** RSSI of the last packet heard from the neighbor (dBm). */
  readonly rssiDbm: number | null
  readonly lifetimeS: number | null
}

/** One row of OpenThread's neighbor table. */
export interface ThreadNeighbor {
  readonly role: 'router' | 'child'
  /** As the node prints it, `0x1400`. */
  readonly rloc16: string
  /** Seconds since the neighbor was last heard. */
  readonly ageS: number
  readonly avgRssiDbm: number
  readonly lastRssiDbm: number
  /** Link quality in, 0 to 3; null when this OpenThread does not print it. */
  readonly lqIn: number | null
  /** Extended (MAC) address, 16 hex digits. */
  readonly extAddr: string
}

export type NeighborReport =
  | { readonly kind: 'neighbors'; readonly neighbors: readonly MeshNeighbor[] }
  | {
      readonly kind: 'thread-neighbors'
      readonly neighbors: readonly ThreadNeighbor[]
    }
  | { readonly kind: 'no-network' }
  | { readonly kind: 'unparsed'; readonly raw: string }

const COUNT_RE = /^Neighbors:\s*(\d+)\s*;/
const MAC_RE = /^[0-9A-F]{2}(?::[0-9A-F]{2}){7}$/i
const NEIGHBOR_TYPES: readonly string[] = ['parent', 'alt', 'child']

/** `-` is unknown; anything that is neither it nor an integer fails the row. */
function field(token: string): number | null | undefined {
  if (token === '-') return null
  return /^-?\d+$/.test(token) ? Number(token) : undefined
}

function parseRow(line: string): MeshNeighbor | null {
  const tokens = line.trim().split(/\s+/)
  if (tokens.length !== 8) return null
  const [type, mac, ...rest] = tokens as [string, string, ...string[]]
  if (!NEIGHBOR_TYPES.includes(type) || !MAC_RE.test(mac)) return null
  const values = rest.map(field)
  if (values.some(v => v === undefined)) return null
  const [rank, etx, rslIn, rslOut, rssi, life] = values as (number | null)[]
  return {
    type: type as NeighborType,
    mac: mac.toUpperCase(),
    rank: rank ?? null,
    etx: etx ?? null,
    rslInDbm: rslIn ?? null,
    rslOutDbm: rslOut ?? null,
    rssiDbm: rssi ?? null,
    lifetimeS: life ?? null,
  }
}

function cells(line: string): string[] {
  return line
    .trim()
    .replace(/^\||\|$/g, '')
    .split('|')
    .map(c => c.trim())
}

const INT_RE = /^-?\d+$/

/** OpenThread's `neighbor table`: null when it is not one. */
function parseThreadTable(lines: readonly string[]): NeighborReport | null {
  const at = lines.findIndex(
    l => l.trim().startsWith('|') && /\bRLOC16\b/.test(l) && /\bRole\b/.test(l)
  )
  if (at < 0) return null
  const header = cells(lines[at]!)
  const col = (name: string): number => header.indexOf(name)
  const role = col('Role')
  const rloc = col('RLOC16')
  const age = col('Age')
  const avg = col('Avg RSSI')
  const last = col('Last RSSI')
  const lq = col('LQ In')
  const mac = col('Extended MAC')
  if ([role, rloc, age, avg, last, mac].some(i => i < 0)) return null

  const neighbors: ThreadNeighbor[] = []
  for (const line of lines.slice(at + 1)) {
    const t = line.trim()
    if (t.startsWith('+')) continue
    if (!t.startsWith('|')) break // `Done`, or the end
    const c = cells(t)
    if (c.length !== header.length) return null
    const nums = [c[age]!, c[avg]!, c[last]!]
    if (
      !['R', 'C'].includes(c[role]!) ||
      !/^0x[0-9a-f]{4}$/i.test(c[rloc]!) ||
      !/^[0-9a-f]{16}$/i.test(c[mac]!) ||
      nums.some(n => !INT_RE.test(n)) ||
      (lq >= 0 && !INT_RE.test(c[lq]!))
    ) {
      return null
    }
    neighbors.push({
      role: c[role] === 'R' ? 'router' : 'child',
      rloc16: c[rloc]!.toLowerCase(),
      ageS: Number(c[age]),
      avgRssiDbm: Number(c[avg]),
      lastRssiDbm: Number(c[last]),
      lqIn: lq >= 0 ? Number(c[lq]) : null,
      extAddr: c[mac]!.toLowerCase(),
    })
  }
  return { kind: 'thread-neighbors', neighbors }
}

/** Read the `nb` command's output into a neighbor report. */
export function parseNeighborReport(output: string): NeighborReport {
  const unparsed: NeighborReport = { kind: 'unparsed', raw: output }
  const lines = output
    .split(/\r?\n|\r/)
    .map(l => l.trimEnd())
    .filter(l => l.trim() !== '')

  if (lines.some(l => /^no network\b/.test(l.trim()))) {
    return { kind: 'no-network' }
  }

  const thread = parseThreadTable(lines)
  if (thread) return thread

  const at = lines.findIndex(l => COUNT_RE.test(l.trim()))
  if (at < 0) return unparsed
  const count = Number(COUNT_RE.exec(lines[at]!.trim())![1])
  if (count === 0) return { kind: 'neighbors', neighbors: [] }

  const header = lines[at + 1]?.trim() ?? ''
  if (!header.startsWith('type')) return unparsed

  const rows = lines.slice(at + 2, at + 2 + count).map(parseRow)
  if (rows.length !== count || rows.some(r => r === null)) return unparsed
  return { kind: 'neighbors', neighbors: rows as MeshNeighbor[] }
}

// ── Display ──────────────────────────────────────────────────────────────────

export interface NeighborRowVm {
  readonly key: string
  readonly type: string
  readonly mac: string
  readonly rank: string
  readonly etx: string
  readonly rslIn: string
  readonly rslOut: string
  readonly rssi: string
  readonly lifetime: string
}

const TYPE_LABELS: Record<NeighborType, string> = {
  parent: 'Parent',
  alt: 'Alternate',
  child: 'Child',
}

function num(value: number | null): string {
  return value === null ? DASH : String(value)
}

export interface ThreadNeighborRowVm {
  readonly key: string
  readonly role: string
  readonly rloc16: string
  readonly extAddr: string
  readonly avgRssi: string
  readonly lastRssi: string
  readonly lqIn: string
  readonly age: string
}

/** One table row per Thread neighbor. */
export function toThreadNeighborRows(
  neighbors: readonly ThreadNeighbor[]
): ThreadNeighborRowVm[] {
  return neighbors.map((n, i) => ({
    key: `${n.extAddr}-${i}`,
    role: n.role === 'router' ? 'Router' : 'Child',
    rloc16: n.rloc16,
    extAddr: n.extAddr,
    avgRssi: String(n.avgRssiDbm),
    lastRssi: String(n.lastRssiDbm),
    lqIn: num(n.lqIn),
    age: String(n.ageS),
  }))
}

/** One table row per neighbor; unknown values are em dashes. */
export function toNeighborRows(
  neighbors: readonly MeshNeighbor[]
): NeighborRowVm[] {
  return neighbors.map((n, i) => ({
    key: `${n.mac}-${i}`,
    type: TYPE_LABELS[n.type],
    mac: n.mac,
    rank: num(n.rank),
    etx: num(n.etx),
    rslIn: num(n.rslInDbm),
    rslOut: num(n.rslOutDbm),
    rssi: num(n.rssiDbm),
    lifetime: num(n.lifetimeS),
  }))
}
