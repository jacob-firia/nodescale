// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * Where the e2e harness starts a gateway-server: the folder holding the
 * application's entry script, found upward from the harness. The framework's
 * own gateway project has no application runner, and a repository that
 * includes the framework can keep them in a `gateway-server/` of its own
 * (directly in a folder or one subfolder down); with none, the
 * reference application starts through the framework's entry point.
 */

import { afterEach, describe, expect, test } from 'vitest'
import { mkdirSync, mkdtempSync, rmSync, writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { findGatewayServerDir, gatewayServerLaunch } from './global-setup'

/**
 * The folder a repository keeps the framework in. Its name is that
 * repository's choice, so the tests give it one of their own.
 */
const CORE = 'framework'

const made: string[] = []

/** A folder tree under a fresh temporary root; `files` are paths below it. */
function tree(files: string[]): string {
  const root = mkdtempSync(join(tmpdir(), 'e2e-gateway-dir-'))
  made.push(root)
  for (const file of files) {
    const path = join(root, file)
    mkdirSync(join(path, '..'), { recursive: true })
    writeFileSync(path, '')
  }
  return root
}

afterEach(() => {
  delete process.env.E2E_GATEWAY_SERVER_DIR
  for (const root of made.splice(0))
    rmSync(root, { recursive: true, force: true })
})

describe('findGatewayServerDir', () => {
  test('finds the gateway-server beside the gateway folder the harness is in', () => {
    const root = tree(['gateway/gateway-server/main_local.py'])
    const from = join(root, 'gateway/packages/core/web-platform/src/e2e')
    expect(findGatewayServerDir('main_local.py', from)).toBe(
      join(root, 'gateway/gateway-server')
    )
  })

  test("passes over the framework's gateway project, which has no entry script", () => {
    const root = tree([
      `${CORE}/gateway/gateway-server/pyproject.toml`,
      'host/gateway-server/main_demo_local.py',
    ])
    const from = join(
      root,
      `${CORE}/gateway/packages/core/web-platform/src/e2e`
    )
    expect(findGatewayServerDir('main_demo_local.py', from)).toBe(
      join(root, 'host/gateway-server')
    )
  })

  test('takes the folder E2E_GATEWAY_SERVER_DIR names', () => {
    process.env.E2E_GATEWAY_SERVER_DIR = '/somewhere/gateway-server'
    expect(findGatewayServerDir('main_local.py', '/anywhere')).toBe(
      '/somewhere/gateway-server'
    )
  })

  test('says what is missing when no folder holds the script', () => {
    const root = tree(['gateway/gateway-server/pyproject.toml'])
    expect(() =>
      findGatewayServerDir('main_local.py', join(root, 'gateway'))
    ).toThrow(/no gateway-server folder holding main_local.py/)
  })
})

describe('gatewayServerLaunch', () => {
  const ENTRY = ['run', 'python', '-m', 'src.cli.serve.run']

  test("starts the reference application through the framework's entry point when no runner exists", () => {
    const root = tree(['gateway/gateway-server/src/cli/serve/run.py'])
    const from = join(root, 'gateway/packages/core/web-platform/src/e2e')
    expect(gatewayServerLaunch({}, from)).toEqual({
      dir: join(root, 'gateway/gateway-server'),
      args: ENTRY,
    })
  })

  test("prefers the reference application's runner above the framework's checkout", () => {
    const root = tree([
      `${CORE}/gateway/gateway-server/src/cli/serve/run.py`,
      'host/gateway-server/main_demo_local.py',
    ])
    const from = join(root, `${CORE}/gateway/packages/core/web-platform/src/e2e`)
    expect(gatewayServerLaunch({}, from)).toEqual({
      dir: join(root, 'host/gateway-server'),
      args: ['run', 'python', 'main_demo_local.py'],
    })
  })

  test('uses the entry point in the folder E2E_GATEWAY_SERVER_DIR names when it has no runner', () => {
    const root = tree(['gw/src/cli/serve/run.py'])
    process.env.E2E_GATEWAY_SERVER_DIR = join(root, 'gw')
    expect(gatewayServerLaunch({}, '/anywhere')).toEqual({
      dir: join(root, 'gw'),
      args: ENTRY,
    })
  })

  test("starts the host's own runner when the caller names it", () => {
    const root = tree([
      `${CORE}/gateway/gateway-server/src/cli/serve/run.py`,
      'host/gateway-server/main_host.py',
    ])
    const from = join(root, `${CORE}/gateway/packages/core/web-platform/src/e2e`)
    expect(gatewayServerLaunch({ runner: 'main_host.py' }, from)).toEqual({
      dir: join(root, 'host/gateway-server'),
      args: ['run', 'python', 'main_host.py'],
    })
  })

  test('a runner the caller names is required unless it says otherwise', () => {
    const root = tree(['gateway/gateway-server/src/cli/serve/run.py'])
    const from = join(root, 'gateway')
    expect(() => gatewayServerLaunch({ runner: 'main_host.py' }, from)).toThrow(
      /no gateway-server folder holding main_host.py/
    )
    expect(
      gatewayServerLaunch({ runner: 'main_host.py', requireRunner: false }, from)
    ).toEqual({ dir: join(root, 'gateway/gateway-server'), args: ENTRY })
  })

  test("requireRunner holds the reference application to its runner too", () => {
    const root = tree(['gateway/gateway-server/src/cli/serve/run.py'])
    expect(() =>
      gatewayServerLaunch({ requireRunner: true }, join(root, 'gateway'))
    ).toThrow(/no gateway-server folder holding main_demo_local.py/)
  })
})
