// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * globalSetup for the `e2e-alarms` project: a reference-application
 * gateway-server of its own on the `learned_app` fleet, login off. The Alarms
 * page's test uploads the `climate` bundle and raises its alarms; on a server
 * of its own, no other file sees a gateway that already learned the bundle.
 */

import { createGatewayServerGlobalSetup } from '@iot/web-platform/shared/test-utils/e2e/global-setup'

export const { setup, teardown } = createGatewayServerGlobalSetup({
  scenario: 'learned_app',
  portFile: '.e2e-alarms-server-port',
})
