// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * A host with a scripted gateway, for the unit tests: each request is
 * answered from a table of routes, and every request is kept for assertions.
 */

import type { SiteSnapshot } from '../gateway/facts.js'
import type {
  AgentHost,
  GatewayReply,
  GatewayRequest,
  SiteRef,
} from '../host.js'

export type Route = (
  request: GatewayRequest,
  gatewayId: string
) => GatewayReply | Promise<GatewayReply>

export interface FakeHost extends AgentHost {
  readonly requests: { gatewayId: string; request: GatewayRequest }[]
  readonly routes: Map<string, Route>
}

export const ok = (data: unknown): GatewayReply => ({
  status: 200,
  body: { data },
})

export const SNAPSHOT: SiteSnapshot = {
  asOf: '2026-11-12T10:00:00Z',
  nodes: [
    {
      nodeId: 'tst_node-1',
      name: 'Barn',
      deviceId: 'AA:01',
      online: true,
      quality: 'fresh',
      values: {
        envsns: {
          air_temp: { value: 21.5, label: 'Air temperature', unit: '°C' },
          temp_high: {
            value: 40,
            label: 'High temperature alarm',
            unit: '°C',
            desired: 35,
            syncStatus: 'pending',
          },
          sample_interval: {
            value: 60,
            label: 'Sample interval',
            unit: 's',
            syncStatus: 'synced',
          },
        },
        node: { uptime: { value: 1234 } },
      },
      alarms: [
        {
          alarmId: 1,
          type: 'temp_high',
          message: 'Temperature above its high threshold',
          severity: 'warning',
          startedAt: '2026-11-12T09:00:00Z',
          acknowledged: false,
          returnedToNormal: false,
        },
      ],
      checklist: {
        complete: false,
        items: [
          { kind: 'name', label: 'Name', state: 'done' },
          {
            kind: 'setting',
            label: 'Sample interval',
            state: 'pending',
            featureSet: 'envsns',
            propertyName: 'sample_interval',
          },
        ],
      },
    },
    {
      nodeId: 'tst_node-2',
      name: 'tst_node-2',
      deviceId: 'AA:02',
      online: false,
      quality: 'stale',
      values: {
        envsns: {
          temp_high: {
            value: 40,
            label: 'High temperature alarm',
            unit: '°C',
            desired: 30,
            syncStatus: 'pending',
            stuck: true,
          },
        },
      },
      alarms: [
        {
          alarmId: 0,
          type: 'offline',
          message: 'Node offline',
          severity: 'critical',
          startedAt: '2026-11-12T08:00:00Z',
          acknowledged: false,
          returnedToNormal: false,
        },
      ],
      checklist: { complete: true, items: [] },
    },
    {
      nodeId: 'tst_node-3',
      name: 'Gate',
      deviceId: 'AA:03',
      online: true,
      quality: 'fresh',
      values: { node: { uptime: { value: 99 } } },
      alarms: [],
      checklist: { complete: true, items: [] },
    },
  ],
}

const PACK_TOPIC_BODY =
  '# The sensor\n\n## Settings\n\ntemp_high is the high alarm threshold.\n\n## Alarms\n\nFive alarms.\n'

export function fakeHost(sites?: readonly SiteRef[]): FakeHost {
  const requests: FakeHost['requests'] = []
  const routes = new Map<string, Route>([
    ['GET /api/v1/facts/snapshot', () => ok(SNAPSHOT)],
    [
      'GET /api/v1/system/version',
      () =>
        ok({
          version: '1.2.3',
          coreVersion: '0.4.0',
          packContract: 'nodescale/v1alpha2',
          packs: [{ id: 'demo', version: '1.2.3' }],
        }),
    ],
    [
      'GET /api/v1/facts/packs',
      () =>
        ok([
          {
            id: 'demo',
            topics: [
              {
                name: 'environment-sensor',
                summary: 'The temperature and humidity node.',
                kind: 'guide',
              },
              {
                name: 'change-an-alarm-threshold',
                summary: 'Set a threshold and confirm it.',
                kind: 'operation',
              },
            ],
          },
        ]),
    ],
    [
      'GET /api/v1/facts/packs/demo/topics/environment-sensor',
      () =>
        ok({
          packId: 'demo',
          name: 'environment-sensor',
          summary: 'The temperature and humidity node.',
          kind: 'guide',
          body: PACK_TOPIC_BODY,
        }),
    ],
    [
      'GET /api/v1/facts/packs/demo/topics/change-an-alarm-threshold',
      () =>
        ok({
          packId: 'demo',
          name: 'change-an-alarm-threshold',
          summary: 'Set a threshold and confirm it.',
          kind: 'operation',
          body: '# Change\n\nUse set, then landed.\n',
        }),
    ],
    [
      'GET /api/v1/auth/me',
      () => ok({ username: 'pat', isAdmin: false, displayName: 'Pat' }),
    ],
  ])
  return {
    identity: {
      async caller() {
        return {
          subject: 'pat',
          kind: 'human',
          displayName: 'Pat',
          role: 'operator',
        }
      },
      async sites() {
        return (
          sites ?? [
            {
              id: 'site-1',
              name: 'North field',
              product: 'demo',
              gateways: [{ id: 'gw-1', name: 'North', online: true }],
            },
          ]
        )
      },
    },
    gateways: {
      async request(gatewayId, request) {
        requests.push({ gatewayId, request })
        const route =
          routes.get(`${request.method} ${request.path}`) ??
          routes.get(`${request.method} *`)
        if (!route)
          return {
            status: 404,
            body: {
              title: 'Not Found',
              detail: `no route ${request.method} ${request.path}`,
            },
          }
        return route(request, gatewayId)
      },
    },
    history: { history: async q => ({ node: q.nodeId, points: [] }) },
    requests,
    routes,
  }
}
