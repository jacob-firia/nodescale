// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * The per-worker half of an e2e project's wiring.
 *
 * `createGatewayServerGlobalSetup` (this directory's `global-setup.ts`) is the
 * other half: it runs once in the main process, boots a gateway-server and
 * writes the port to a file. This runs in every worker and reads that file back
 * into the globals the harness dials. A project needs both, and both are
 * parameterised by the same two values — which scenario, which port file — so
 * neither is app-level knowledge.
 *
 * WHAT IS DELIBERATELY NOT HERE: composing the packs under test. Registering a
 * pack is the consumer's own statement about what its build is, and it differs
 * per consumer — an app composes its packs, a pack's own tests compose that
 * pack, a demo shell composes nothing. It is also an import side effect rather
 * than a value, so it cannot be passed in; the consumer's setup file imports
 * its own composition root above its call to this function, and module
 * evaluation order does the rest. Nothing here can forget to, because nothing
 * here knows about it.
 *
 * That matters more than it looks. Without composition, generic surfaces render
 * their empty-registry fallbacks and quietly assert nothing: `settings-form`
 * reads `getSettingsSections('Infrastructure')`, whose contract is that an
 * unregistered group is empty, so a test that renders `SettingsPageContainer`
 * un-composed gets a settings page with no pack sections and passes.
 */

import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'
import { afterEach } from 'vitest'
import { cleanup } from '@testing-library/react'
import { installScenarioGuard } from './scenario-guard'
import { setupCodeFile } from './global-setup'

export interface E2ESetupOptions {
  /** Port-file basename written by this project's globalSetup. */
  readonly portFile: string
  /** Project name, named in the scenario-guard failure message. */
  readonly project: string
  /**
   * Keep the session cookie the gateway sets, as a browser would, and send it
   * back on every request. Node's fetch keeps no cookies, so a project whose
   * gateway runs with login on needs this to stay signed in.
   */
  readonly cookies?: boolean
}

/** Wrap `globalThis.fetch` with one cookie jar: every `Set-Cookie` kept, sent back on each request. */
function installCookieJar(): void {
  const jar = new Map<string, string>()
  const fetchWithoutCookies = globalThis.fetch.bind(globalThis)
  globalThis.fetch = async (input, init) => {
    const headers = new Headers(init?.headers)
    if (jar.size > 0)
      headers.set('Cookie', [...jar].map(([k, v]) => `${k}=${v}`).join('; '))
    const response = await fetchWithoutCookies(input, { ...init, headers })
    for (const line of response.headers.getSetCookie()) {
      const [pair = ''] = line.split(';')
      const at = pair.indexOf('=')
      if (at <= 0) continue
      const name = pair.slice(0, at).trim()
      const value = pair.slice(at + 1).trim()
      if (value === '' || /max-age=0/i.test(line)) jar.delete(name)
      else jar.set(name, value)
    }
    return response
  }
}

/**
 * Install a project's e2e worker setup: DOM cleanup, the scenario guard, and
 * the gateway-server URL globals.
 *
 * The port file is resolved against `process.cwd()` — the package vitest was
 * invoked in — which is the same rule `createGatewayServerGlobalSetup` writes
 * it under, rather than the setup file's own directory. Agreeing explicitly is
 * what lets a consumer put its setup file wherever it likes.
 */
export function installE2ESetup({
  portFile,
  project,
  cookies = false,
}: E2ESetupOptions): void {
  if (cookies) installCookieJar()

  // Guarantee DOM cleanup between every e2e test.
  // @testing-library/react's auto-cleanup hook does not reliably fire in this
  // jsdom Vitest project (possibly because the module is imported mid-test and
  // the afterEach registration races with Vitest's scheduler). Registering it
  // here in the setupFiles ensures it always runs.
  afterEach(() => {
    cleanup()
  })

  installScenarioGuard(project)

  try {
    const port = readFileSync(resolve(process.cwd(), portFile), 'utf-8').trim()
    const g = globalThis as {
      __API_BASE_URL__?: string
      __GATEWAY_URL__?: string
    }
    g.__API_BASE_URL__ = `http://localhost:${port}/api/v1`
    g.__GATEWAY_URL__ = `http://localhost:${port}`
  } catch {
    throw new Error(
      `E2E server port file '${portFile}' not found. Is globalSetup running? ` +
        'Check that the gateway-server subprocess started successfully.'
    )
  }
}

/**
 * The setup code an `auth: 'unclaimed'` project's globalSetup took from
 * `gw-setup-code new`, read from the file it wrote beside the port file.
 */
export function readSetupCode(portFile: string): string {
  return readFileSync(
    resolve(process.cwd(), setupCodeFile(portFile)),
    'utf-8'
  ).trim()
}
