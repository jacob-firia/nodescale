// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * globalSetup for the `e2e-roles` project: a reference-application
 * gateway-server with login on and one user per role, its fleet seeded
 * signed in as the owner.
 */

import { createGatewayServerGlobalSetup } from '@iot/web-platform/shared/test-utils/e2e/global-setup'

export const { setup, teardown } = createGatewayServerGlobalSetup({
  scenario: 'learned_app',
  portFile: '.e2e-roles-server-port',
  auth: 'roles',
})
