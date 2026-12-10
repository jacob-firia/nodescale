// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * useSyncStatus — Unified sync-state hook
 *
 * Polls the backend's GET /properties/sync endpoint to track
 * desired-vs-reported property state. The backend's sync status is the
 * single source of truth; no hook compares values on the client.
 *
 * Also owns the **display value** for each tracked property, delegated to
 * `deriveSyncDisplay` in its write-surface form: a control that the operator
 * just used keeps showing what they asked for, with a marker saying the device
 * has not confirmed it. This hook's callers are all controls, which is why the
 * form is fixed here rather than being a parameter.
 */

import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { useLocation } from 'react-router-dom'
import { Loader } from '@mantine/core'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { toast } from 'sonner'

import { fetchResource } from '../lib/api-client'
import type { z } from 'zod'
import {
  zPropertySyncStatusResponse,
  zPropertySyncInfo,
} from '../api/generated/zod.gen'

/** Inferred from Zod schema to avoid mismatch with generated types */
type PropertySyncStatusResponse = z.output<typeof zPropertySyncStatusResponse>
type PropertySyncInfo = z.output<typeof zPropertySyncInfo>
import { nodeKeys } from '../../entities/node/api/node.keys'
import { deviceKeys } from '../../entities/device/api/device.keys'
import { getSyncInvalidationKeys } from '../lib/sync-invalidation-registry'
import { syncStatusKeys } from '../lib/sync-status.keys'
import { derivePageSegment, propertyKey } from '../lib/sync-status.utils'
import { deriveSyncDisplay, type SyncMarker } from '../lib/sync-status.derive'

// ---------------------------------------------------------------------------
// Types
// ---------------------------------------------------------------------------

export interface SyncProperty {
  featureSet: string
  property: string
}

export interface DisplayValue<T = unknown> {
  readonly value: T
  /**
   * What to say about the value beside it — null when the backend is not
   * tracking the property at all, which is the one case with nothing to say.
   */
  readonly marker: SyncMarker<T> | null
}

/**
 * Per-episode toast copy. Defaults keep the generic write vocabulary
 * ("Saving X…" / "X confirmed"); a command surface passes verbs that say what
 * the operator actually did ("Identify sent — waiting for the device").
 */
export interface SyncToastCopy {
  readonly saving?: string
  readonly confirmed?: string
}

export interface UseSyncStatusParams {
  readonly nodeId: string | undefined
  readonly properties: SyncProperty[]
  readonly label: string
  readonly timeoutMs?: number
}

export interface UseSyncStatusReturn {
  readonly isSyncing: boolean
  readonly isConfirmed: boolean
  /** True when desired values are set (pre-mutation or syncing) */
  readonly isPending: boolean
  readonly getDisplay: <T = unknown>(
    featureSet: string,
    property: string
  ) => DisplayValue<T>
  readonly error: string | null
  readonly isOffline: boolean
  /** Auto-derived operator context string (e.g. "Control: Output") for event log. */
  readonly source: string
  /** Set optimistic values instantly. Call BEFORE mutation fires. */
  readonly setDesired: (values: Record<string, unknown>) => void
  /** Clear optimistic values without starting sync. Call on mutation failure. */
  readonly clearDesired: () => void
  /** Enable sync polling + show toast. Call in mutation onSuccess. */
  readonly startSync: (
    desiredValues?: Record<string, unknown>,
    options?: SyncToastCopy
  ) => void
  /** Reset local state only. */
  readonly reset: () => void
  readonly resetError: () => void
}

// ---------------------------------------------------------------------------
// Constants
// ---------------------------------------------------------------------------

const DEFAULT_TIMEOUT_MS = 30_000
/**
 * Exported so the regression test that proves polling *stops* on a terminal
 * write can wait a real multiple of the real cadence. A test with its own
 * copy of this number keeps passing after the cadence changes here, which is
 * the one way that test could go quietly useless.
 */
export const POLL_INTERVAL_MS = 2_000

// ---------------------------------------------------------------------------
// Hook
// ---------------------------------------------------------------------------

export function useSyncStatus({
  nodeId,
  properties,
  label,
  timeoutMs = DEFAULT_TIMEOUT_MS,
}: UseSyncStatusParams): UseSyncStatusReturn {
  const queryClient = useQueryClient()
  const location = useLocation()

  const source = useMemo(
    () => `${derivePageSegment(location.pathname)}: ${label}`,
    [location.pathname, label]
  )

  // Whether we are actively polling the sync endpoint
  const [isActive, setIsActive] = useState(false)
  // Local copy of desired values (for optimistic display before first poll)
  const [localDesired, setLocalDesired] = useState<Record<string, unknown>>({})
  // Values the gateway has confirmed, held until the queries the surface
  // actually renders from have caught up.
  //
  // Deliberately not folded into localDesired: that one means "asked for, not
  // yet answered" and is what isPending reports, while this means "answered,
  // not yet visible" — a settled fact waiting on its own source. Reporting it
  // as a write in flight would leave the step controls spinning after their
  // command had already landed.
  const [confirmedHold, setConfirmedHold] = useState<Record<string, unknown>>(
    {}
  )
  // Episode evidence: which watched keys have been *seen unsettled* since this
  // episode's startSync. The sync endpoint deletes a delivered one-shot and
  // keeps a failed one as ERROR until the next write replaces it — so a
  // response snapshotted before our write exists can show absence (reads as
  // "delivered") or a stale ERROR (reads as "failed"). Neither may resolve
  // this episode until the episode itself has been observed in flight.
  const [episodeSeen, setEpisodeSeen] = useState<Record<string, boolean>>({})
  // Second, independent evidence source: a snapshot *known* to postdate the
  // write. Every consumer calls startSync from its mutation's onSuccess, so
  // the entry provably exists on the server at episode start; the only unsafe
  // snapshots are ones read before that moment (a stale cache entry, or an
  // in-flight GET dispatched pre-write that resolves post-write). The first
  // update stamped after episode start may still be such an in-flight
  // straggler — but the *next* one comes from a request initiated after the
  // first resolved, hence after the write. Once a snapshot clears that bar,
  // absence in it can only mean "delivered and deleted" (a failed one-shot
  // persists as ERROR), so fast deliveries the 2 s poll never catches
  // unsettled still confirm instead of hanging until the safety timeout.
  const episodeStartRef = useRef(0)
  const firstPostStartUpdateRef = useRef<number | null>(null)
  const [postWriteSnapshot, setPostWriteSnapshot] = useState(false)
  const [error, setError] = useState<string | null>(null)

  const timeoutRef = useRef<ReturnType<typeof setTimeout> | null>(null)
  // Copy for the current episode's toasts; set by startSync, read at resolve.
  const toastCopyRef = useRef<SyncToastCopy>({})
  // Identifies the current episode, so a hold released by an older one cannot
  // clear the display of a press that has since replaced it. Reachable by
  // double-tapping a toggle: the first press confirms and starts waiting on
  // its refetch, the second press lands while that wait is still outstanding.
  const episodeIdRef = useRef(0)

  const toastId = `sync-${label}-${nodeId}`

  // Build the set of property keys we watch
  const watchedKeys = properties.map(p => propertyKey(p.featureSet, p.property))

  // ------- Query: poll GET /properties/sync while active -------

  const { data: syncResponse, dataUpdatedAt } =
    useQuery<PropertySyncStatusResponse>({
      queryKey: syncStatusKeys.detail(nodeId ?? ''),
      queryFn: () =>
        fetchResource(
          `/nodes/${nodeId}/properties/sync`,
          zPropertySyncStatusResponse
        ),
      enabled: isActive && !!nodeId,
      refetchInterval: POLL_INTERVAL_MS,
      refetchIntervalInBackground: false,
    })

  // ------- Derive per-property state from response -------

  const getSyncInfo = useCallback(
    (featureSet: string, property: string): PropertySyncInfo | undefined => {
      return syncResponse?.properties?.[featureSet]?.[property]
    },
    [syncResponse]
  )

  // ------- Track post-write snapshots -------
  useEffect(() => {
    if (!isActive || postWriteSnapshot || dataUpdatedAt === 0) return
    if (dataUpdatedAt <= episodeStartRef.current) return
    if (firstPostStartUpdateRef.current === null) {
      firstPostStartUpdateRef.current = dataUpdatedAt
      return
    }
    if (dataUpdatedAt > firstPostStartUpdateRef.current) {
      setPostWriteSnapshot(true)
    }
  }, [isActive, dataUpdatedAt, postWriteSnapshot])

  // ------- Record episode evidence -------
  // A key counts as evidenced once its entry is seen in an unsettled state
  // (pending / sent / offline). 'synced' and 'error' are excluded on purpose:
  // both are terminal states a *previous* episode leaves behind.
  useEffect(() => {
    if (!isActive || syncResponse === undefined) return
    // Snapshots stamped at or before episode start belong to the world
    // before this write — an unsettled state in them is a previous
    // episode's, not ours.
    if (dataUpdatedAt <= episodeStartRef.current) return
    const newlySeen = watchedKeys.filter(key => {
      if (episodeSeen[key]) return false
      const [fs, prop] = key.split('.')
      const info = syncResponse.properties?.[fs!]?.[prop!]
      return (
        info !== undefined &&
        info.syncStatus !== 'synced' &&
        info.syncStatus !== 'error'
      )
    })
    if (newlySeen.length === 0) return
    setEpisodeSeen(prev => {
      const next = { ...prev }
      for (const key of newlySeen) next[key] = true
      return next
    })
  }, [isActive, syncResponse, dataUpdatedAt, watchedKeys, episodeSeen])

  // ------- Public API: getDisplay -------

  const getDisplay = useCallback(
    <T = unknown,>(featureSet: string, property: string): DisplayValue<T> => {
      const key = propertyKey(featureSet, property)
      // The sync response is only authoritative while this hook is actively
      // tracking a sync. Once tracking stops (confirmed / errored / offline /
      // timed out) the cached response is a snapshot of a dead attempt —
      // deriving optimistic values from it made the identify toggle claim an
      // undelivered write happened. Cache removal alone is not
      // enough: an in-flight poll can re-seed the cache after the timeout.
      // Pre-episode responses can carry a previous write's terminal state;
      // trust the endpoint's entry only once this episode has been observed.
      const info =
        isActive && (episodeSeen[key] || postWriteSnapshot)
          ? getSyncInfo(featureSet, property)
          : undefined

      if (!info) {
        // Not tracked by the backend. Two gaps are covered here, and neither
        // has a judgment to render, so neither carries a marker: before the
        // first poll answers, the value the operator asked for; after
        // confirmation, the value the gateway agreed to, until the surface's
        // own query has refetched it.
        const localVal =
          key in localDesired ? localDesired[key] : confirmedHold[key]
        return { value: localVal as T, marker: null }
      }

      const { displayValue, marker } = deriveSyncDisplay<T>(info, 'write')
      // `undefined` means "no display opinion" — consumers fall back to their
      // own reported prop rather than showing an unconfirmed write as fact.
      return { value: displayValue as T, marker }
    },
    [
      getSyncInfo,
      localDesired,
      confirmedHold,
      isActive,
      episodeSeen,
      postWriteSnapshot,
    ]
  )

  const isOffline = syncResponse?.online === false

  // Does going offline mean "queued for reconnect" or "gone"?
  //
  // Only NV-persistent writes survive an outage. A one-shot (RW) write that
  // was accepted while the device was up and then lost the device is not
  // waiting for anything — the gateway fails it on its next missed poll. The
  // offline branch below resolves the hook and stops polling, so it gets the
  // last word and has to be honest about which of the two happened.
  //
  // Judged only on properties the backend is actually tracking: an absent
  // entry means "no opinion", and `isPersistent` defaults to false, so
  // treating absence as non-persistent would call every queued write dropped.
  const anyTrackedWriteIsOneShot = watchedKeys.some(key => {
    const [fs, prop] = key.split('.')
    const info = getSyncInfo(fs!, prop!)
    return info !== undefined && !info.isPersistent
  })

  // ------- Detect confirmation / error / offline -------

  const allSynced =
    isActive &&
    syncResponse !== undefined &&
    watchedKeys.every(key => {
      const [fs, prop] = key.split('.')
      const info = getSyncInfo(fs!, prop!)
      // Absence and 'synced' both mean "settled" — a delivered one-shot is
      // deleted from the endpoint, an NV write settles in place. But settled
      // evidence only belongs to *this* episode if the episode was first seen
      // unsettled: a response snapshotted before the write existed also shows
      // absence, and confirming on it announced deliveries that never
      // happened (the same fault on the confirm path).
      return (
        (episodeSeen[key] === true || postWriteSnapshot) &&
        (!info || info.syncStatus === 'synced')
      )
    })

  const anyError =
    isActive &&
    syncResponse !== undefined &&
    watchedKeys.some(key => {
      const [fs, prop] = key.split('.')
      const info = getSyncInfo(fs!, prop!)
      // Gated on episode evidence for the same reason as allSynced: a failed
      // one-shot stays ERROR until the next write replaces it, so a stale
      // response would fail a fresh press instantly.
      return (
        (episodeSeen[key] === true || postWriteSnapshot) &&
        info?.syncStatus === 'error'
      )
    })

  // Resolve on confirmation
  useEffect(() => {
    if (!allSynced) return
    setIsActive(false)
    // Hand the value over rather than dropping it.
    //
    // The verdict lands here, on the sync endpoint. The value the control
    // falls back to lives on the queries invalidated below and does not change
    // until they answer — so clearing in this same render showed the *pre-write*
    // value for a full round trip, seen as a flick back to the old state the
    // instant the spinner cleared. It is not a guess at this point: the gateway
    // has confirmed the device echoed it, so holding it until its own source
    // catches up is the honest reading, not an optimistic one.
    setConfirmedHold(localDesired)
    setLocalDesired({})
    clearTimeout(timeoutRef.current ?? undefined)
    toast.success(toastCopyRef.current.confirmed ?? `${label} confirmed`, {
      id: toastId,
      duration: 2000,
      closeButton: false,
      icon: undefined,
    })
    // Invalidate so the main queries pick up the new values.
    //
    // Lists are included, not just the detail views. A control that writes a
    // property is often rendered from a list row — the compact identify
    // toggle in the commissioning wizard reads `doId` straight off its row —
    // and the write's own accept-time invalidation happens before the device
    // has echoed, so it refetches the *pre*-write value. Without a refresh at
    // confirmation the row keeps that stale value indefinitely: the device
    // reported do_id false, and the button still read "Stop Identifying"
    // half a minute later (observed live).
    //
    // The device view models are included for the same reason: the mode
    // card, a kind's table and the device header render from them, and
    // the refresh the write got when it was accepted ran before the echo.
    if (!nodeId) {
      setConfirmedHold({})
      return
    }
    // The hold is released when these have actually answered — that is the
    // moment the surface's own data carries the confirmed value and the hold
    // stops being the only thing showing it. Releasing on a timer instead
    // would just move the flicker; releasing never would pin the control to a
    // stale intent and hide the device from the operator.
    const episode = episodeIdRef.current
    void Promise.all([
      queryClient.invalidateQueries({
        queryKey: nodeKeys.detail(nodeId),
      }),
      queryClient.invalidateQueries({ queryKey: nodeKeys.lists() }),
      // Plus whatever properties cache each registered pack cares about — the
      // registry is how this generic hook reaches a pack's own key factory
      // without naming that pack's entities.
      ...getSyncInvalidationKeys(nodeId).map(queryKey =>
        queryClient.invalidateQueries({ queryKey })
      ),
      queryClient.invalidateQueries({ queryKey: deviceKeys.viewModels() }),
    ]).finally(() => {
      // A newer press owns the display now; releasing this episode's hold
      // would clear theirs.
      if (episodeIdRef.current === episode) setConfirmedHold({})
    })
  }, [allSynced, label, toastId, nodeId, queryClient, localDesired])

  // Resolve on error
  useEffect(() => {
    if (!anyError || !isActive) return
    const errorMsg = watchedKeys.reduce<string | null>((acc, key) => {
      if (acc) return acc
      const [fs, prop] = key.split('.')
      const info = getSyncInfo(fs!, prop!)
      return info?.errorMessage ?? null
    }, null)
    setError(errorMsg ?? 'Sync failed')
    setIsActive(false)
    setLocalDesired({})
    clearTimeout(timeoutRef.current ?? undefined)
    toast.error(errorMsg ?? `${label} sync failed`, {
      id: toastId,
      duration: 3000,
      closeButton: false,
      icon: undefined,
    })
  }, [anyError, isActive, watchedKeys, getSyncInfo, label, toastId])

  // Resolve on offline
  useEffect(() => {
    if (!isOffline || !isActive) return
    setIsActive(false)
    setLocalDesired({})
    clearTimeout(timeoutRef.current ?? undefined)
    toast.warning(
      anyTrackedWriteIsOneShot
        ? `Device offline — ${label} not delivered`
        : `Device offline — ${label} command queued`,
      {
        id: toastId,
        duration: 3000,
        closeButton: false,
        icon: undefined,
      }
    )
  }, [isOffline, isActive, label, toastId, anyTrackedWriteIsOneShot])

  // Cleanup on unmount
  useEffect(() => {
    return () => {
      clearTimeout(timeoutRef.current ?? undefined)
      toast.dismiss(toastId)
    }
  }, [toastId])

  // ------- Shared helper: map values to property keys -------

  const mapDesiredValues = useCallback(
    (values: Record<string, unknown>): Record<string, unknown> => {
      const mapped: Record<string, unknown> = {}
      for (const p of properties) {
        const key = propertyKey(p.featureSet, p.property)
        if (key in values) {
          mapped[key] = values[key]
        } else if (p.property in values) {
          mapped[key] = values[p.property]
        }
      }
      return mapped
    },
    [properties]
  )

  // ------- Public API: setDesired (instant optimistic) -------

  const setDesired = useCallback(
    (values: Record<string, unknown>) => {
      setLocalDesired(mapDesiredValues(values))
      setError(null)
    },
    [mapDesiredValues]
  )

  // ------- Public API: clearDesired (revert on failure) -------

  const clearDesired = useCallback(() => {
    setLocalDesired({})
  }, [])

  // ------- Public API: startSync -------

  const startSync = useCallback(
    (desiredValues?: Record<string, unknown>, options?: SyncToastCopy) => {
      setError(null)

      // If new values provided, set them (overrides prior setDesired)
      if (desiredValues) {
        setLocalDesired(mapDesiredValues(desiredValues))
      }

      // A fresh episode starts with no evidence. This — not cache surgery —
      // is what prevents instant confirmation against stale results: the old
      // removeQueries call here evicted a query key shared by every other
      // sync consumer on the page, and still could not stop an in-flight
      // request (started before this write) from resolving afterwards with
      // pre-write data. The episodeSeen gate handles both without touching
      // anyone else's cache.
      setEpisodeSeen({})
      episodeStartRef.current = Date.now()
      episodeIdRef.current += 1
      // Whatever the previous episode confirmed is no longer what this control
      // is saying; its own release is disarmed by the id bump above.
      setConfirmedHold({})
      firstPostStartUpdateRef.current = null
      setPostWriteSnapshot(false)
      toastCopyRef.current = options ?? {}

      setIsActive(true)

      toast.info(options?.saving ?? `Saving ${label}…`, {
        id: toastId,
        duration: Infinity,
        closeButton: false,
        icon: <Loader type="dots" size={16} />,
      })

      // Safety timeout
      clearTimeout(timeoutRef.current ?? undefined)
      timeoutRef.current = setTimeout(() => {
        setIsActive(false)
        setLocalDesired({})
        // getDisplay ignores the cached snapshot the moment isActive drops, so
        // the shared sync query's cache is left alone: evicting it would buy
        // nothing for this hook and cost every other consumer its cache.
        setEpisodeSeen({})
        setPostWriteSnapshot(false)
        toast.warning(`${label} sync timed out`, {
          id: toastId,
          duration: 3000,
          closeButton: false,
          icon: undefined,
        })
      }, timeoutMs)
    },
    [mapDesiredValues, label, toastId, timeoutMs]
  )

  // ------- Public API: reset (local state only) -------

  const reset = useCallback(() => {
    setIsActive(false)
    setLocalDesired({})
    setConfirmedHold({})
    episodeIdRef.current += 1
    setEpisodeSeen({})
    setPostWriteSnapshot(false)
    clearTimeout(timeoutRef.current ?? undefined)
    setError(null)
    toast.dismiss(toastId)
  }, [toastId])

  // ------- Public API: resetError -------

  const resetError = useCallback(() => setError(null), [])

  const hasLocalDesired = Object.keys(localDesired).length > 0

  return {
    isSyncing: isActive,
    isConfirmed: allSynced,
    isPending: hasLocalDesired || isActive,
    getDisplay,
    error,
    isOffline,
    source,
    setDesired,
    clearDesired,
    startSync,
    reset,
    resetError,
  }
}
