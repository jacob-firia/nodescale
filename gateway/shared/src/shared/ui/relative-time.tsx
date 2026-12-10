// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import { useEffect, useState } from 'react'
import type { Timestamp } from '../lib/timestamp'

interface RelativeTimeProps {
  ts: Timestamp
  /** Tick interval in milliseconds. Defaults to 60 seconds. */
  interval?: number
}

/**
 * Live-ticking relative-time display ("5m ago", "2h ago").
 *
 * Re-evaluates at `interval` (default 60 s). For a non-ticking snapshot,
 * call `ts.relative()` directly.
 */
export function RelativeTime({
  ts,
  interval = 60_000,
}: RelativeTimeProps): React.ReactElement {
  const [, setTick] = useState(0)

  useEffect(() => {
    const id = setInterval(() => setTick(n => n + 1), interval)
    return () => clearInterval(id)
  }, [interval])

  return <>{ts.relative()}</>
}
