// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * The generic half of the E2E harness.
 *
 * What is here boots and drives a gateway-server and asserts against the
 * surfaces any product's build serves; what a kind means is not. The line
 * follows the OpenAPI snapshots rather than names: alarms, nodes, asset
 * tags, power/battery, gateway settings and the whole mocknet dev API are declared in `demo.openapi.json`, so they are here, while
 * every schema a pack adds is declared in that pack's snapshot only, so its
 * handles, constants and reads stay with the pack that contributes them.
 *
 * A shell with no pack registered, such as the reference application's
 * console, can therefore write e2e tests against the platform alone.
 */

export { FrontendE2EHarness } from './harness'
export { DeviceHandle } from './device-handle'
export { TagScanningHandle } from './tag-scanning-handle'
export { createApiHelpers, type ApiHelpers } from './api-helpers'
export {
  ALARM_STATE,
  NODE_ALARM,
  CHARGE_PHASE,
  PWR_FAULT,
  E2E_TIMEOUT,
} from './constants'
export { installScenarioGuard, E2E_BOOT_SCENARIO } from './scenario-guard'
export { installE2ESetup, type E2ESetupOptions } from './setup'
export { DeviceContextRoute } from './device-context-route'

// Every module in this group, so the barrel is the group's whole surface.
// A named re-export is not enough on its own — `export { x } from './x'`
// publishes one binding and leaves that module's types and siblings
// unreachable — and a consumer reaches this group only through this subpath.
export * from './api-helpers'
export * from './constants'
export * from './device-context-route'
export * from './device-handle'
export * from './global-setup'
export * from './harness'
export * from './role-users'
export * from './scenario-guard'
export * from './setup'
export * from './tag-scanning-handle'
