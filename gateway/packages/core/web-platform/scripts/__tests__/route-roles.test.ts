// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import { readFileSync } from 'node:fs'
import { describe, expect, it } from 'vitest'

import {
  DEFAULT_OUT,
  DEFAULT_SNAPSHOTS,
  collectRouteRoles,
  readSnapshots,
  renderRouteRoles,
} from '../route-roles.mjs'

const op = (role?: unknown) => (role === undefined ? {} : { 'x-min-role': role })

describe('route-roles', () => {
  it('the generated map matches the snapshots (run pnpm generate:api when this fails)', () => {
    const { table } = collectRouteRoles(readSnapshots(DEFAULT_SNAPSHOTS))
    expect(readFileSync(DEFAULT_OUT, 'utf8')).toBe(renderRouteRoles(table))
  })

  it('keys each operation by METHOD and the path as the document writes it, leaving out the public ones', () => {
    const { table, warnings } = collectRouteRoles([
      {
        name: 'demo.openapi.json',
        doc: {
          paths: {
            '/api/v1/nodes': { get: op('viewer') },
            '/api/v1/a/{id}': { post: op('operator') },
            '/api/v1/gateway/settings': { get: op('viewer'), put: op('owner') },
            '/api/v1/auth/login': { post: op() },
          },
        },
      },
    ])
    expect(Object.fromEntries(table)).toEqual({
      'GET /api/v1/nodes': 'viewer',
      'POST /api/v1/a/{id}': 'operator',
      'GET /api/v1/gateway/settings': 'viewer',
      'PUT /api/v1/gateway/settings': 'owner',
    })
    expect(warnings).toEqual([])
  })

  it('keeps the stricter role when two snapshots disagree, and warns', () => {
    const { table, warnings } = collectRouteRoles([
      { name: 'a.openapi.json', doc: { paths: { '/api/x': { post: op('operator') } } } },
      { name: 'b.openapi.json', doc: { paths: { '/api/x': { post: op('owner') } } } },
    ])
    expect(table.get('POST /api/x')).toBe('owner')
    expect(warnings).toHaveLength(1)
  })

  it('refuses a value that is not a role', () => {
    expect(() =>
      collectRouteRoles([
        { name: 'a.openapi.json', doc: { paths: { '/x': { get: op('admin') } } } },
      ])
    ).toThrow(/x-min-role "admin", not a role/)
  })

  it('renders sorted by path, then method, as a typed table', () => {
    const source = renderRouteRoles(
      new Map([
        ['PUT /api/b', 'owner'],
        ['GET /api/b', 'viewer'],
        ['POST /api/a', 'operator'],
      ])
    )
    expect(source).toContain(
      'export const ROUTE_ROLES = {\n' +
        "  'POST /api/a': 'operator',\n" +
        "  'GET /api/b': 'viewer',\n" +
        "  'PUT /api/b': 'owner',\n" +
        '} as const satisfies Record<string, Role>\n'
    )
    expect(source).toContain("import type { Role } from './types.gen'")
    expect(source).toContain('export type RouteOperation = keyof typeof ROUTE_ROLES')
  })
})
