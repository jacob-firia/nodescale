// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * The firmware screens against a stand-in gateway: a new update picks how to
 * send and to whom by itself and sends only to the nodes its filters show,
 * the Status tab lists what is updating and what did, the Config tab saves
 * the gateway's settings, a multicast update applies by itself and sends its
 * leftovers again, and a failed bundle reads in words.
 */
import { afterEach, describe, expect, it, vi } from 'vitest'
import userEvent from '@testing-library/user-event'
import { ModalsProvider } from '@mantine/modals'
import { MemoryRouter, Route, Routes, useLocation } from 'react-router-dom'
import type { ReactElement } from 'react'
import {
  cleanup,
  renderWithProviders,
  screen,
  waitFor,
  within,
} from '@iot/web-platform/shared/test-utils'
import { signInAs, signOut } from '../../../shared/test-utils/sign-in-as'
import { FirmwareApiProvider, type FirmwareApi } from '../api/firmware-api'
import {
  ENV_NODE,
  PUMP_NODE,
  campaign,
  device,
  library,
  mainchipTargets,
  multicastUpdate,
  node,
  rollout,
  step,
  summary,
  targets,
  updateNode,
  updateStep,
} from '../test/fixtures'
import { BroadcastDetail } from './broadcast-detail'
import { FirmwarePage } from './firmware-page'
import { RolloutDetailRoute } from './rollout-route'

// The role table for these routes, pinned here so the tests don't lean on
// the generated table's contents.
vi.mock('../../../shared/api/generated/route-roles.gen', () => ({
  ROUTE_ROLES: {
    'POST /api/v1/firmware/upload': 'operator',
    'DELETE /api/v1/firmware/{processor}/{version}': 'owner',
    'POST /api/v1/firmware/settings': 'owner',
    'POST /api/v1/firmware/rollouts': 'operator',
    'POST /api/v1/firmware/rollouts/{rollout_id}/pause': 'operator',
    'POST /api/v1/firmware/rollouts/{rollout_id}/resume': 'operator',
    'POST /api/v1/firmware/rollouts/{rollout_id}/cancel': 'operator',
    'POST /api/v1/firmware/rollouts/{rollout_id}/retry-failed': 'operator',
    'POST /api/v1/firmware/rollouts/{rollout_id}/approve-next-stage': 'operator',
    'POST /api/v1/firmware/multicast/update/start': 'operator',
    'POST /api/v1/firmware/multicast/update/pause': 'operator',
    'POST /api/v1/firmware/multicast/update/resume': 'operator',
    'POST /api/v1/firmware/multicast/update/cancel': 'operator',
    'POST /api/v1/firmware/multicast/update/apply-now': 'operator',
  },
}))

afterEach(() => {
  cleanup()
  signOut()
})

const DEFAULTS = {
  maxConcurrent: 10,
  maxRetries: 3,
  autoRetryEnabled: true,
  autoRetryDelaySec: 300,
  commitRejoinTimeoutSec: 1800,
  wisunRatePps: 0.5,
  wisunFragSize: 640,
  threadRatePps: 0.9,
  threadFragSize: 640,
}

const SETTINGS = {
  settings: { ...DEFAULTS, maxConcurrent: 4, threadRatePps: 1.2 },
  defaults: DEFAULTS,
  message: null,
}

type Sent = { method: string; path: string; body: unknown }

/**
 * A gateway that answers GETs from a table and records every write. It serves
 * a two-chip board's target list unless the table gives another.
 */
function fakeGateway(
  table: Record<string, unknown>,
  writes: Record<string, unknown> = {}
) {
  const gets: Record<string, unknown> = {
    '/firmware/targets': { targets: targets() },
    ...table,
  }
  const sent: Sent[] = []
  const api: FirmwareApi = {
    get: async path => {
      const key = Object.keys(gets).find(
        k => path === k || path.startsWith(`${k}?`)
      )
      if (key === undefined) throw new Error(`no answer for GET ${path}`)
      return gets[key]
    },
    send: async (method, path, body) => {
      sent.push({ method, path, body })
      if (!(path in writes)) throw new Error(`no answer for ${method} ${path}`)
      return writes[path]
    },
    upload: async () => {
      throw new Error('no uploads here')
    },
  }
  return { api, sent }
}

function Where(): ReactElement {
  return <div data-testid="where">{useLocation().pathname}</div>
}

function renderAt(api: FirmwareApi, path: string, bundleExample?: string): void {
  renderWithProviders(
    <ModalsProvider>
      <FirmwareApiProvider
        api={api}
        {...(bundleExample === undefined ? {} : { bundleExample })}
      >
        <MemoryRouter initialEntries={[path]}>
          <Routes>
            <Route path="/firmware/:tab?" element={<FirmwarePage />} />
            <Route path="/firmware/broadcast" element={<BroadcastDetail />} />
            <Route
              path="/firmware/rollouts/:rolloutId"
              element={<RolloutDetailRoute />}
            />
            <Route path="*" element={null} />
          </Routes>
          <Where />
        </MemoryRouter>
      </FirmwareApiProvider>
    </ModalsProvider>
  )
}

const json = <T,>(value: T): unknown => JSON.parse(JSON.stringify(value))

const NODES = json({ items: [PUMP_NODE, ENV_NODE] })

describe('the Library tab', () => {
  it('names a neutral example bundle unless the product gives its own', async () => {
    const { api } = fakeGateway({ '/firmware/available': json({ firmware: [] }) })
    renderAt(api, '/firmware/library')
    expect(await screen.findByText('myapp-1.0.0.fpk')).toBeInTheDocument()
    cleanup()
    renderAt(api, '/firmware/library', 'sensor-2.1.0.fpk')
    expect(await screen.findByText('sensor-2.1.0.fpk')).toBeInTheDocument()
    expect(screen.queryByText('myapp-1.0.0.fpk')).toBeNull()
  })

  it('gives the product example when it refuses a misnamed bundle', async () => {
    const user = userEvent.setup()
    const { api } = fakeGateway({ '/firmware/available': json({ firmware: [] }) })
    const { container } = renderWithProviders(
      <ModalsProvider>
        <FirmwareApiProvider api={api} bundleExample="sensor-2.1.0.fpk">
          <MemoryRouter initialEntries={['/firmware/library']}>
            <Routes>
              <Route path="/firmware/:tab?" element={<FirmwarePage />} />
            </Routes>
          </MemoryRouter>
        </FirmwareApiProvider>
      </ModalsProvider>
    )
    await screen.findByText('sensor-2.1.0.fpk')
    const input = container.querySelector('input[type="file"]') as HTMLInputElement
    await user.upload(input, new File(['x'], 'Bad.fpk'))
    expect(await screen.findByText(/e\.g\. sensor-2\.1\.0\.fpk/)).toBeInTheDocument()
  })
})

describe('a board with other chips', () => {
  const BOARD = {
    '/firmware/targets': { targets: mainchipTargets() },
    '/firmware/available': json({
      firmware: [
        { processor: 'mainchip', version: '2.0', filename: 'mainchip-v2_0.gbl', sizeBytes: 74000, checksum: null, uploadedAt: '2026-10-10T12:00:00Z' },
      ],
    }),
    '/nodes': json({
      items: [node({ id: 'n1', name: 'Board 1', firmwareVersions: { mainchip: 1.5 } })],
    }),
    '/firmware/multicast': { campaign: null },
    '/firmware/multicast/update': { update: null },
    '/firmware/settings': SETTINGS,
  }

  it('offers and names its own chip, and no other', async () => {
    const user = userEvent.setup()
    const { api, sent } = fakeGateway(BOARD, {
      '/firmware/rollouts': { rolloutId: 'r9' },
    })
    renderAt(api, '/firmware/update')

    await user.click(await screen.findByRole('textbox', { name: 'Main chip firmware' }))
    expect(screen.getByText('The board’s only chip.')).toBeInTheDocument()
    expect(screen.queryByRole('textbox', { name: /Main SoC|Coprocessor/ })).toBeNull()
    await user.click(await screen.findByRole('option', { name: 'v2.0' }))

    await user.click(screen.getByRole('radio', { name: /TFTP/i }))
    expect(await screen.findByText('Main chip 1.5')).toBeInTheDocument()
    expect(screen.getByText(/Send Main chip v2\.0 over TFTP to 1 node/)).toBeInTheDocument()
    expect(screen.queryByText(/Main SoC|Coprocessor/)).toBeNull()

    await user.click(screen.getByRole('button', { name: 'Start update' }))
    await waitFor(() => expect(sent).toHaveLength(1))
    expect(sent[0]?.body).toMatchObject({ firmwareTargets: { mainchip: '2.0' } })
  })

  it('gives its first chip’s image as the library’s example', async () => {
    const { api } = fakeGateway(BOARD)
    renderAt(api, '/firmware/library')
    expect(await screen.findByText('mainchip-v1_0.gbl')).toBeInTheDocument()
    expect(await screen.findByText('Main chip Firmware')).toBeInTheDocument()
  })
})

describe('a new update', () => {
  it('sends an application directly when asked, only to the node that runs one', async () => {
    const user = userEvent.setup()
    const { api, sent } = fakeGateway(
      {
        '/firmware/available': json({ firmware: library() }),
        '/nodes': NODES,
        '/firmware/multicast': { campaign: null },
        '/firmware/multicast/update': { update: null },
        '/firmware/settings': SETTINGS,
      },
      { '/firmware/rollouts': { rolloutId: 'r9' } }
    )
    renderAt(api, '/firmware/update')

    await user.click(
      await screen.findByRole('textbox', { name: 'Application' })
    )
    await user.click(
      await screen.findByRole('option', { name: 'envsensor v0.3.0' })
    )

    // A multicast carries an application too, and is the default; TFTP sends it node by node.
    expect(screen.getByRole('radio', { name: /multicast/i })).toBeChecked()
    await user.click(screen.getByRole('radio', { name: /TFTP/i }))

    // The pump node is shown but not offered; the env sensor node is ticked.
    expect(
      await screen.findByRole('checkbox', { name: 'Choose Row 7' })
    ).toBeDisabled()
    expect(screen.getByRole('checkbox', { name: 'Choose Env 1' })).toBeChecked()
    expect(screen.getByText('Runs no applications')).toBeInTheDocument()

    // The pace is the gateway's, said before it starts.
    expect(
      screen.getByText(/4 nodes at a time · 3 retries per node/)
    ).toBeInTheDocument()

    await user.click(screen.getByRole('button', { name: 'Start update' }))

    await waitFor(() =>
      expect(screen.getByTestId('where')).toHaveTextContent(
        '/firmware/rollouts/r9'
      )
    )
    expect(sent).toEqual([
      {
        method: 'POST',
        path: '/firmware/rollouts',
        body: {
          nodeIds: ['wp2'],
          firmwareTargets: { app: 'envsensor@0.3.0' },
          stagePercentages: [100],
          autoAdvanceStages: true,
        },
      },
    ])
  })

  it('broadcasts an image by default, on the mesh where the eligible nodes are', async () => {
    const user = userEvent.setup()
    const meshes = [
      { id: 'subghz', technology: 'wisun', defaultRatePps: 0.5, maxRatePps: 2 },
      { id: '2p4ghz', technology: 'thread', defaultRatePps: 2, maxRatePps: 4 },
    ]
    const env1 = {
      nodeId: 'wp2',
      name: 'Env 1',
      deviceType: 'envsensor',
      online: true,
      meshId: '2p4ghz',
      mainCur: 0.9,
      coprocCur: 0.4,
      versions: { main: 0.9, coproc: 0.4 },
      appCur: 'envsensor@0.2.0',
    }
    const row7 = {
      nodeId: 'wp1',
      name: 'Row 7',
      deviceType: 'pump',
      online: true,
      meshId: 'subghz',
      mainCur: 7.5,
      coprocCur: 2.1,
      versions: { main: 7.5, coproc: 2.1 },
      appCur: null,
    }
    const answer = (mesh: string) => ({
      targets: { main: '1.0' },
      meshId: mesh,
      meshes,
      items:
        mesh === 'subghz'
          ? [
              {
                ...env1,
                eligible: false,
                selectable: false,
                reason: 'on the 2p4ghz mesh',
              },
              {
                ...row7,
                eligible: false,
                selectable: true,
                reason: 'pump has no multicast receiver',
              },
            ]
          : [
              { ...env1, eligible: true, selectable: true, reason: null },
              {
                ...row7,
                eligible: false,
                selectable: false,
                reason: 'on the subghz mesh',
              },
            ],
    })
    const { api, sent } = fakeGateway(
      {
        '/firmware/available': json({ firmware: library() }),
        '/nodes': NODES,
        '/firmware/multicast': { campaign: null },
        '/firmware/multicast/update': { update: null },
        '/firmware/settings': SETTINGS,
      },
      {
        '/firmware/multicast/update/start': {
          updateId: 'u1',
          status: 'running',
        },
      }
    )
    const get = api.get
    const routed: FirmwareApi = {
      ...api,
      get: async path => {
        if (!path.startsWith('/firmware/multicast/update/candidates'))
          return get(path)
        // The gateway's default is Wi-SUN, where no node can take this image.
        return answer(
          new URLSearchParams(path.split('?')[1]).get('mesh') ?? 'subghz'
        )
      },
    }
    renderAt(routed, '/firmware/update')

    await user.click(
      await screen.findByRole('textbox', { name: 'Main SoC firmware' })
    )
    await user.click(await screen.findByRole('option', { name: 'v1.0' }))

    expect(screen.getByRole('radio', { name: /multicast/i })).toBeChecked()
    expect(
      await screen.findByRole('checkbox', { name: 'Choose Env 1' })
    ).toBeChecked()
    // The node on the other mesh is filtered out of a Thread multicast.
    expect(screen.queryByRole('checkbox', { name: 'Choose Row 7' })).toBeNull()
    expect(screen.getByText(/1 hidden by the filters/)).toBeInTheDocument()
    expect(
      screen.getByText(/Multicast Main SoC v1.0 to 1 node on Thread/)
    ).toBeInTheDocument()

    await user.click(screen.getByRole('button', { name: 'Start multicast' }))

    await waitFor(() =>
      expect(screen.getByTestId('where')).toHaveTextContent(
        '/firmware/broadcast'
      )
    )
    expect(sent[0]).toEqual({
      method: 'POST',
      path: '/firmware/multicast/update/start',
      body: { targets: { main: '1.0' }, nodeIds: ['wp2'], mesh: '2p4ghz' },
    })
  })

  it('sends only to the nodes the filters show, and keeps its draft across tabs', async () => {
    const user = userEvent.setup()
    const offline = { ...ENV_NODE, id: 'wp3', name: 'Env 2', online: false }
    const { api, sent } = fakeGateway(
      {
        '/firmware/available': json({ firmware: library() }),
        '/nodes': json({ items: [PUMP_NODE, ENV_NODE, offline] }),
        '/firmware/multicast': { campaign: null },
        '/firmware/multicast/update': { update: null },
        '/firmware/settings': SETTINGS,
      },
      { '/firmware/rollouts': { rolloutId: 'r10' } }
    )
    renderAt(api, '/firmware/update')

    await user.click(
      await screen.findByRole('textbox', { name: 'Application' })
    )
    await user.click(
      await screen.findByRole('option', { name: 'envsensor v0.3.0' })
    )
    await user.click(screen.getByRole('radio', { name: /TFTP/i }))
    expect(
      await screen.findByRole('checkbox', { name: 'Choose Env 2' })
    ).toBeChecked()

    // Online only: the offline node leaves the table, and the update.
    await user.click(screen.getByRole('radio', { name: 'Online' }))
    expect(screen.queryByRole('checkbox', { name: 'Choose Env 2' })).toBeNull()

    // A look at Config and back keeps the image and the filter.
    await user.click(screen.getByRole('tab', { name: 'Config' }))
    await user.click(screen.getByRole('tab', { name: 'Update' }))
    expect(
      await screen.findByRole('checkbox', { name: 'Choose Env 1' })
    ).toBeChecked()
    expect(screen.queryByRole('checkbox', { name: 'Choose Env 2' })).toBeNull()

    await user.click(screen.getByRole('button', { name: 'Start update' }))
    await waitFor(() => expect(sent).toHaveLength(1))
    expect(sent[0]?.body).toMatchObject({ nodeIds: ['wp2'] })
  })
})

describe('the Status tab', () => {
  it('lists the update in progress and the last ten finished', async () => {
    const finished = Array.from({ length: 12 }, (_, i) =>
      summary({
        rolloutId: `done-${i}`,
        status: 'completed',
        devicesCompleted: 2,
        firmwareTargets: { main: `0.${i}` },
      })
    )
    const { api } = fakeGateway({
      '/firmware/rollouts': json({
        items: [
          summary({ rolloutId: 'live-1', firmwareTargets: { main: '1.0' } }),
          ...finished,
        ],
        totalCount: 13,
      }),
      '/firmware/multicast': { campaign: null },
      '/firmware/multicast/update': { update: null },
    })
    renderAt(api, '/firmware')

    const live = await screen.findByRole('table', { name: 'In progress' })
    expect(within(live).getByText('Main SoC v1.0')).toBeInTheDocument()
    expect(within(live).getByText('TFTP')).toBeInTheDocument()
    expect(within(live).getByText('1 of 2 done')).toBeInTheDocument()

    const recent = screen.getByRole('table', { name: 'Recent' })
    expect(within(recent).getAllByRole('row')).toHaveLength(1 + 10)
  })

  const IDLE = {
    '/firmware/rollouts': json({ items: [], totalCount: 0 }),
    '/firmware/multicast': { campaign: null },
    '/firmware/multicast/update': { update: null },
  }

  it('says nothing is updating, and offers to start one', async () => {
    signInAs('operator')
    renderAt(fakeGateway(IDLE).api, '/firmware')

    expect(
      await screen.findByText(
        'No firmware or application is being sent to your devices right now.'
      )
    ).toBeInTheDocument()
    expect(
      screen.getByRole('heading', { name: 'Updates in Progress' })
    ).toBeInTheDocument()
    expect(
      screen.getByRole('link', { name: 'Start an update' })
    ).toHaveAttribute('href', '/firmware/update')
  })

  it('tells a viewer why there is no Start an update, and what still opens', async () => {
    signInAs('viewer')
    renderAt(fakeGateway(IDLE).api, '/firmware')

    await screen.findByText(
      'No firmware or application is being sent to your devices right now.'
    )
    expect(screen.queryByText('Start an update')).not.toBeInTheDocument()
    expect(
      screen.getByText(
        /^Your role can't start an update; it needs the operator/
      )
    ).toHaveTextContent(
      "Your role can't start an update; it needs the operator role. The Update and Config tabs open read-only."
    )
  })
})

describe('the Config tab', () => {
  it('shows every setting with its default, and saves only when asked', async () => {
    const user = userEvent.setup()
    const { api, sent } = fakeGateway(
      { '/firmware/settings': SETTINGS },
      {
        '/firmware/settings': {
          ...SETTINGS,
          settings: { ...SETTINGS.settings, maxConcurrent: 8 },
        },
      }
    )
    renderAt(api, '/firmware/config')

    const nodes = await screen.findByRole('textbox', {
      name: 'Nodes at a time',
    })
    expect(nodes).toHaveValue('4')
    expect(screen.getByRole('textbox', { name: 'Rate · Thread' })).toHaveValue(
      '1.2'
    )
    expect(screen.getByText('Default 0.9 packets/s')).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Save' })).toBeNull()

    await user.clear(nodes)
    await user.type(nodes, '8')
    expect(screen.getByText('1 unsaved change')).toBeInTheDocument()
    expect(sent).toEqual([])

    await user.click(screen.getByRole('button', { name: 'Save' }))

    await waitFor(() => expect(screen.getByText('Saved.')).toBeInTheDocument())
    expect(sent).toEqual([
      {
        method: 'POST',
        path: '/firmware/settings',
        body: { ...SETTINGS.settings, maxConcurrent: 8 },
      },
    ])
  })

  it('restores every setting to its default, and cancels back to what is saved', async () => {
    const user = userEvent.setup()
    const { api, sent } = fakeGateway({ '/firmware/settings': SETTINGS })
    renderAt(api, '/firmware/config')

    await user.click(
      await screen.findByRole('button', { name: 'Restore defaults' })
    )
    expect(
      screen.getByRole('textbox', { name: 'Nodes at a time' })
    ).toHaveValue('10')
    expect(screen.getByRole('textbox', { name: 'Rate · Thread' })).toHaveValue(
      '0.9'
    )
    expect(screen.getByText('2 unsaved changes')).toBeInTheDocument()

    await user.click(screen.getByRole('button', { name: 'Cancel' }))
    expect(
      screen.getByRole('textbox', { name: 'Nodes at a time' })
    ).toHaveValue('4')
    expect(screen.queryByRole('button', { name: 'Save' })).toBeNull()
    expect(sent).toEqual([])
  })
})

describe('a multicast update', () => {
  it('shows the sending step’s progress, and applies now when asked', async () => {
    const user = userEvent.setup()
    const { api, sent } = fakeGateway(
      {
        '/firmware/multicast/update': json({ update: multicastUpdate() }),
        '/firmware/multicast/update/devices': json([
          updateNode({
            nodeId: 'a',
            name: 'Env 1',
            state: 'staged',
            stateLabel: 'Staged',
            pct: 100,
          }),
          updateNode({ nodeId: 'b', name: 'Env 2' }),
        ]),
        '/firmware/multicast': json({
          campaign: campaign({ campaignId: 'c1' }),
        }),
      },
      {
        '/firmware/multicast/update/apply-now': {
          updateId: 'u1',
          status: 'running',
        },
      }
    )
    renderAt(api, '/firmware/broadcast')

    expect(
      await screen.findByText(
        'Main SoC v1.2, App envsensor v0.3.0 to 3 nodes on Thread',
        { exact: false }
      )
    ).toBeInTheDocument()
    // The step that sends shows its campaign; the next one waits.
    expect(
      await screen.findByText('Whole image on 1 of 3 nodes')
    ).toBeInTheDocument()
    expect(
      screen.getByText('Waiting for the step before it')
    ).toBeInTheDocument()
    expect(await screen.findByText('Receiving · 60 %')).toBeInTheDocument()

    await user.click(screen.getByRole('button', { name: 'Apply now' }))
    await waitFor(() =>
      expect(sent).toEqual([
        {
          method: 'POST',
          path: '/firmware/multicast/update/apply-now',
          body: undefined,
        },
      ])
    )
  })

  it('names the nodes it did not update, and sends them again from the Update tab', async () => {
    const user = userEvent.setup()
    const done = multicastUpdate({
      status: 'done',
      stepIndex: 2,
      updated: 2,
      notUpdated: 1,
      inProgress: 0,
      targets: { main: '1.0' },
      steps: [
        updateStep({
          processor: 'main',
          version: '1.0',
          phase: 'done',
          nodes: 3,
          staged: 2,
          applied: 2,
        }),
      ],
      summary: 'Done: 2 of 3 updated, 1 not.',
    })
    const { api } = fakeGateway({
      '/firmware/multicast/update': json({ update: done }),
      '/firmware/multicast/update/devices': json([
        updateNode({
          nodeId: 'wp2',
          name: 'Env 1',
          step: null,
          state: 'updated',
          stateLabel: 'Updated',
          pct: null,
        }),
        updateNode({
          nodeId: 'wp3',
          name: 'Env 2',
          state: 'not_updated',
          stateLabel: 'Not updated: stalled at 62 %',
          reason: 'stalled',
          detail: 'stalled at 62 %',
          pct: 62,
        }),
      ]),
      '/firmware/multicast': { campaign: null },
      '/firmware/available': json({ firmware: library() }),
      '/nodes': json({
        items: [ENV_NODE, { ...ENV_NODE, id: 'wp3', name: 'Env 2' }],
      }),
      '/firmware/settings': SETTINGS,
    })
    const candidates = {
      targets: { main: '1.0' },
      meshId: '2p4ghz',
      meshes: [
        {
          id: '2p4ghz',
          technology: 'thread',
          defaultRatePps: 2,
          maxRatePps: 4,
        },
      ],
      items: [
        {
          nodeId: 'wp2',
          name: 'Env 1',
          deviceType: 'envsensor',
          online: true,
          meshId: '2p4ghz',
          mainCur: 1,
          coprocCur: 0.4,
          versions: { main: 1, coproc: 0.4 },
          appCur: null,
          eligible: false,
          selectable: true,
          reason: 'already runs 1.0',
        },
        {
          nodeId: 'wp3',
          name: 'Env 2',
          deviceType: 'envsensor',
          online: true,
          meshId: '2p4ghz',
          mainCur: 0.9,
          coprocCur: 0.4,
          versions: { main: 0.9, coproc: 0.4 },
          appCur: null,
          eligible: true,
          selectable: true,
          reason: null,
        },
      ],
    }
    const get = api.get
    renderAt(
      {
        ...api,
        get: async path =>
          path.startsWith('/firmware/multicast/update/candidates')
            ? candidates
            : get(path),
      },
      '/firmware/broadcast'
    )

    expect(
      await screen.findByText('Not updated: stalled at 62 %')
    ).toBeInTheDocument()
    await user.click(
      screen.getByRole('button', { name: 'Send again to the 1 not updated' })
    )

    await waitFor(() =>
      expect(screen.getByTestId('where')).toHaveTextContent('/firmware/update')
    )
    expect(screen.getByRole('radio', { name: /multicast/i })).toBeChecked()
    expect(
      await screen.findByRole('checkbox', { name: 'Choose Env 2' })
    ).toBeChecked()
    expect(
      screen.getByRole('checkbox', { name: 'Choose Env 1' })
    ).not.toBeChecked()
  })
})

describe('a rollout', () => {
  it('says in words why a bundle failed', async () => {
    const { api } = fakeGateway({
      '/firmware/rollouts/r1': json(rollout({ status: 'completed' })),
      '/firmware/rollouts/r1/devices': json([
        device({
          nodeId: 'wp3',
          name: 'Env 3',
          overallStatus: 'failed',
          processors: [
            step({
              processor: 'app',
              status: 'failed',
              targetVersion: 'envsensor@0.4.0',
              fromVersion: 'envsensor@0.3.0',
              errorCode: 'app_trial_failed',
            }),
          ],
        }),
      ]),
    })
    renderAt(api, '/firmware/rollouts/r1')

    expect(
      await screen.findByText('Application failed its trial (rolled back)')
    ).toBeInTheDocument()
    expect(
      screen.getByText('envsensor 0.3.0 → envsensor 0.4.0')
    ).toBeInTheDocument()
    // Finished: its failures are sent again as a new rollout, not retried.
    expect(
      screen.getByRole('button', { name: 'Send again to the 1 that failed' })
    ).toBeInTheDocument()
  })
})

describe('by role', () => {
  const LIBRARY = { '/firmware/available': json({ firmware: library() }) }

  it('shows a viewer the library with no upload or delete', async () => {
    signInAs('viewer')
    renderAt(fakeGateway(LIBRARY).api, '/firmware/library')

    expect(await screen.findByText('envsensor v0.3.0')).toBeInTheDocument()
    expect(screen.getByTestId('restriction-notice')).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Choose files' })).toBeNull()
    expect(screen.queryByRole('button', { name: /^Delete / })).toBeNull()
  })

  it('gives an operator the upload but no delete', async () => {
    signInAs('operator')
    renderAt(fakeGateway(LIBRARY).api, '/firmware/library')

    expect(await screen.findByRole('button', { name: 'Choose files' })).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: /^Delete / })).toBeNull()
  })

  it('gives an owner the upload and each delete', async () => {
    signInAs('owner')
    renderAt(fakeGateway(LIBRARY).api, '/firmware/library')

    expect(await screen.findByRole('button', { name: 'Choose files' })).toBeInTheDocument()
    expect((await screen.findAllByRole('button', { name: /^Delete / })).length).toBe(
      library().length
    )
    expect(screen.queryByTestId('restriction-notice')).toBeNull()
  })

  it('shows an operator the firmware settings, disabled', async () => {
    signInAs('operator')
    renderAt(fakeGateway({ '/firmware/settings': SETTINGS }).api, '/firmware/config')

    expect(await screen.findByRole('textbox', { name: 'Nodes at a time' })).toBeDisabled()
    expect(screen.getByRole('button', { name: 'Restore defaults' })).toBeDisabled()
    expect(screen.getByTestId('disabled-reason')).toHaveTextContent('This needs the owner role')
    expect(screen.getByTestId('restriction-notice')).toBeInTheDocument()
  })

  it('lets an owner change the firmware settings', async () => {
    signInAs('owner')
    renderAt(fakeGateway({ '/firmware/settings': SETTINGS }).api, '/firmware/config')

    expect(await screen.findByRole('textbox', { name: 'Nodes at a time' })).toBeEnabled()
    expect(screen.getByRole('button', { name: 'Restore defaults' })).toBeEnabled()
    expect(screen.queryByTestId('restriction-notice')).toBeNull()
  })

  const UPDATE_GETS = {
    '/firmware/available': json({ firmware: library() }),
    '/nodes': NODES,
    '/firmware/multicast': { campaign: null },
    '/firmware/multicast/update': { update: null },
    '/firmware/settings': SETTINGS,
  }

  async function draftAnUpdate(): Promise<void> {
    const user = userEvent.setup()
    renderAt(fakeGateway(UPDATE_GETS).api, '/firmware/update')
    await user.click(await screen.findByRole('textbox', { name: 'Application' }))
    await user.click(await screen.findByRole('option', { name: 'envsensor v0.3.0' }))
    await user.click(screen.getByRole('radio', { name: /TFTP/i }))
    await screen.findByRole('checkbox', { name: 'Choose Env 1' })
  }

  it('lets a viewer draft an update but not start it', async () => {
    signInAs('viewer')
    await draftAnUpdate()

    expect(screen.getByRole('button', { name: 'Start update' })).toBeDisabled()
    expect(screen.getByTestId('restriction-notice')).toBeInTheDocument()
  })

  it('lets an operator start an update', async () => {
    signInAs('operator')
    await draftAnUpdate()

    expect(screen.getByRole('button', { name: 'Start update' })).toBeEnabled()
    expect(screen.queryByTestId('restriction-notice')).toBeNull()
  })

  const ROLLOUT = {
    '/firmware/rollouts/r1': json(rollout()),
    '/firmware/rollouts/r1/devices': json([]),
  }

  it('shows a viewer a rollout without its actions', async () => {
    signInAs('viewer')
    renderAt(fakeGateway(ROLLOUT).api, '/firmware/rollouts/r1')

    expect(await screen.findByText('Started', { exact: false })).toBeInTheDocument()
    expect(screen.getByTestId('restriction-notice')).toBeInTheDocument()
    for (const name of ['Pause', 'Retry the 1 failed', 'Cancel']) {
      expect(screen.queryByRole('button', { name })).toBeNull()
    }
  })

  it('gives an operator a rollout’s actions', async () => {
    signInAs('operator')
    renderAt(fakeGateway(ROLLOUT).api, '/firmware/rollouts/r1')

    for (const name of ['Pause', 'Retry the 1 failed', 'Cancel']) {
      expect(await screen.findByRole('button', { name })).toBeInTheDocument()
    }
  })

  const BROADCAST = {
    '/firmware/multicast/update': json({ update: multicastUpdate() }),
    '/firmware/multicast/update/devices': json([]),
    '/firmware/multicast': json({ campaign: campaign({ campaignId: 'c1' }) }),
  }

  it('shows a viewer a multicast update without its actions', async () => {
    signInAs('viewer')
    renderAt(fakeGateway(BROADCAST).api, '/firmware/broadcast')

    expect(await screen.findByText('Whole image on 1 of 3 nodes')).toBeInTheDocument()
    expect(screen.getByTestId('restriction-notice')).toBeInTheDocument()
    for (const name of ['Apply now', 'Pause', 'Cancel']) {
      expect(screen.queryByRole('button', { name })).toBeNull()
    }
  })

  it('gives an operator a multicast update’s actions', async () => {
    signInAs('operator')
    renderAt(fakeGateway(BROADCAST).api, '/firmware/broadcast')

    for (const name of ['Apply now', 'Pause', 'Cancel']) {
      expect(await screen.findByRole('button', { name })).toBeInTheDocument()
    }
  })
})
