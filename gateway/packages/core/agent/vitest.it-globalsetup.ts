// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * One reference-application gateway-server on the `demo_default` mock fleet
 * for the integration tier, started the way the console's e2e tier starts its
 * own; the port is written to `.agent-it-server-port`.
 */

import { createGatewayServerGlobalSetup } from '@iot/web-platform/shared/test-utils/e2e/global-setup'

export const { setup, teardown } = createGatewayServerGlobalSetup({
  scenario: 'demo_default',
  portFile: '.agent-it-server-port',
})
