// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import { execFileSync, spawn, type ChildProcess } from 'node:child_process'
import {
  existsSync,
  mkdtempSync,
  readdirSync,
  rmSync,
  writeFileSync,
  unlinkSync,
} from 'node:fs'
import { createServer, type AddressInfo } from 'node:net'
import { tmpdir } from 'node:os'
import { join, resolve, dirname } from 'node:path'
import { fileURLToPath } from 'node:url'

import type { Role } from '../../api/generated/types.gen'
import { ROLE_USERS } from './role-users'
import { E2E_BOOT_SCENARIO } from './scenario-guard'

const __dir = dirname(fileURLToPath(import.meta.url))

/**
 * The gateway-server folders to try at one level of the upward walk: the
 * `gateway-server/` directly in `dir`, then a `gateway-server/` in any of
 * its immediate subfolders, in name order.
 */
function gatewayServerCandidates(dir: string): string[] {
  const nested: string[] = []
  try {
    for (const entry of readdirSync(dir, { withFileTypes: true })) {
      if (entry.isDirectory() && entry.name !== 'node_modules')
        nested.push(join(dir, entry.name, 'gateway-server'))
    }
  } catch {
    // An unreadable folder offers no nested candidates.
  }
  return [join(dir, 'gateway-server'), ...nested.sort()]
}

/**
 * The gateway-server folder that holds an application's entry script: the
 * first `gateway-server/` holding `script`, either directly in a folder or
 * one subfolder down, from this module upward. The framework's own gateway
 * project has no application runner (it has the image's entry point, which
 * `gatewayServerLaunch` falls back to); a repository that includes the
 * framework can keep its runners in a gateway-server folder of its own,
 * above the framework's checkout. `E2E_GATEWAY_SERVER_DIR` names the folder
 * outright.
 */
export function findGatewayServerDir(
  script: string,
  from: string = __dir
): string {
  const named = process.env.E2E_GATEWAY_SERVER_DIR
  if (named) return resolve(named)
  for (let dir = resolve(from); ; dir = dirname(dir)) {
    for (const candidate of gatewayServerCandidates(dir)) {
      if (existsSync(join(candidate, script))) return candidate
    }
    if (dirname(dir) === dir)
      throw new Error(
        `no gateway-server folder holding ${script} above ${from}; set E2E_GATEWAY_SERVER_DIR`
      )
  }
}
/**
 * The framework's own way to serve the reference application: the gateway
 * image's entry point, which applies the mock-mesh defaults itself.
 */
const FRAMEWORK_ENTRY = 'src/cli/serve/run.py'
const FRAMEWORK_ENTRY_ARGS = ['run', 'python', '-m', 'src.cli.serve.run']

/** The reference application's runner in a repository that includes the framework. */
const REFERENCE_RUNNER = 'main_demo_local.py'

/** Which gateway-server to start: a product's runner, and whether it must exist. */
export interface GatewayServerRunner {
  /**
   * A product's own entry script, looked for upward from this module (or in
   * `E2E_GATEWAY_SERVER_DIR`). Unset: the reference application's.
   */
  readonly runner?: string
  /**
   * Fail when the runner is not found. Unset: required when the caller named
   * a runner, since falling back would start a different product; not
   * required for the reference application.
   */
  readonly requireRunner?: boolean
}

/**
 * Where and how to start the gateway-server: the runner when it is found.
 * When it is not and it is not required (a clone of the framework alone),
 * the framework's own gateway project is started through its entry point,
 * which serves the reference application.
 */
export function gatewayServerLaunch(
  options: GatewayServerRunner = {},
  from: string = __dir
): { dir: string; args: string[] } {
  const script = options.runner ?? REFERENCE_RUNNER
  const required = options.requireRunner ?? options.runner !== undefined
  try {
    const dir = findGatewayServerDir(script, from)
    if (required || existsSync(join(dir, script)))
      return { dir, args: ['run', 'python', script] }
    // E2E_GATEWAY_SERVER_DIR named a folder without the runner.
    if (existsSync(join(dir, FRAMEWORK_ENTRY)))
      return { dir, args: FRAMEWORK_ENTRY_ARGS }
    return { dir, args: ['run', 'python', script] }
  } catch (err) {
    if (required) throw err
    return {
      dir: findGatewayServerDir(FRAMEWORK_ENTRY, from),
      args: FRAMEWORK_ENTRY_ARGS,
    }
  }
}

// The port file is the handshake between this globalSetup and the per-worker
// setup file that reads it into `__GATEWAY_URL__`. It is resolved against the
// CWD — the package vitest was invoked in — rather than against this module,
// because this harness is shared: writing it beside this file would give every
// consuming package and every e2e project one shared path, and two of them
// running their servers at once would overwrite each other's port. Each
// consumer's e2e setup file resolves the same name against its own root,
// which is that same CWD.
const DEFAULT_PORT_FILE = '.e2e-server-port'
// 60s, not 20s: a cold boot runs the full alembic chain, loads the MockNet
// scenario, and may rebuild the firmware SIL — on a dev machine running
// several gateway servers concurrently that can exceed 20s. The poll loop
// exits as soon as the server is healthy, so a generous budget costs nothing.
const HEALTH_TIMEOUT_MS = 60_000
const HEALTH_POLL_MS = 500

/** How many advertise+poll cycles it takes to auto-commission a fleet. */
const SEED_CYCLES = 4
/**
 * Settle between an advertise and the poll that follows it. The advertisement
 * is a broadcast the mock nodes answer asynchronously, so a poll issued in the
 * same tick can outrun the last node's registration — which surfaces much later
 * as a 404 on a node the scenario clearly declares.
 */
const SEED_SETTLE_MS = 500

export interface GatewayServerSetupOptions extends GatewayServerRunner {
  /** MockNet scenario to boot (`DEV_MOCKNET_DEFAULT_SCENARIO`). */
  readonly scenario?: string
  /** Port-file basename, resolved against the CWD. Must be unique per project. */
  readonly portFile?: string
  /**
   * Settings the runner reads beyond the plain ones every gateway-server
   * takes (`API_PORT`, `DB_URL`, the mock fleet's scenario and control port).
   */
  readonly env?: Readonly<Record<string, string>>
  /**
   * `'unclaimed'` boots with login on and no users file, as a new gateway
   * starts: nothing is seeded (the dev routes need a session). Once it
   * answers, a setup code from `gw-setup-code new`, as the person with the box
   * gets one, is written beside the port file (`setupCodeFile(portFile)`) for
   * the test that claims the gateway; the server's own output must not hold it.
   * `'roles'` boots with login on and one user per role (`ROLE_USERS`); the
   * fleet is seeded signed in as the owner, and each test signs in as the
   * role it checks.
   */
  readonly auth?: 'unclaimed' | 'roles'
}

/** Where an `auth: 'unclaimed'` project's globalSetup writes the gateway's setup code. */
export function setupCodeFile(portFile: string): string {
  return `${portFile}.setup-code`
}

/** The environment for the gateway-server, on `port` with `scenario`. */
function serverEnv(
  options: GatewayServerSetupOptions,
  port: number,
  scenario: string
): Record<string, string> {
  const plain = {
    API_PORT: String(port),
    DEV_MOCKNET_CONTROL_PORT: '0',
    DEV_MOCKNET_DEFAULT_SCENARIO: scenario,
    DB_URL: 'sqlite://',
  }
  if (options.runner !== undefined) return { ...plain, ...options.env }
  // The reference application: its runner takes port, scenario, control port
  // and database from DEMO_* so it can run beside another product's dev
  // server, and a test sets all four so it shares nothing with a running one.
  // The framework's entry point reads the plain settings and the product, so
  // both are given and either way of starting it gets the same gateway.
  return {
    ...plain,
    DEMO_API_PORT: String(port),
    DEMO_MOCKNET_SCENARIO: scenario,
    DEMO_MOCKNET_CONTROL_PORT: '0',
    DEMO_DB_URL: 'sqlite://',
    GATEWAY_PRODUCT: 'demo',
    ...options.env,
  }
}

/** Advertises and polls until every node the mock fleet runs is a node. */
async function untilFleetRegistered(
  port: number,
  session: Record<string, string>,
  seed: (path: string) => Promise<void>
): Promise<void> {
  const get = async <T>(path: string): Promise<T> => {
    const r = await fetch(`http://localhost:${port}/api/v1${path}`, {
      headers: session,
    })
    if (!r.ok) throw new Error(`GET ${path} answered ${r.status}`)
    return ((await r.json()) as { data: T }).data
  }
  const { nodeCount } = await get<{ nodeCount: number }>('/dev/mocknet/status')
  const deadline = Date.now() + HEALTH_TIMEOUT_MS
  for (;;) {
    const { totalCount } = await get<{ totalCount: number }>('/nodes')
    if (totalCount >= nodeCount) break
    if (Date.now() > deadline) {
      throw new Error(
        `only ${totalCount} of ${nodeCount} mock nodes registered`
      )
    }
    await seed('advertise')
    await new Promise(r => setTimeout(r, SEED_SETTLE_MS))
    await seed('poll')
    await new Promise(r => setTimeout(r, SEED_SETTLE_MS))
  }
  console.log(`[e2e] ${nodeCount} mock nodes registered`)
}

/** Writes one user per role into `usersFile` with the gateway's own user tool. */
function writeRoleUsers(serverDir: string, usersFile: string): void {
  for (const [role, user] of Object.entries(ROLE_USERS)) {
    execFileSync(
      'uv',
      [
        'run',
        'python',
        '-m',
        'src.cli.auth.usermgr',
        usersFile,
        'add',
        '--user',
        user.username,
        '--role',
        role,
        '--password',
        user.password,
      ],
      { cwd: serverDir, stdio: 'ignore' }
    )
  }
}

/** A new setup code for the gateway on `usersFile`: `gw-setup-code new`'s output. */
function newSetupCode(serverDir: string, usersFile: string): string {
  return execFileSync(
    'uv',
    [
      'run',
      'python',
      '-m',
      'src.cli.auth.setup_code',
      '--users-file',
      usersFile,
      'new',
    ],
    { cwd: serverDir, encoding: 'utf8', stdio: ['ignore', 'pipe', 'ignore'] }
  ).trim()
}

/** Signs in as `role`'s user; the session cookie, as a request header. */
async function signIn(
  port: number,
  role: Role
): Promise<Record<string, string>> {
  const r = await fetch(`http://localhost:${port}/api/v1/auth/login`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(ROLE_USERS[role]),
  })
  const cookie = r.headers.get('set-cookie')?.split(';')[0]
  if (!r.ok || !cookie) {
    throw new Error(`signing in as the ${role} failed: ${r.status}`)
  }
  return { cookie }
}

async function findFreePort(): Promise<number> {
  return new Promise((res, rej) => {
    const srv = createServer()
    srv.listen(0, () => {
      const port = (srv.address() as AddressInfo).port
      srv.close(() => res(port))
    })
    srv.on('error', rej)
  })
}

async function waitForHealth(port: number, path: string): Promise<void> {
  const url = `http://localhost:${port}${path}`
  const deadline = Date.now() + HEALTH_TIMEOUT_MS
  while (Date.now() < deadline) {
    try {
      const r = await fetch(url)
      if (r.ok) return
    } catch {
      /* not ready */
    }
    await new Promise(r => setTimeout(r, HEALTH_POLL_MS))
  }
  throw new Error(
    `Gateway server failed to start within ${HEALTH_TIMEOUT_MS}ms`
  )
}

/**
 * Build a `{ setup, teardown }` pair that boots a dedicated gateway-server on
 * one MockNet scenario.
 *
 * ONE PROJECT PER SCENARIO, ALWAYS. A scenario switch on a running server is
 * not reversible: the gateway accumulates the union of every scenario it has
 * seen and treats device identity as sticky, so after switching away and back
 * it still reports the other scenario's nodes and still schedules their
 * feature sets. `scenario-guard.ts` asserts against exactly that. A suite whose
 * fleet differs from the boot fleet gets its own vitest project pointing here
 * with its own `scenario` and its own `portFile`.
 */
export function createGatewayServerGlobalSetup(
  options: GatewayServerSetupOptions = {}
) {
  const scenario = options.scenario ?? E2E_BOOT_SCENARIO
  const portFileName = options.portFile ?? DEFAULT_PORT_FILE
  const portFile = resolve(process.cwd(), portFileName)
  const label = options.runner ?? 'reference application'
  const unclaimed = options.auth === 'unclaimed'
  const roles = options.auth === 'roles'
  let authDir: string | null = null
  let serverProcess: ChildProcess | null = null
  // The firmware library (FIRMWARE_TFTP_ROOT) of this run: an uploaded bundle
  // lands here, never in the default /srv/tftp of a real gateway.
  let libraryDir: string | null = null

  async function setup() {
    const port = await findFreePort()
    console.log(
      `[e2e] Starting ${label} gateway-server on port ${port} (${scenario})...`
    )

    libraryDir = mkdtempSync(join(tmpdir(), 'e2e-firmware-library-'))
    const launch = gatewayServerLaunch(options)
    const serverDir = launch.dir
    if (unclaimed || roles) authDir = mkdtempSync(join(tmpdir(), 'e2e-auth-'))
    if (roles && authDir) writeRoleUsers(serverDir, join(authDir, 'users.json'))
    serverProcess = spawn('uv', launch.args, {
      cwd: serverDir,
      env: {
        ...process.env,
        ...serverEnv(options, port, scenario),
        MESH_COAP_PORT: '0',
        MESH_UDP_PORT: '0',
        DEV_ENABLE_DEV_ENDPOINTS: 'true',
        DEV_DISABLE_AUTH: unclaimed || roles ? 'false' : 'true',
        ...(authDir ? { AUTH_USERS_FILE: join(authDir, 'users.json') } : {}),
        DEV_USE_MOCK_FIRMWARE: 'true',
        MESH_AUTO_START_LOOPS: 'false',
        FIRMWARE_TFTP_ROOT: libraryDir,
      },
      stdio: ['ignore', 'pipe', 'pipe'],
      // Detach so the child becomes the leader of its own process group.
      // Teardown then signals the whole group via process.kill(-pid, ...) —
      // catches uv's launcher fork and any uvicorn worker forks that a
      // single-PID kill would leave as orphans.
      detached: true,
    })

    // Everything the server writes, to show that no setup code is in it.
    const output: string[] = []
    const readCode = (l: string) => {
      output.push(l)
    }
    serverProcess.stdout?.on('data', (d: Buffer) => {
      const l = d.toString().trim()
      readCode(l)
      if (l) console.log(`[gateway-server] ${l}`)
    })
    serverProcess.stderr?.on('data', (d: Buffer) => {
      const l = d.toString().trim()
      readCode(l)
      if (l) console.error(`[gateway-server] ${l}`)
    })
    serverProcess.on('exit', (code, signal) => {
      if (code !== 0 || signal !== null)
        console.error(`[e2e] Server exited code=${code} signal=${signal}`)
    })

    if (unclaimed) {
      // Login is on, so only the public setup status answers before a claim.
      await waitForHealth(port, '/api/v1/setup/status')
      if (!authDir)
        throw new Error('an unclaimed gateway needs its users folder')
      const setupCode = newSetupCode(serverDir, join(authDir, 'users.json'))
      if (!/^[2-9A-Z]{4}-[2-9A-Z]{4}-[2-9A-Z]{4}$/.test(setupCode))
        throw new Error(`gw-setup-code new printed no setup code: ${setupCode}`)
      const plain = setupCode.replace(/-/g, '')
      if (output.some(l => l.includes(setupCode) || l.includes(plain)))
        throw new Error("a setup code is in the gateway-server's output")
      writeFileSync(setupCodeFile(portFile), setupCode)
      writeFileSync(portFile, String(port))
      console.log(`[e2e] Unclaimed gateway server ready on port ${port}`)
      return
    }
    // With login on, the dev routes that seed the fleet need the owner's
    // session; without it they need nothing.
    let session: Record<string, string> = {}
    if (roles) {
      await waitForHealth(port, '/api/v1/setup/status')
      session = await signIn(port, 'owner')
    } else {
      await waitForHealth(port, '/api/v1/gateway/status')
    }

    // Start the MockNetwork so setNodeState commands work.
    console.log('[e2e] Starting MockNetwork...')
    const startRes = await fetch(
      `http://localhost:${port}/api/v1/dev/mocknet/toggle`,
      {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', ...session },
        body: JSON.stringify({ enabled: true }),
      }
    )
    if (!startRes.ok) {
      const text = await startRes.text()
      throw new Error(`Failed to start MockNetwork: ${startRes.status} ${text}`)
    }
    console.log('[e2e] MockNetwork started')

    // Seed mock nodes: each advertise+poll cycle registers the nodes that
    // answered the previous advertise, so a fleet needs about as many cycles as
    // it has nodes. SEED_CYCLES covers the four-node scenarios too.
    console.log(
      `[e2e] Seeding mock nodes (${SEED_CYCLES} advertise+poll cycles)...`
    )
    const base = `http://localhost:${port}/api/v1/dev`
    // A seed call the gateway refuses leaves the fleet empty and every test
    // after it failing on a missing device, so a refusal stops setup here.
    const seed = async (path: string) => {
      const r = await fetch(`${base}/${path}`, {
        method: 'POST',
        headers: session,
      })
      if (!r.ok) {
        throw new Error(
          `seeding: POST ${path} answered ${r.status} ${await r.text()}`
        )
      }
    }
    for (let i = 0; i < SEED_CYCLES; i++) {
      await seed('advertise')
      await new Promise(r => setTimeout(r, SEED_SETTLE_MS))
      await seed('poll')
      await new Promise(r => setTimeout(r, SEED_SETTLE_MS))
    }
    console.log('[e2e] Mock nodes seeded')

    // Disable the seed-refresh task by unregistering the world tags it
    // re-applies. The default scenario (which the harness uses) seeds
    // welder_cart (0xABCDEF010001) and inspector_badge (0xABCDEF010002)
    // observations onto tst_node-1 and tst_node-2, then re-applies them
    // every 5 s via `_refresh_seeded_observations`. Without disabling the
    // refresh, asset-tag e2e tests race the periodic re-application —
    // resetTagRegistry runs, then 0–5 s later the seed task re-fills the
    // registry mid-test. Unregistering the world tags makes
    // `_apply_initial_observations` raise on the first re-apply, which
    // crashes the seed-refresh task (it has a try/except around the loop
    // that exits on any non-cancellation error). 404 here is harmless —
    // the tag was never registered or already cleaned up.
    console.log('[e2e] Disabling seed-refresh task...')
    for (const mac of ['AB:CD:EF:01:00:01', 'AB:CD:EF:01:00:02']) {
      const r = await fetch(
        `http://localhost:${port}/api/v1/dev/mocknet/world-tags/${encodeURIComponent(mac)}`,
        { method: 'DELETE', headers: session }
      )
      if (!r.ok && r.status !== 404) {
        console.warn(
          `[e2e] unregister world-tag ${mac} returned ${r.status} (continuing)`
        )
      }
    }
    // Trigger one more advertise+poll so the now-orphaned scanner observations
    // (which point at MACs the world registry no longer knows) are pruned and
    // the registry settles into a clean state before tests start.
    await seed('advertise')
    await new Promise(r => setTimeout(r, 200))
    await seed('poll')
    console.log('[e2e] Seed-refresh task disabled')

    // With login on, the tests sign in as roles that cannot drive the dev
    // routes, so no harness advertises again once they start: the fleet must
    // be registered before setup ends.
    if (roles) await untilFleetRegistered(port, session, seed)

    writeFileSync(portFile, String(port))
    console.log(`[e2e] Gateway server ready on port ${port}`)
  }

  async function teardown() {
    if (serverProcess) {
      console.log('[e2e] Shutting down gateway-server...')
      const pid = serverProcess.pid
      if (pid !== undefined) {
        killGroup(pid, 'SIGTERM')
      }
      await new Promise<void>(res => {
        const t = setTimeout(() => {
          if (pid !== undefined) {
            killGroup(pid, 'SIGKILL')
          }
          res()
        }, 5000)
        serverProcess?.on('exit', () => {
          clearTimeout(t)
          res()
        })
      })
      serverProcess = null
    }
    for (const file of [portFile, setupCodeFile(portFile)]) {
      try {
        unlinkSync(file)
      } catch {
        /* may not exist */
      }
    }
    if (authDir) {
      rmSync(authDir, { recursive: true, force: true })
      authDir = null
    }
    if (libraryDir) {
      rmSync(libraryDir, { recursive: true, force: true })
      libraryDir = null
    }
  }

  return { setup, teardown }
}

function killGroup(pid: number, signal: NodeJS.Signals): void {
  try {
    // Negative PID signals the entire process group (set up via detached: true).
    process.kill(-pid, signal)
  } catch {
    /* ESRCH: group already gone — benign */
  }
}

// The default pair (the reference application's gateway on the default
// fleet), so a project can name this module directly as its `globalSetup`.
export const { setup, teardown } = createGatewayServerGlobalSetup()
