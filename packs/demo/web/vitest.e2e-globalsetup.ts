// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * globalSetup for the `e2e` project: one reference-application gateway-server
 * (`main_demo_local.py`, no product pack) on the `learned_app` MockNet fleet,
 * whose tst_node-1 runs an application bundle from the gateway's library.
 *
 * One project per scenario, always: a scenario switch on a running server
 * cannot be undone (see `@iot/web-platform`'s `global-setup.ts`).
 */

import { createGatewayServerGlobalSetup } from '@iot/web-platform/shared/test-utils/e2e/global-setup'

export const { setup, teardown } = createGatewayServerGlobalSetup({
  scenario: 'learned_app',
  portFile: '.e2e-server-port',
})
