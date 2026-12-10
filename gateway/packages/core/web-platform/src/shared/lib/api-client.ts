// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * API Client
 *
 * Type-safe fetch wrapper with:
 * - Automatic envelope unwrapping
 * - Zod schema validation at response boundary
 * - RFC 9457 error handling
 * - Request ID tracking for debugging
 */

import { z } from 'zod'

import { ApiError, ValidationError } from './api-errors'
import { ProblemDetailSchema, buildApiResponseSchema } from './common.schema'
import { withRefusalDetail } from './roles'
import { useAuthStore } from '../../app/stores/auth-store'
import { useBackendHealthStore } from '../../app/stores/backend-health-store'
import {
  useEmbeddingStore,
  withBasePath,
} from '../../app/stores/embedding-store'

/**
 * Record a fetch that rejected, before the caller re-throws it.
 *
 * A rejection is a server that could not be reached, and counts toward the
 * backend-health threshold (three in a row mark the backend down, and the
 * console's outage handling takes over). A fetch its caller cancelled is not:
 * TanStack Query aborts a query's request when the component that asked for it
 * unmounts, and leaving a page mid-load does that to every request in flight.
 * Counting those sent a phone user, whose device page cancels requests while
 * it settles, to the outage page and then the sign-in page. So a rejection
 * named `AbortError` records nothing, neither a failure nor a success. A
 * `TimeoutError` (`AbortSignal.timeout`) is a server that did not answer in
 * time, and still counts.
 *
 * Exported for a console that calls a service of its own beside the gateway
 * with a plain fetch, so its rejections count the same way.
 */
export function recordFetchRejection(error: unknown): void {
  if ((error as { name?: unknown } | null)?.name === 'AbortError') return
  useBackendHealthStore.getState().recordFailure()
}

// ============================================================================
// Configuration
// ============================================================================

// Paths under the auth router whose 401s belong to existing
// handlers (LoginPage error state, AuthGuard <Navigate>). Skip the global
// redirect for these so we don't break the login form or trigger a loop.
const AUTH_PATH_PREFIX = '/auth/'

// Guard against double-firing during the brief window between
// window.location.href assignment and actual navigation. TanStack Query's
// retry: 1 (query-client.ts) can otherwise re-enter this code path.
let _sessionExpiredRedirectFired = false

/** Get the API base URL, under the embedding's base path when a host page
 *  serves the console under one.
 *  In e2e tests, reads from globalThis.__API_BASE_URL__ (set by vitest.e2e-setup.ts). */
export function getApiBaseUrl(): string {
  // E2E test override — absolute URL to the gateway-server subprocess
  const e2eBaseUrl = (globalThis as { __API_BASE_URL__?: string })
    .__API_BASE_URL__
  if (e2eBaseUrl) {
    return e2eBaseUrl
  }
  return withBasePath('/api/v1')
}

// ============================================================================
// Types
// ============================================================================

export interface FetchOptions extends Omit<RequestInit, 'body'> {
  body?: unknown
}

/** Filter counts for list responses. */
export interface FilterCountsMap {
  [filterKey: string]: Record<string, number>
}

/** Standardized list response matching backend PaginatedList[T]. */
export interface ListResponse<T> {
  items: T[]
  totalCount: number
  hasMore: boolean
  page: number
  pageSize: number
  filterCounts?: FilterCountsMap | null
}

// ============================================================================
// Internal Helpers
// ============================================================================

/**
 * The server's words for a refusal whose body is not an RFC 9457 problem: its
 * `detail` (FastAPI's bare `{"detail": "..."}`), else its `title`, else the
 * status line. A validation failure's `detail` is a list, not words, so it
 * falls through to the title.
 */
function plainErrorDetail(
  body: unknown,
  response: Pick<Response, 'status' | 'statusText'>
): string {
  if (typeof body === 'object' && body !== null) {
    const { detail, title } = body as Record<string, unknown>
    if (typeof detail === 'string' && detail !== '') return detail
    if (typeof title === 'string' && title !== '') return title
  }
  return response.statusText || `HTTP ${response.status}`
}

/**
 * Execute a fetch request and handle errors.
 * Returns the raw JSON response.
 */
async function fetchJson(
  endpoint: string,
  options: FetchOptions = {}
): Promise<{ json: unknown; requestId?: string }> {
  const { body, headers: customHeaders, ...restOptions } = options

  // A form (a file upload) goes as it is: fetch writes the multipart body and
  // its boundary into the Content-Type, which a JSON type would replace.
  const isForm = typeof FormData !== 'undefined' && body instanceof FormData

  const headers: HeadersInit = isForm
    ? { ...customHeaders }
    : { 'Content-Type': 'application/json', ...customHeaders }

  const config: RequestInit = {
    ...restOptions,
    headers,
    body: isForm ? body : body ? JSON.stringify(body) : undefined,
  }

  const url = endpoint.startsWith('http')
    ? endpoint
    : `${getApiBaseUrl()}${endpoint}`

  let response: Response
  try {
    response = await fetch(url, config)
  } catch (error) {
    // Network-level failure — server is unreachable
    recordFetchRejection(error)
    throw error
  }

  // A 5xx response is a real backend-health failure —
  // either gateway-server returned 5xx itself or Caddy's reverse-proxy
  // produced 502/503 because upstream is unreachable. In both cases the SPA
  // should accumulate failures toward the MaintenanceGate threshold (3
  // consecutive failures → overlay shown). 2xx/4xx mean the server is
  // responsive and behaving correctly enough; we reset the counter. Network
  // errors continue to call recordFailure() in the catch block above.
  //
  // An earlier rule ("don't reset on 5xx, but don't count toward failures
  // either") left a gap: a pure stream of 5xxs (e.g. Caddy's outage 503s
  // for /api/*) never tripped MaintenanceGate. Counting 5xxs closes that
  // gap so the in-app overlay reliably shows during outages where the
  // refresh-time fallback page hasn't been triggered yet.
  if (response.status >= 500) {
    useBackendHealthStore.getState().recordFailure()
  } else {
    useBackendHealthStore.getState().recordSuccess()
    // Heartbeat for Caddy's maintenance.html: a <500 response means the
    // gateway answered, so stamp "last connected" (throttled inside the store).
    useBackendHealthStore.getState().recordSeen()
  }

  // Try to parse JSON regardless of status (errors also return JSON)
  let json: unknown
  try {
    json = await response.json()
  } catch {
    // A refusal whose body is not JSON (a reverse proxy's HTML page) is still
    // the server's answer, and its status line says what it was. An answer
    // that succeeded but cannot be read is the client's problem.
    throw new ApiError(
      response.ok
        ? {
            type: 'about:blank',
            title: 'Parse Error',
            status: response.status,
            detail: `Failed to parse response from ${endpoint}`,
            requestId: 'unknown',
          }
        : {
            type: 'about:blank',
            title: response.statusText,
            status: response.status,
            detail: plainErrorDetail(null, response),
            requestId: 'unknown',
          }
    )
  }

  // Handle error responses (4xx, 5xx)
  if (!response.ok) {
    // A 401 on a non-auth endpoint means the operator's session
    // expired (or the backend restarted and lost in-memory sessions). Clear
    // local auth state and force a hard navigation to /login so the user
    // can re-authenticate. Skip when:
    //   (a) this IS an auth endpoint — the existing handlers in LoginPage /
    //       AuthGuard own those responses,
    //   (b) a host page frames the console — it owns sign-in, so the
    //       session's end is its to handle,
    //   (c) we're ALREADY on /login — setting location.href = '/login' from
    //       /login triggers a navigate/reload in Chrome, which resets the
    //       module-local dedup flag and the cycle repeats forever the next
    //       time a query 401s. Components on /login (e.g. SettingsBootstrap
    //       firing /gateway/settings) hit this path on every page load;
    //       skipping the redirect lets the 401 throw and the query settle.
    if (
      response.status === 401 &&
      !endpoint.startsWith(AUTH_PATH_PREFIX) &&
      !useEmbeddingStore.getState().embedded &&
      !_sessionExpiredRedirectFired &&
      typeof window !== 'undefined' &&
      window.location?.pathname !== '/login'
    ) {
      _sessionExpiredRedirectFired = true
      useAuthStore.getState().clearUser()
      // Hard navigation — tears down JS context, blows away the stale
      // TanStack Query cache, and matches the pattern in
      // app.maintenance-overlay.tsx. We still throw below so any in-flight
      // callers see a rejection rather than a silent hang.
      window.location.href = '/login'
    }

    const problemResult = ProblemDetailSchema.safeParse(json)
    if (problemResult.success) {
      throw new ApiError(withRefusalDetail(problemResult.data))
    }
    throw new ApiError({
      type: 'about:blank',
      title: response.statusText,
      status: response.status,
      detail: plainErrorDetail(json, response),
      requestId: 'unknown',
    })
  }

  // Extract request ID from meta if present (for validation errors)
  let requestId: string | undefined
  if (
    typeof json === 'object' &&
    json !== null &&
    'meta' in json &&
    typeof json.meta === 'object' &&
    json.meta !== null &&
    'requestId' in json.meta
  ) {
    requestId = String(json.meta.requestId)
  }

  return { json, requestId }
}

// ============================================================================
// Public API
// ============================================================================

/**
 * Fetch a single resource from the API.
 * Unwraps the { meta, data } envelope and validates with the provided schema.
 *
 * @param endpoint - API endpoint path (e.g., '/devices/123')
 * @param schema - Zod schema for the resource data
 * @param options - Optional fetch options
 * @returns The validated and transformed resource
 */
export async function fetchResource<T extends z.ZodTypeAny>(
  endpoint: string,
  schema: T,
  options?: FetchOptions
): Promise<z.output<T>> {
  const { json, requestId } = await fetchJson(endpoint, options)

  const envelopeSchema = buildApiResponseSchema(schema)
  const result = envelopeSchema.safeParse(json)

  if (!result.success) {
    throw new ValidationError(result.error, requestId)
  }

  return result.data.data
}

/** Pull the server-suggested filename out of a `Content-Disposition: attachment;
 *  filename="…"` header, if present. */
function filenameFromResponse(response: Response): string | undefined {
  const disposition = response.headers.get('Content-Disposition')
  const match = disposition?.match(/filename="?([^";]+)"?/i)
  return match?.[1]
}

/**
 * Download a binary resource (e.g. a zip) as a browser file save.
 *
 * Lives here rather than a standalone `shared/lib` file because raw `fetch()`
 * belongs only in this canonical api-client (a convention). Same-origin GET
 * (session cookie sent automatically) → `res.blob()` → a programmatic anchor click,
 * then the object URL is revoked. A non-OK response throws an `ApiError` (RFC 9457
 * when the body is JSON, else a generic one) so callers can surface the failure.
 * `filename` overrides the server's `Content-Disposition`; when omitted the
 * server-suggested name (or the endpoint's last path segment) is used.
 */
export async function downloadFile(
  endpoint: string,
  filename?: string
): Promise<void> {
  const url = endpoint.startsWith('http')
    ? endpoint
    : `${getApiBaseUrl()}${endpoint}`

  let response: Response
  try {
    response = await fetch(url)
  } catch (error) {
    recordFetchRejection(error)
    throw error
  }

  // Same MaintenanceGate gating as fetchJson: a 5xx is a real backend-health
  // failure; a 2xx/4xx means the server answered (record success + heartbeat).
  if (response.status >= 500) {
    useBackendHealthStore.getState().recordFailure()
  } else {
    useBackendHealthStore.getState().recordSuccess()
    useBackendHealthStore.getState().recordSeen()
  }

  if (!response.ok) {
    // Error bodies are JSON even on this binary endpoint; surface RFC 9457 detail.
    let detail = response.statusText
    try {
      const json: unknown = await response.json()
      const problem = ProblemDetailSchema.safeParse(json)
      if (problem.success) throw new ApiError(problem.data)
      if (
        typeof json === 'object' &&
        json !== null &&
        'detail' in json &&
        typeof (json as Record<string, unknown>).detail === 'string'
      ) {
        detail = (json as Record<string, unknown>).detail as string
      }
    } catch (parseError) {
      if (parseError instanceof ApiError) throw parseError
      // Non-JSON error body — fall through to the generic ApiError below.
    }
    throw new ApiError({
      type: 'about:blank',
      title: 'Download failed',
      status: response.status,
      detail,
      requestId: 'unknown',
    })
  }

  const blob = await response.blob()
  const objectUrl = URL.createObjectURL(blob)
  try {
    const anchor = document.createElement('a')
    anchor.href = objectUrl
    anchor.download =
      filename ??
      filenameFromResponse(response) ??
      endpoint.split('/').pop() ??
      'download'
    document.body.appendChild(anchor)
    anchor.click()
    anchor.remove()
  } finally {
    URL.revokeObjectURL(objectUrl)
  }
}

/**
 * Fetch a paginated list from the API.
 * Unwraps the { meta, data } envelope and validates with the provided schema.
 *
 * @param endpoint - API endpoint path (e.g., '/nodes')
 * @param itemSchema - Zod schema for each item in the list
 * @param options - Optional fetch options
 * @returns Object with validated items array and pagination info
 */
export async function fetchList<T extends z.ZodTypeAny>(
  endpoint: string,
  itemSchema: T,
  options?: FetchOptions
): Promise<ListResponse<z.output<T>>> {
  const { json, requestId } = await fetchJson(endpoint, options)

  const filterCountsSchema = z
    .record(z.string(), z.record(z.string(), z.number()))
    .nullable()
    .optional()

  const listDataSchema = z.object({
    items: z.array(itemSchema),
    totalCount: z.number(),
    hasMore: z.boolean(),
    page: z.number().default(1),
    pageSize: z.number().default(0),
    filterCounts: filterCountsSchema,
  })

  const envelopeSchema = buildApiResponseSchema(listDataSchema)
  const result = envelopeSchema.safeParse(json)

  if (!result.success) {
    throw new ValidationError(result.error, requestId)
  }

  const data = result.data.data
  return {
    items: data.items,
    totalCount: data.totalCount,
    hasMore: data.hasMore,
    page: data.page,
    pageSize: data.pageSize,
    filterCounts: data.filterCounts,
  }
}

/**
 * Perform a mutation (POST, PUT, PATCH, DELETE) on a resource.
 * Validates the response with the provided schema.
 *
 * @param endpoint - API endpoint path
 * @param method - HTTP method
 * @param schema - Zod schema for the response data
 * @param body - Optional request body: JSON stringified, or a `FormData`
 *   sent as a multipart upload
 * @param options - Optional fetch options
 * @returns The validated and transformed response
 */
export async function mutateResource<T extends z.ZodTypeAny>(
  endpoint: string,
  method: 'POST' | 'PUT' | 'PATCH' | 'DELETE',
  schema: T,
  body?: unknown,
  options?: FetchOptions
): Promise<z.output<T>> {
  const { json, requestId } = await fetchJson(endpoint, {
    ...options,
    method,
    body,
  })

  const envelopeSchema = buildApiResponseSchema(schema)
  const result = envelopeSchema.safeParse(json)

  if (!result.success) {
    throw new ValidationError(result.error, requestId)
  }

  return result.data.data
}

/**
 * Perform a DELETE mutation that returns 204 No Content.
 * Unlike mutateResource, this does not attempt to parse a JSON body.
 *
 * @param endpoint - API endpoint path (e.g., '/asset-tags/abc/commission')
 * @returns void on success, throws ApiError on failure
 */
export async function deleteVoidResource(
  endpoint: string,
  options?: FetchOptions
): Promise<void> {
  // eslint-disable-next-line @typescript-eslint/no-unused-vars
  const { headers: customHeaders, body: _body, ...restOptions } = options ?? {}
  const url = endpoint.startsWith('http')
    ? endpoint
    : `${getApiBaseUrl()}${endpoint}`

  const headers: HeadersInit = {
    'Content-Type': 'application/json',
    ...customHeaders,
  }

  let response: Response
  try {
    response = await fetch(url, {
      ...restOptions,
      method: 'DELETE',
      headers,
    })
  } catch (error) {
    recordFetchRejection(error)
    throw error
  }

  if (response.status >= 500) {
    useBackendHealthStore.getState().recordFailure()
  } else {
    useBackendHealthStore.getState().recordSuccess()
    useBackendHealthStore.getState().recordSeen()
  }

  if (!response.ok) {
    let json: unknown
    try {
      json = await response.json()
    } catch {
      json = null
    }
    const problemResult = ProblemDetailSchema.safeParse(json)
    if (problemResult.success) {
      throw new ApiError(withRefusalDetail(problemResult.data))
    }
    throw new ApiError({
      type: 'about:blank',
      title: response.statusText,
      status: response.status,
      detail: plainErrorDetail(json, response),
      requestId: 'unknown',
    })
  }
}

/**
 * Perform a POST with no request body that returns 204 No Content.
 * Unlike mutateResource, this does not attempt to parse a JSON body.
 *
 * Used by "action" endpoints that take no body and answer none.
 * On non-2xx the server's RFC 9457 `detail` field is extracted and re-thrown as
 * an {@link ApiError} — the SAME error type every other client path throws — so
 * `instanceof ApiError` checks (toast.ts dedup, inline surfacing) work here too.
 * (It once threw a plain `{status, detail}` object, which silently bypassed
 * those checks.)
 *
 * @param endpoint - API endpoint path (e.g., '/alarms/acknowledge-all')
 * @returns void on success, throws {@link ApiError} on error
 */
export async function postEmpty(endpoint: string): Promise<void> {
  const url = endpoint.startsWith('http')
    ? endpoint
    : `${getApiBaseUrl()}${endpoint}`

  let response: Response
  try {
    response = await fetch(url, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
    })
  } catch (error) {
    recordFetchRejection(error)
    throw error
  }

  if (response.status >= 500) {
    useBackendHealthStore.getState().recordFailure()
  } else {
    useBackendHealthStore.getState().recordSuccess()
    useBackendHealthStore.getState().recordSeen()
  }

  if (!response.ok) {
    let detail = `HTTP ${response.status}`
    let title = response.statusText || 'Error'
    let type = 'about:blank'
    let requestId = 'unknown'
    try {
      const body = (await response.json()) as {
        detail?: string
        title?: string
        type?: string
        request_id?: string
        requestId?: string
      }
      if (body.detail) detail = body.detail
      if (body.title) title = body.title
      if (body.type) type = body.type
      // The gateway spells it request_id; the reverse proxy in front of it
      // spells it requestId in the error replies it writes itself.
      if (body.request_id) requestId = body.request_id
      else if (body.requestId) requestId = body.requestId
    } catch {
      /* ignore parse failure — synthesize from the status line */
    }
    throw new ApiError({
      type,
      title,
      status: response.status,
      detail,
      requestId,
    })
  }
}

/**
 * Fetch the served index.html as raw text, bypassing caches. Used by the version
 * watcher to read the currently-deployed entry-chunk hash. index.html
 * is served `no-store` by gateway-server, so `cache: 'no-store'` here is belt-and-braces.
 * Routed through `withBasePath('/')` so a console framed under a base path reads its
 * own index through that path, not the host page's.
 *
 * Raw fetch is permitted here because this IS api-client.ts, the one file raw
 * fetch belongs in; the response is HTML, not the JSON envelope `fetchResource` validates.
 * Deliberately does NOT touch the backend-health store — a best-effort version poll must
 * not count toward the MaintenanceGate outage threshold.
 */
export async function fetchIndexHtml(): Promise<string> {
  const response = await fetch(withBasePath('/'), { cache: 'no-store' })
  if (!response.ok) {
    throw new Error(`Failed to fetch index.html (HTTP ${response.status})`)
  }
  return response.text()
}
