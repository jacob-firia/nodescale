// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * Exhaustive query status handler.
 *
 * Forces callers to handle every possible state (pending, error, success)
 * with an optional empty-data branch for array/collection results.
 *
 * Routing contract for matchQueryStatus:
 *
 * | status  | data      | isFetching | Routes to                            |
 * |---------|-----------|------------|--------------------------------------|
 * | pending | any       | any        | pending()                            |
 * | error   | undefined | true       | pending()  — cold-start, retry in flight |
 * | error   | undefined | false      | error(err) — settled, unrecoverable  |
 * | error   | present   | any        | success(data) / empty()              |
 * | success | present   | any        | success(data) / empty()              |
 */

// ── Structural type — duck-typed, no TanStack import needed ─────────────────

/** Minimal shape compatible with UseQueryResult via structural typing.
 *
 * Exported so downstream features (re-shaper hooks, custom query wrappers)
 * can type their return values against it. TanStack's UseQueryResult
 * structurally satisfies this interface without any adapter.
 */
export interface QueryLike<TData, TError> {
  readonly status: 'pending' | 'error' | 'success'
  readonly data: TData | undefined
  readonly error: TError | null
  readonly isFetching: boolean
}

// ── Empty detection ─────────────────────────────────────────────────────────

/** Checks whether query data should be considered "empty". */
export function isQueryEmpty(data: unknown): boolean {
  if (data == null) return true
  if (Array.isArray(data) && data.length === 0) return true
  // Paginated envelope: { items: [] }
  if (typeof data === 'object' && 'items' in data) {
    const record = data as Record<string, unknown>
    const items = record['items']
    if (Array.isArray(items) && items.length === 0) return true
  }
  return false
}

// ── Handler types ───────────────────────────────────────────────────────────

interface Handlers3<TData, TError, R> {
  pending: () => R
  error: (error: TError) => R
  success: (data: TData) => R
}

interface Handlers4<TData, TError, R> {
  pending: () => R
  error: (error: TError) => R
  empty: () => R
  success: (data: NonNullable<TData>) => R
}

// ── Overloads ───────────────────────────────────────────────────────────────

/** 4-state: pending | error | empty | success */
export function matchQueryStatus<TData, TError, R>(
  query: QueryLike<TData, TError>,
  handlers: Handlers4<TData, TError, R>
): R

/** 3-state: pending | error | success */
export function matchQueryStatus<TData, TError, R>(
  query: QueryLike<TData, TError>,
  handlers: Handlers3<TData, TError, R>
): R

// ── Implementation ──────────────────────────────────────────────────────────

export function matchQueryStatus<TData, TError, R>(
  query: QueryLike<TData, TError>,
  handlers: Handlers3<TData, TError, R> | Handlers4<TData, TError, R>
): R {
  // First load — nothing rendered yet.
  if (query.status === 'pending') return handlers.pending()

  // Errored with no cached data to fall back on.
  if (query.status === 'error' && query.data === undefined) {
    // A retry/refetch is in flight → treat as still-loading so a transient
    // cold-start failure shows the skeleton, not the error box.
    // Settled (no refetch in flight) → a genuine, unrecoverable failure.
    return query.isFetching
      ? handlers.pending()
      : handlers.error(query.error as TError)
  }

  // Reached when status === 'success', OR status === 'error' but we still
  // hold cached data from a prior success (a background refetch failed).
  // Either way, render the data we have.
  if ('empty' in handlers && isQueryEmpty(query.data)) {
    return handlers.empty()
  }
  return handlers.success(query.data as NonNullable<TData>)
}

// ── combineQueryStatus ──────────────────────────────────────────────────────

/** Maps a tuple of QueryLike to the tuple of their TData types. */
type DataTupleOf<TQueries extends ReadonlyArray<QueryLike<unknown, unknown>>> =
  {
    readonly [K in keyof TQueries]: TQueries[K] extends QueryLike<
      infer D,
      unknown
    >
      ? D
      : never
  }

/**
 * Fold N QueryLike values into one combined QueryLike.
 *
 * - combined `status`     : 'pending' if any input is pending; else 'error'
 *                           if any input is errored; else 'success'.
 * - combined `data`       : the tuple of every input's data — but only when
 *                           EVERY input has data. Otherwise `undefined`.
 * - combined `isFetching` : true if ANY input is fetching.
 * - combined `error`      : the first errored input's error (else null).
 *
 * Feeding the result into matchQueryStatus yields correct behavior:
 *   - One input errored with no data while still fetching →
 *     combined { status:'error', data:undefined, isFetching:true } → pending()
 *   - One input errored but all inputs still hold data →
 *     combined data is the full tuple → success() with (partly stale) data.
 *
 * Consumer example:
 *   matchQueryStatus(combineQueryStatus(qA, qB), {
 *     pending: () => <Skeleton />,
 *     error: err => <ErrorBox error={err} />,
 *     success: ([a, b]) => <View dataA={a} dataB={b} />,
 *   })
 */
export function combineQueryStatus<
  TError,
  TQueries extends ReadonlyArray<QueryLike<unknown, TError>>,
>(...queries: TQueries): QueryLike<DataTupleOf<TQueries>, TError> {
  const anyPending = queries.some(q => q.status === 'pending')
  const anyError = queries.some(q => q.status === 'error')
  const allHaveData = queries.every(q => q.data !== undefined)
  const anyFetching = queries.some(q => q.isFetching)
  const firstError = queries.find(q => q.status === 'error')?.error ?? null

  const status: QueryLike<unknown, TError>['status'] = anyPending
    ? 'pending'
    : anyError
      ? 'error'
      : 'success'

  return {
    status,
    data: allHaveData
      ? (queries.map(q => q.data) as DataTupleOf<TQueries>)
      : undefined,
    error: firstError,
    isFetching: anyFetching,
  }
}
