// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * Frontend E2E Test Harness
 *
 * Provides programmatic control over mock mesh nodes and renders
 * React components with full providers for DOM assertions.
 *
 * Uses the same mock node command system as the Python e2e harness,
 * but over HTTP.
 */

import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { MantineProvider } from '@mantine/core'
import { ModalsProvider } from '@mantine/modals'
import { render, cleanup, type RenderResult } from '@testing-library/react'
import {
  createMemoryRouter,
  MemoryRouter,
  RouterProvider,
  Routes,
  type RouteObject,
} from 'react-router-dom'
import type { ReactElement } from 'react'
// The app mounts the mesh API at its root, so the harness does too: without
// it a page that reads the gateway's meshes renders as if there were none.
import { MeshConfigApiProvider } from '../../../entities/mesh/api/mesh-config.api'
import { platformMeshConfigApi } from '../../../entities/mesh/api/platform-mesh-config.api'
import { DeviceLogApiProvider } from '../../../widgets/device-log/api/device-log-api'
import { platformDeviceLogApi } from '../../../widgets/device-log/api/platform-device-log-api'

export class FrontendE2EHarness {
  private baseUrl: string
  private _queryClient: QueryClient

  constructor(baseUrl: string) {
    this.baseUrl = baseUrl
    this._queryClient = this.createQueryClient()
  }

  get queryClient(): QueryClient {
    return this._queryClient
  }

  async setNodeState(
    deviceId: string,
    command: string,
    args: Record<string, unknown> = {}
  ): Promise<void> {
    const res = await fetch(
      `${this.baseUrl}/api/v1/dev/mocknet/nodes/${deviceId}/command`,
      {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ command, args }),
      }
    )
    if (!res.ok) {
      const text = await res.text()
      throw new Error(
        `setNodeState(${command}) failed (${res.status}): ${text}`
      )
    }
  }

  async advertise(): Promise<void> {
    const res = await fetch(`${this.baseUrl}/api/v1/dev/advertise`, {
      method: 'POST',
    })
    if (!res.ok) throw new Error(`advertise failed (${res.status})`)
  }

  /**
   * Drive one mesh poll cycle.
   *
   * Returns the device ids that did not answer this cycle. A CoAP poll can
   * time out under machine load, and a timed-out node keeps its previous
   * values — so "the poll returned" is not "my property landed".
   *
   * **This deliberately does NOT retry.** A poll cycle is not an idempotent
   * read: the gateway counts consecutive failures per node and marks one
   * OFFLINE at `max_failed_polls` (3). Re-polling a node that just timed out
   * therefore walks it *toward* offline, and an offline node fails everything
   * downstream far more expensively than the stale read the retry was meant
   * to prevent.
   */
  async poll(): Promise<string[]> {
    const res = await fetch(`${this.baseUrl}/api/v1/dev/poll`, {
      method: 'POST',
    })
    if (!res.ok) throw new Error(`poll failed (${res.status})`)
    const body = await res.json().catch(() => null)
    return (body?.unresponsive ?? []) as string[]
  }

  /**
   * Poll until `deviceId` answers, or `attempts` cycles have passed.
   *
   * Returns true if the node answered. Callers that need a property to have
   * reached the gateway should use this rather than a bare `poll()`: a single
   * timed-out cycle is the difference between reading the value you just set
   * and reading the one before it, and under load that happens a few percent
   * of the time.
   *
   * Bounded at three attempts for the reason in `poll()` above — each retry
   * is another consecutive failure against `max_failed_polls`, so an
   * unbounded wait would guarantee the offline transition it is trying to
   * avoid.
   */
  async pollUntilResponsive(deviceId: string, attempts = 3): Promise<boolean> {
    for (let i = 0; i < attempts; i++) {
      const unresponsive = await this.poll()
      if (!unresponsive.includes(deviceId)) return true
    }
    return false
  }

  /**
   * Poll until every node has answered, or `attempts` cycles have passed.
   *
   * The fleet-wide sibling of `pollUntilResponsive`, for callers who do not
   * have one node in mind — after a reset, *every* node should answer, so an
   * empty unresponsive set is the post-condition. Cheap in the normal case:
   * they all answer on the first cycle and this is one poll.
   *
   * Returns true if the fleet answered. Bounded for the same reason as
   * `pollUntilResponsive` — see `poll()`.
   */
  async pollUntilFleetResponsive(attempts = 3): Promise<boolean> {
    for (let i = 0; i < attempts; i++) {
      if ((await this.poll()).length === 0) return true
    }
    return false
  }

  /**
   * Ask a node to report the named properties on its next poll, deadband or
   * not.
   *
   * The mock's differential engine reproduces the firmware's reporting
   * deadband: a FLOAT whose new value is within `ChangeDetect.DEADBAND_DEFAULT`
   * of the last reported one is omitted from the report. That is correct, and
   * a test of sub-deadband device drift relies on it, but it means
   * a test that *sets* a value cannot assume the gateway will see it. Whether
   * it does depends on the distance to the value the mock happened to
   * generate, which is why the symptom reads as flakiness: `pwr.iIn` set to
   * 1.2 over a generated 1.14 stays 1.14, while `vIn` set to 24.1 over a
   * generated ~35 lands.
   *
   * Call this between setting and polling when the point is "this value must
   * be observable". Leave it out when the point is "the device drifted" — the
   * two are the same write and only the caller knows which it meant.
   *
   * Targets are `{featureSet: [propName, ...]}` in firmware key names. Unknown
   * names are dropped server-side; repeated calls coalesce until a poll drains
   * them.
   */
  async forceRead(
    deviceId: string,
    targets: Record<string, string[]>
  ): Promise<void> {
    const res = await fetch(
      `${this.baseUrl}/api/v1/dev/force-read/${encodeURIComponent(deviceId)}`,
      {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ targets }),
      }
    )
    if (!res.ok) {
      const text = await res.text()
      throw new Error(`forceRead(${deviceId}) failed (${res.status}): ${text}`)
    }
  }

  async processBulkJobs(): Promise<void> {
    const res = await fetch(`${this.baseUrl}/api/v1/dev/process-bulk-jobs`, {
      method: 'POST',
    })
    if (!res.ok) throw new Error(`processBulkJobs failed (${res.status})`)
  }

  async refetch(): Promise<void> {
    await this._queryClient.invalidateQueries()
    await new Promise(r => setTimeout(r, 50))
  }

  /**
   * Set device state, poll until the gateway has it, then refetch.
   *
   * The wait is skipped when the command is what makes the node unreachable:
   * `set_online:false` tells the mock node to stop answering, so waiting for
   * it to answer burns the whole retry budget on a foregone conclusion. One
   * cycle is still driven, because the gateway has to *observe* the silence
   * for the device to read as offline.
   */
  async transition(
    deviceId: string,
    command: string,
    args: Record<string, unknown> = {}
  ): Promise<void> {
    await this.setNodeState(deviceId, command, args)
    const goingOffline = command === 'set_online' && args.online === false
    if (goingOffline) await this.poll()
    else await this.pollUntilResponsive(deviceId)
    await this.refetch()
  }

  /**
   * Test-only — commission a mock node at a position, bypassing the wizard.
   *
   * The gateway writes `node.commissioned` and `node.lat`/`node.lon` to the
   * device. The position reads from the write's target at once, but the
   * commissioned flag is read as the device reports it, so it lands only once
   * the node has answered a poll. Polling here is what lets the next read or
   * render see a commissioned device.
   */
  async commission(
    deviceId: string,
    opts: { lat: number; lng: number }
  ): Promise<void> {
    const res = await fetch(
      `${this.baseUrl}/api/v1/dev/mocknet/nodes/${encodeURIComponent(deviceId)}/commission`,
      {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ lat: opts.lat, lng: opts.lng }),
      }
    )
    if (!res.ok) {
      const text = await res.text()
      throw new Error(`commission(${deviceId}) failed (${res.status}): ${text}`)
    }
    await this.pollUntilResponsive(deviceId)
    await this.refetch()
  }

  async resetTagRegistry(): Promise<void> {
    const res = await fetch(
      `${this.baseUrl}/api/v1/dev/mocknet/reset-tag-registry`,
      { method: 'POST' }
    )
    if (!res.ok) throw new Error(`resetTagRegistry failed (${res.status})`)
  }

  async unregisterWorldTag(mac: string): Promise<void> {
    const res = await fetch(
      `${this.baseUrl}/api/v1/dev/mocknet/world-tags/${encodeURIComponent(mac)}`,
      { method: 'DELETE' }
    )
    // 404 is acceptable — caller may be cleaning up speculatively.
    if (!res.ok && res.status !== 404)
      throw new Error(`unregisterWorldTag(${mac}) failed (${res.status})`)
  }

  /**
   * Clear the gateway's twin state for mock nodes.
   *
   * Resetting a mock node resets the simulated device, not the gateway's model
   * of it — pending property syncs and persisted `nv_config` values outlive the
   * node reset and leak into the next test file.
   */
  async resetGatewayState(): Promise<void> {
    const res = await fetch(
      `${this.baseUrl}/api/v1/dev/mocknet/reset-gateway-state`,
      { method: 'POST' }
    )
    if (!res.ok) throw new Error(`resetGatewayState failed (${res.status})`)
  }

  async resetAll(): Promise<void> {
    const res = await fetch(`${this.baseUrl}/api/v1/dev/mocknet/nodes`)
    if (res.ok) {
      const data = await res.json()
      const nodes = data?.data?.nodes ?? []
      for (const node of nodes) {
        await this.setNodeState(node.id, 'reset')
      }
    }
    // Asset-tag test-isolation: empty the gateway-side registry. It has no
    // eviction, so without this, tags from one test bleed into the next.
    await this.resetTagRegistry()
    // Gateway-side twin isolation: clear pending sync states and the
    // auto-commissioning records, so one test's write does not reach the next.
    await this.resetGatewayState()
    // Wait for the fleet, not just for a cycle to return. A test that renders
    // and asserts without first driving a transition has only this poll
    // between it and an empty screen, and roughly 1% of cycles miss a node —
    // so a single un-checked cycle here is the difference between a widget
    // with data and a breadcrumb with nothing under it. Nothing is silenced
    // at this point (the node resets above restore connectivity), so in the
    // normal case every node answers and this is exactly one poll.
    await this.pollUntilFleetResponsive()
    cleanup()
    this._queryClient = this.createQueryClient()
  }

  renderWithProviders(ui: ReactElement, path = '/'): RenderResult {
    return render(ui, {
      wrapper: ({ children }) => (
        <QueryClientProvider client={this._queryClient}>
          <MeshConfigApiProvider api={platformMeshConfigApi}>
          <DeviceLogApiProvider api={platformDeviceLogApi}>
            <MantineProvider env="test">
              <ModalsProvider>
                <MemoryRouter initialEntries={[path]}>{children}</MemoryRouter>
              </ModalsProvider>
            </MantineProvider>
          </DeviceLogApiProvider>
          </MeshConfigApiProvider>
        </QueryClientProvider>
      ),
    })
  }

  renderRoute(path: string, routes: ReactElement): RenderResult {
    return render(
      <QueryClientProvider client={this._queryClient}>
        <MeshConfigApiProvider api={platformMeshConfigApi}>
          <DeviceLogApiProvider api={platformDeviceLogApi}>
          <MantineProvider env="test">
            <ModalsProvider>
              <MemoryRouter initialEntries={[path]}>
                <Routes>{routes}</Routes>
              </MemoryRouter>
            </ModalsProvider>
          </MantineProvider>
        </DeviceLogApiProvider>
          </MeshConfigApiProvider>
      </QueryClientProvider>
    )
  }

  /**
   * Render routes in a data router, as the app does. Needed by anything
   * that blocks or watches navigation (`useBlocker`), which a plain
   * `<MemoryRouter>` cannot host. The router comes back so a test can read
   * where the app went.
   */
  renderRouter(
    path: string,
    routes: RouteObject[]
  ): RenderResult & { router: ReturnType<typeof createMemoryRouter> } {
    const router = createMemoryRouter(routes, { initialEntries: [path] })
    const view = render(
      <QueryClientProvider client={this._queryClient}>
        <MeshConfigApiProvider api={platformMeshConfigApi}>
          <DeviceLogApiProvider api={platformDeviceLogApi}>
          <MantineProvider env="test">
            <ModalsProvider>
              <RouterProvider router={router} />
            </ModalsProvider>
          </MantineProvider>
        </DeviceLogApiProvider>
          </MeshConfigApiProvider>
      </QueryClientProvider>
    )
    return { ...view, router }
  }

  private createQueryClient(): QueryClient {
    return new QueryClient({
      defaultOptions: {
        queries: { retry: false, staleTime: 0, refetchOnMount: true },
      },
    })
  }
}
