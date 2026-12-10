// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * globalSetup for the `e2e-auth` project: a reference-application
 * gateway-server with login on and no users file, as a new gateway boots. It
 * seeds no nodes (the dev routes need a session) and writes a setup code from
 * gw-setup-code new beside its port file.
 */

import { createGatewayServerGlobalSetup } from '@iot/web-platform/shared/test-utils/e2e/global-setup'

export const { setup, teardown } = createGatewayServerGlobalSetup({
  scenario: 'learned_app',
  portFile: '.e2e-auth-server-port',
  auth: 'unclaimed',
})
