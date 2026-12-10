// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useRef,
  useState,
  type ReactNode,
} from 'react'
import type { FreshnessEntry, FreshnessSource } from './freshness.types'
import { computeFreshnessEntry } from './freshness.rules'

// ─── Internal types ──────────────────────────────────────────────

interface SourceRecord {
  source: FreshnessSource
  refCount: number
}

interface FreshnessContextValue {
  register: (source: FreshnessSource) => void
  unregister: (key: string) => void
  update: (source: FreshnessSource) => void
}

interface FreshnessState {
  entries: readonly FreshnessEntry[]
}

// ─── Contexts ────────────────────────────────────────────────────

const FreshnessRegContext = createContext<FreshnessContextValue | null>(null)
export const FreshnessStateContext = createContext<FreshnessState>({
  entries: [],
})

// ─── Provider ────────────────────────────────────────────────────

export function FreshnessProvider({ children }: { children: ReactNode }) {
  const sourcesRef = useRef(new Map<string, SourceRecord>())
  const [tick, setTick] = useState(0)

  const recompute = useCallback(() => {
    setTick(t => t + 1)
  }, [])

  const register = useCallback(
    (source: FreshnessSource) => {
      const map = sourcesRef.current
      const existing = map.get(source.key)
      if (existing) {
        existing.refCount += 1
        existing.source = source
      } else {
        map.set(source.key, { source, refCount: 1 })
      }
      recompute()
    },
    [recompute]
  )

  const unregister = useCallback(
    (key: string) => {
      const map = sourcesRef.current
      const existing = map.get(key)
      if (!existing) return
      existing.refCount -= 1
      if (existing.refCount <= 0) {
        map.delete(key)
      }
      recompute()
    },
    [recompute]
  )

  const update = useCallback(
    (source: FreshnessSource) => {
      const existing = sourcesRef.current.get(source.key)
      if (!existing) return
      existing.source = source
      recompute()
    },
    [recompute]
  )

  const regValue = useMemo(
    () => ({ register, unregister, update }),
    [register, unregister, update]
  )

  // 1-second tick to keep age labels counting up between server observations.
  useEffect(() => {
    const id = setInterval(recompute, 1000)
    return () => clearInterval(id)
  }, [recompute])

  const state = useMemo<FreshnessState>(() => {
    const now = Date.now()
    const entries = Array.from(sourcesRef.current.values()).map(r =>
      computeFreshnessEntry(r.source, now)
    )
    return { entries }
    // eslint-disable-next-line react-hooks/exhaustive-deps -- tick drives recomputation
  }, [tick])

  return (
    <FreshnessRegContext.Provider value={regValue}>
      <FreshnessStateContext.Provider value={state}>
        {children}
      </FreshnessStateContext.Provider>
    </FreshnessRegContext.Provider>
  )
}

// ─── Hooks ───────────────────────────────────────────────────────

/**
 * Register one freshness source for as long as the calling component is
 * mounted. Pass `null` while the underlying query is still loading — an
 * unregistered source shows nothing, which beats a placeholder "Unknown" that
 * flickers into a real value a moment later.
 */
export function useRegisterFreshnessSource(source: FreshnessSource | null) {
  const ctx = useContext(FreshnessRegContext)
  const key = source?.key
  // Track the timestamp by VALUE: Zod mints a fresh Timestamp on every refetch,
  // so depending on the object would re-run this on every poll.
  const observedAtMs = source?.observedAt?.valueOf()
  // The poll schedule is a fresh object on every refetch, so it is tracked
  // field by field for the same reason. Leaving it out of the update gate is
  // not a missed optimisation, it is the bug that hides the whole miss ladder:
  // a device dropping polls changes ONLY these fields until it finally goes
  // offline, so the registry would keep serving the schedule it captured at
  // mount and the dot would jump green straight to red, never showing amber
  // or "Dropped: N/M" — the states the widget exists to show.
  const failedPolls = source?.poll?.failedPolls
  const maxFailedPolls = source?.poll?.maxFailedPolls
  const nextPollAtMs = source?.poll?.nextPollAt?.valueOf()
  const pollIntervalSec = source?.poll?.pollIntervalSec

  // Register/unregister on identity only; field changes go through `update` so
  // a moving timestamp never churns the registry.
  useEffect(() => {
    if (!ctx || !source || !key) return
    ctx.register(source)
    return () => ctx.unregister(key)
    // eslint-disable-next-line react-hooks/exhaustive-deps -- registration keys on presence + key
  }, [ctx, key, source !== null])

  useEffect(() => {
    if (!ctx || !source) return
    ctx.update(source)
    // eslint-disable-next-line react-hooks/exhaustive-deps -- spread for stable primitive deps
  }, [
    ctx,
    key,
    observedAtMs,
    source?.online,
    source?.label,
    source?.detail,
    source?.staleAfterMs,
    source?.drivesDot,
    failedPolls,
    maxFailedPolls,
    nextPollAtMs,
    pollIntervalSec,
  ])
}

export function useFreshness(): FreshnessState {
  return useContext(FreshnessStateContext)
}
