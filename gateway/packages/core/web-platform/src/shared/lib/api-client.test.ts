// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * API Client tests.
 *
 * Covers:
 *   A2 — `recordSuccess()` is called for 2xx / 4xx responses and skipped
 *        for 5xx, so the existing MaintenanceGate can fire during a
 *        degraded-backend window. The maintenance-page heartbeat
 *        `recordSeen()` follows the same 2xx/4xx-only gating.
 *   A1 — a 401 from a non-auth endpoint (while no host page frames the
 *        mode) clears the auth store and forces `window.location.href`
 *        to `/login`, deduplicated by a module-local flag.
 *
 * Also covers `downloadFile` (a pack's file downloads, an archive say): the binary
 * save path (blob → anchor click → object-URL revoke), server-vs-explicit
 * filename resolution, RFC 9457 error surfacing, and the same MaintenanceGate
 * health gating as fetchJson.
 *
 * Vitest's `unit` project runs in `environment: 'node'` (see vitest.config.ts).
 * Node has no `window`/`document`/`URL.createObjectURL` globals, so we stub
 * them via vi.stubGlobal. The module-level `_sessionExpiredRedirectFired` flag
 * inside api-client.ts is reset between tests via vi.resetModules() + dynamic
 * import.
 */

import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest'
import { z } from 'zod'

// ============================================================================
// Mock the three Zustand stores used by api-client. vi.mock is hoisted,
// but the factory functions read these captured-by-closure variables at
// call time, so tests can set mockEmbedded per test.
// ============================================================================

const mockRecordSuccess = vi.fn()
const mockRecordFailure = vi.fn()
const mockRecordSeen = vi.fn()
const mockClearUser = vi.fn()
let mockEmbedded = false

vi.mock('../../app/stores/backend-health-store', () => ({
  useBackendHealthStore: {
    getState: () => ({
      recordSuccess: mockRecordSuccess,
      recordFailure: mockRecordFailure,
      recordSeen: mockRecordSeen,
    }),
  },
}))

vi.mock('../../app/stores/auth-store', () => ({
  useAuthStore: {
    getState: () => ({ clearUser: mockClearUser }),
  },
}))

vi.mock('../../app/stores/embedding-store', () => ({
  useEmbeddingStore: {
    getState: () => ({ embedded: mockEmbedded, basePath: null }),
  },
  withBasePath: (path: string) => path,
}))

// ============================================================================
// Test scaffolding
// ============================================================================

const mockFetch = vi.fn()

// Dynamically imported per-test so vi.resetModules() resets the
// module-local _sessionExpiredRedirectFired flag inside api-client.
let fetchResource: typeof import('./api-client').fetchResource
let downloadFile: typeof import('./api-client').downloadFile

const PermissiveSchema = z.unknown()

function envelope(data: unknown = {}): unknown {
  return {
    meta: { requestId: 'test-req-id', timestamp: '2026-01-01T00:00:00Z' },
    data,
  }
}

function mockJsonResponse(status: number, body: unknown = {}): Response {
  return {
    ok: status >= 200 && status < 300,
    status,
    statusText: String(status),
    json: () => Promise.resolve(body),
    headers: new Headers(),
  } as unknown as Response
}

beforeEach(async () => {
  vi.resetModules()
  mockFetch.mockReset()
  mockRecordSuccess.mockReset()
  mockRecordFailure.mockReset()
  mockRecordSeen.mockReset()
  mockClearUser.mockReset()
  mockEmbedded = false
  vi.stubGlobal('fetch', mockFetch)
  // Default to a non-/login pathname; individual tests override to /login
  // to exercise the loop-prevention guard in A1.
  vi.stubGlobal('window', {
    location: { href: '', pathname: '/dashboard' },
  })
  ;({ fetchResource, downloadFile } = await import('./api-client'))
})

afterEach(() => {
  vi.unstubAllGlobals()
})

// ============================================================================
// A2 — recordSuccess gating by status
// ============================================================================

describe('api-client A2 — recordSuccess gating', () => {
  it('calls recordSuccess on 200', async () => {
    mockFetch.mockResolvedValueOnce(mockJsonResponse(200, envelope()))
    await fetchResource('/devices', PermissiveSchema)
    expect(mockRecordSuccess).toHaveBeenCalledTimes(1)
    expect(mockRecordFailure).not.toHaveBeenCalled()
  })

  it('calls recordSuccess on 404 (4xx counts as server-alive)', async () => {
    mockFetch.mockResolvedValueOnce(
      mockJsonResponse(404, { detail: 'Not found' })
    )
    await expect(
      fetchResource('/devices/999', PermissiveSchema)
    ).rejects.toThrow()
    expect(mockRecordSuccess).toHaveBeenCalledTimes(1)
    expect(mockRecordFailure).not.toHaveBeenCalled()
  })

  it('calls recordFailure on 500 (counts toward MaintenanceGate)', async () => {
    mockFetch.mockResolvedValueOnce(
      mockJsonResponse(500, { detail: 'Internal server error' })
    )
    await expect(fetchResource('/devices', PermissiveSchema)).rejects.toThrow()
    expect(mockRecordFailure).toHaveBeenCalledTimes(1)
    expect(mockRecordSuccess).not.toHaveBeenCalled()
  })

  it('calls recordFailure on 502 (Caddy outage fallback)', async () => {
    mockFetch.mockResolvedValueOnce(
      mockJsonResponse(502, { detail: 'Bad gateway' })
    )
    await expect(fetchResource('/devices', PermissiveSchema)).rejects.toThrow()
    expect(mockRecordFailure).toHaveBeenCalledTimes(1)
    expect(mockRecordSuccess).not.toHaveBeenCalled()
  })

  it('calls recordFailure on 503 (Caddy outage JSON)', async () => {
    mockFetch.mockResolvedValueOnce(
      mockJsonResponse(503, { detail: 'Service unavailable' })
    )
    await expect(fetchResource('/devices', PermissiveSchema)).rejects.toThrow()
    expect(mockRecordFailure).toHaveBeenCalledTimes(1)
    expect(mockRecordSuccess).not.toHaveBeenCalled()
  })

  it('calls recordFailure when fetch throws (network error)', async () => {
    mockFetch.mockRejectedValueOnce(new TypeError('Failed to fetch'))
    await expect(fetchResource('/devices', PermissiveSchema)).rejects.toThrow()
    expect(mockRecordFailure).toHaveBeenCalledTimes(1)
    expect(mockRecordSuccess).not.toHaveBeenCalled()
  })

  it('calls recordSeen on a <500 response (maintenance-page heartbeat)', async () => {
    mockFetch.mockResolvedValueOnce(mockJsonResponse(200, envelope()))
    await fetchResource('/devices', PermissiveSchema)
    expect(mockRecordSeen).toHaveBeenCalledTimes(1)
  })

  it('skips recordSeen on a 5xx response', async () => {
    mockFetch.mockResolvedValueOnce(
      mockJsonResponse(503, { detail: 'Service unavailable' })
    )
    await expect(fetchResource('/devices', PermissiveSchema)).rejects.toThrow()
    expect(mockRecordSeen).not.toHaveBeenCalled()
  })
})

// ============================================================================
// A1 — global 401 → /login redirect
// ============================================================================

describe('api-client A1 — 401 session-expired redirect', () => {
  it('redirects to /login and clears user on 401 from non-auth endpoint', async () => {
    mockFetch.mockResolvedValueOnce(
      mockJsonResponse(401, { detail: 'Invalid or expired session' })
    )
    await expect(fetchResource('/devices', PermissiveSchema)).rejects.toThrow()
    expect(window.location.href).toBe('/login')
    expect(mockClearUser).toHaveBeenCalledTimes(1)
  })

  it('does NOT redirect on 401 from /auth/login (login page handles its own errors)', async () => {
    mockFetch.mockResolvedValueOnce(
      mockJsonResponse(401, { detail: 'Invalid credentials' })
    )
    await expect(
      fetchResource('/auth/login', PermissiveSchema)
    ).rejects.toThrow()
    expect(window.location.href).toBe('')
    expect(mockClearUser).not.toHaveBeenCalled()
  })

  it('does NOT redirect on 401 from /auth/me (AuthGuard handles)', async () => {
    mockFetch.mockResolvedValueOnce(
      mockJsonResponse(401, { detail: 'Invalid or expired session' })
    )
    await expect(fetchResource('/auth/me', PermissiveSchema)).rejects.toThrow()
    expect(window.location.href).toBe('')
    expect(mockClearUser).not.toHaveBeenCalled()
  })

  it('does NOT redirect on 401 when a host page frames the console', async () => {
    mockEmbedded = true
    mockFetch.mockResolvedValueOnce(
      mockJsonResponse(401, { detail: 'Invalid or expired session' })
    )
    await expect(fetchResource('/devices', PermissiveSchema)).rejects.toThrow()
    expect(window.location.href).toBe('')
    expect(mockClearUser).not.toHaveBeenCalled()
  })

  it('does NOT redirect on 401 when already on /login (avoid infinite reload loop)', async () => {
    // SettingsBootstrap on /login fires GET /api/v1/gateway/settings and
    // gets a 401 (no session). Setting location.href = '/login' from /login
    // would make Chrome navigate/reload, reset the module-local dedup flag,
    // and repeat the loop indefinitely, so A1 short-circuits when pathname is
    // already /login.
    vi.stubGlobal('window', {
      location: { href: '', pathname: '/login' },
    })
    mockFetch.mockResolvedValueOnce(
      mockJsonResponse(401, { detail: 'Invalid or expired session' })
    )
    await expect(fetchResource('/devices', PermissiveSchema)).rejects.toThrow()
    expect(window.location.href).toBe('')
    expect(mockClearUser).not.toHaveBeenCalled()
  })

  it('redirects only once when two concurrent 401s arrive', async () => {
    mockFetch
      .mockResolvedValueOnce(
        mockJsonResponse(401, { detail: 'Invalid or expired session' })
      )
      .mockResolvedValueOnce(
        mockJsonResponse(401, { detail: 'Invalid or expired session' })
      )
    await Promise.all([
      fetchResource('/devices', PermissiveSchema).catch(() => undefined),
      fetchResource('/nodes', PermissiveSchema).catch(() => undefined),
    ])
    expect(window.location.href).toBe('/login')
    expect(mockClearUser).toHaveBeenCalledTimes(1)
  })

  it('throws ApiError with status 401 even when redirect fires', async () => {
    mockFetch.mockResolvedValueOnce(
      mockJsonResponse(401, { detail: 'Invalid or expired session' })
    )
    let caught: unknown
    try {
      await fetchResource('/devices', PermissiveSchema)
    } catch (err) {
      caught = err
    }
    expect(caught).toBeDefined()
    expect((caught as { status: number }).status).toBe(401)
  })
})

// ============================================================================
// downloadFile — binary save path
// ============================================================================

interface FakeAnchor {
  href: string
  download: string
  click: ReturnType<typeof vi.fn>
  remove: ReturnType<typeof vi.fn>
}

/** Build a mock binary Response for the download path (a `.blob()`, not `.json()`). */
function mockBlobResponse(
  status: number,
  opts: { blob?: Blob; disposition?: string; errorBody?: unknown } = {}
): Response {
  const headers = new Headers()
  if (opts.disposition) headers.set('Content-Disposition', opts.disposition)
  return {
    ok: status >= 200 && status < 300,
    status,
    statusText: String(status),
    blob: () => Promise.resolve(opts.blob ?? new Blob()),
    json: () => Promise.resolve(opts.errorBody ?? {}),
    headers,
  } as unknown as Response
}

describe('downloadFile — binary save path', () => {
  let anchor: FakeAnchor
  let appendChild: ReturnType<typeof vi.fn>
  let createObjectURL: ReturnType<typeof vi.fn>
  let revokeObjectURL: ReturnType<typeof vi.fn>

  beforeEach(() => {
    anchor = { href: '', download: '', click: vi.fn(), remove: vi.fn() }
    appendChild = vi.fn()
    createObjectURL = vi.fn(() => 'blob:mock-url')
    revokeObjectURL = vi.fn()
    vi.stubGlobal('document', {
      createElement: vi.fn(() => anchor),
      body: { appendChild },
    })
    vi.stubGlobal('URL', { createObjectURL, revokeObjectURL })
  })

  it('saves the blob under the server filename and revokes the object URL', async () => {
    const blob = new Blob([new Uint8Array([1, 2, 3])], {
      type: 'application/zip',
    })
    mockFetch.mockResolvedValueOnce(
      mockBlobResponse(200, {
        blob,
        disposition: 'attachment; filename="export-package.zip"',
      })
    )

    await downloadFile('/exports/package')

    // getApiBaseUrl() → '/api/v1' with no base path.
    expect(mockFetch).toHaveBeenCalledWith('/api/v1/exports/package')
    expect(createObjectURL).toHaveBeenCalledWith(blob)
    expect(anchor.href).toBe('blob:mock-url')
    expect(anchor.download).toBe('export-package.zip')
    expect(appendChild).toHaveBeenCalledWith(anchor)
    expect(anchor.click).toHaveBeenCalledTimes(1)
    expect(anchor.remove).toHaveBeenCalledTimes(1)
    expect(revokeObjectURL).toHaveBeenCalledWith('blob:mock-url')
    // <500 → server alive: success + heartbeat, no failure.
    expect(mockRecordSuccess).toHaveBeenCalledTimes(1)
    expect(mockRecordSeen).toHaveBeenCalledTimes(1)
    expect(mockRecordFailure).not.toHaveBeenCalled()
  })

  it('prefers an explicit filename over the Content-Disposition header', async () => {
    mockFetch.mockResolvedValueOnce(
      mockBlobResponse(200, {
        disposition: 'attachment; filename="server-name.zip"',
      })
    )

    await downloadFile('/exports/package', 'override.zip')

    expect(anchor.download).toBe('override.zip')
  })

  it('revokes the object URL even when the anchor click throws', async () => {
    anchor.click = vi.fn(() => {
      throw new Error('click boom')
    })
    mockFetch.mockResolvedValueOnce(mockBlobResponse(200, {}))

    await expect(downloadFile('/exports/package')).rejects.toThrow('click boom')
    expect(revokeObjectURL).toHaveBeenCalledWith('blob:mock-url')
  })

  it('throws an RFC 9457 ApiError on a non-OK response and does not touch the DOM', async () => {
    mockFetch.mockResolvedValueOnce(
      mockBlobResponse(403, {
        errorBody: {
          type: 'about:blank',
          title: 'Forbidden',
          status: 403,
          detail: 'Admin privileges required',
        },
      })
    )

    await expect(downloadFile('/exports/package')).rejects.toMatchObject({
      status: 403,
      detail: 'Admin privileges required',
    })
    expect(createObjectURL).not.toHaveBeenCalled()
    // 403 is <500 → the server answered.
    expect(mockRecordSuccess).toHaveBeenCalledTimes(1)
    expect(mockRecordFailure).not.toHaveBeenCalled()
  })

  it('records a backend failure and throws on a 5xx response', async () => {
    mockFetch.mockResolvedValueOnce(
      mockBlobResponse(503, { errorBody: { detail: 'sidecar down' } })
    )

    await expect(downloadFile('/exports/package')).rejects.toMatchObject({
      status: 503,
      detail: 'sidecar down',
    })
    expect(mockRecordFailure).toHaveBeenCalledTimes(1)
    expect(mockRecordSuccess).not.toHaveBeenCalled()
  })
})

// ============================================================================
// Problem details as the gateway sends them
// ============================================================================

describe('problem details from the gateway', () => {
  /** A route's refusal of an unknown session, as gateway-server sends it. */
  const NOT_LOGGED_IN = {
    type: 'urn:problem-type:session-not-found',
    title: 'Unauthorized',
    status: 401,
    detail: 'Session not found or expired',
    instance: '/api/v1/auth/me',
    request_id: 'req-401',
  }

  it('reads the type, title, detail and request id of a problem', async () => {
    mockFetch.mockResolvedValueOnce(
      mockJsonResponse(404, {
        type: 'urn:problem-type:node-not-found',
        title: 'Not Found',
        status: 404,
        detail: "Node 'N-1' not found",
        request_id: 'req-404',
      })
    )

    await expect(
      fetchResource('/nodes/N-1', PermissiveSchema)
    ).rejects.toMatchObject({
      name: 'ApiError',
      type: 'urn:problem-type:node-not-found',
      title: 'Not Found',
      status: 404,
      detail: "Node 'N-1' not found",
      requestId: 'req-404',
    })
  })

  it('reads a refused session as a problem', async () => {
    mockFetch.mockResolvedValueOnce(mockJsonResponse(401, NOT_LOGGED_IN))

    await expect(
      fetchResource('/devices', PermissiveSchema)
    ).rejects.toMatchObject({
      type: 'urn:problem-type:session-not-found',
      status: 401,
      detail: 'Session not found or expired',
      requestId: 'req-401',
    })
  })

  it('reads a problem with no detail by its title', async () => {
    mockFetch.mockResolvedValueOnce(
      mockJsonResponse(405, {
        type: 'about:blank',
        title: 'Method Not Allowed',
        status: 405,
        request_id: 'req-405',
      })
    )

    await expect(
      fetchResource('/devices', PermissiveSchema)
    ).rejects.toMatchObject({ status: 405, detail: 'Method Not Allowed' })
  })

  it("reads a reverse proxy's reply that spells it requestId", async () => {
    // The reverse proxy's own error replies spell the request id this way.
    mockFetch.mockResolvedValueOnce(
      mockJsonResponse(503, {
        type: 'about:blank',
        title: 'Service Unavailable',
        status: 503,
        detail: 'Gateway unreachable',
        requestId: 'caddy',
      })
    )

    await expect(
      fetchResource('/devices', PermissiveSchema)
    ).rejects.toMatchObject({
      status: 503,
      detail: 'Gateway unreachable',
      requestId: 'caddy',
    })
  })

  it('still reads the detail of a plain {"detail": ...} reply', async () => {
    // The login check answers before any route, with this body.
    mockFetch.mockResolvedValueOnce(
      mockJsonResponse(401, { detail: 'Not authenticated' })
    )

    await expect(
      fetchResource('/devices', PermissiveSchema)
    ).rejects.toMatchObject({ status: 401, detail: 'Not authenticated' })
  })

  it('reads a reply that is not a problem by its title, then its status line', async () => {
    mockFetch.mockResolvedValueOnce(
      mockJsonResponse(409, { title: 'Conflict' })
    )
    await expect(
      fetchResource('/devices', PermissiveSchema)
    ).rejects.toMatchObject({ status: 409, detail: 'Conflict' })

    // A list-valued detail (a bare validation failure) is not words.
    mockFetch.mockResolvedValueOnce({
      ...mockJsonResponse(422, { detail: [{ msg: 'field required' }] }),
      statusText: 'Unprocessable Entity',
    })
    await expect(
      fetchResource('/devices', PermissiveSchema)
    ).rejects.toMatchObject({ status: 422, detail: 'Unprocessable Entity' })
  })

  it('keeps the status line of a refusal whose body is not JSON', async () => {
    // A reverse proxy answers an unreachable server with an HTML page.
    mockFetch.mockResolvedValueOnce({
      ok: false,
      status: 502,
      statusText: 'Bad Gateway',
      json: () => Promise.reject(new SyntaxError('Unexpected token <')),
      headers: new Headers(),
    })

    await expect(
      fetchResource('/nodes/N-1/cmd', PermissiveSchema)
    ).rejects.toMatchObject({
      name: 'ApiError',
      status: 502,
      title: 'Bad Gateway',
      detail: 'Bad Gateway',
    })
  })

  it('says it could not read an answer that succeeded but is not JSON', async () => {
    mockFetch.mockResolvedValueOnce({
      ok: true,
      status: 200,
      statusText: 'OK',
      json: () => Promise.reject(new SyntaxError('Unexpected token <')),
      headers: new Headers(),
    })

    await expect(
      fetchResource('/devices', PermissiveSchema)
    ).rejects.toMatchObject({
      title: 'Parse Error',
      detail: 'Failed to parse response from /devices',
    })
  })

  it('reads the request id of a problem answering a bodiless POST', async () => {
    const { postEmpty } = await import('./api-client')
    mockFetch.mockResolvedValueOnce(mockJsonResponse(401, NOT_LOGGED_IN))

    await expect(postEmpty('/alarms/acknowledge-all')).rejects.toMatchObject({
      type: 'urn:problem-type:session-not-found',
      detail: 'Session not found or expired',
      requestId: 'req-401',
    })
  })
})

// ============================================================================
// Request bodies
// ============================================================================

describe('request bodies', () => {
  it('sends a JSON body with a JSON content type', async () => {
    const { mutateResource } = await import('./api-client')
    mockFetch.mockResolvedValueOnce(mockJsonResponse(200, envelope()))

    await mutateResource('/devices/N-1/name', 'PUT', PermissiveSchema, {
      name: 'Dock',
    })

    const [, init] = mockFetch.mock.calls[0] as [string, RequestInit]
    expect(init.body).toBe('{"name":"Dock"}')
    expect(init.headers).toEqual({ 'Content-Type': 'application/json' })
  })

  it('sends a form as it is, leaving fetch to write its multipart type', async () => {
    const { mutateResource } = await import('./api-client')
    mockFetch.mockResolvedValueOnce(mockJsonResponse(200, envelope()))
    const form = new FormData()
    form.append('file', new Blob(['bundle']), 'app.fpk')

    await mutateResource('/firmware/upload', 'POST', PermissiveSchema, form)

    const [url, init] = mockFetch.mock.calls[0] as [string, RequestInit]
    expect(url).toBe('/api/v1/firmware/upload')
    expect(init.method).toBe('POST')
    expect(init.body).toBe(form)
    expect(init.headers).toEqual({})
  })
})

// ============================================================================
// Problem responses keep what the server said
// ============================================================================

describe('problem responses', () => {
  it('keeps a 422 with its per-field errors, as gateway-server sends it', async () => {
    mockFetch.mockResolvedValueOnce(
      mockJsonResponse(422, {
        type: 'urn:problem-type:validation-error',
        title: 'Validation Error',
        status: 422,
        detail: 'Request validation failed',
        instance: '/api/v1/gateway/display-units',
        request_id: '4656c268-e821-45f9-aed2-9a0624d6329a',
        errors: [
          {
            field: 'body.temperatureUnit',
            message: "String should match pattern '^[CF]$'",
            type: 'string_pattern_mismatch',
          },
        ],
      })
    )

    await expect(
      fetchResource('/gateway/display-units', PermissiveSchema)
    ).rejects.toMatchObject({
      name: 'ApiError',
      status: 422,
      title: 'Validation Error',
      type: 'urn:problem-type:validation-error',
      requestId: '4656c268-e821-45f9-aed2-9a0624d6329a',
      errors: [
        {
          field: 'body.temperatureUnit',
          message: "String should match pattern '^[CF]$'",
        },
      ],
    })
  })
})

// ============================================================================
// A role the gateway refuses
// ============================================================================

describe('a refusal of the signed-in role', () => {
  it("says the role can't do this, then the gateway's words", async () => {
    mockFetch.mockResolvedValueOnce(
      mockJsonResponse(403, {
        type: 'urn:problem-type:forbidden',
        title: 'Forbidden',
        status: 403,
        detail: 'This needs the owner role or higher',
        request_id: 'req-403',
      })
    )

    await expect(
      fetchResource('/firmware/settings', PermissiveSchema)
    ).rejects.toMatchObject({
      status: 403,
      detail: "Your role can't do this. This needs the owner role or higher",
      message: "Your role can't do this. This needs the owner role or higher",
    })
  })

  it('leaves a 403 that is not about the role in its own words', async () => {
    mockFetch.mockResolvedValueOnce(
      mockJsonResponse(403, {
        type: 'urn:problem-type:demo-mode-disabled',
        title: 'Forbidden',
        status: 403,
        detail: 'TAG_DEMO_MODE is not enabled on this gateway.',
        request_id: 'req-403b',
      })
    )

    await expect(
      fetchResource('/asset-tags/demo/sightings', PermissiveSchema)
    ).rejects.toMatchObject({
      detail: 'TAG_DEMO_MODE is not enabled on this gateway.',
    })
  })
})
