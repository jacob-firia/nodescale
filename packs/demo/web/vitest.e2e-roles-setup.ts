// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * Per-worker setup for the `e2e-roles` project: the gateway's URL, and a
 * cookie jar, since Node's fetch keeps no session cookie and login is on.
 */

import { installE2ESetup } from '@iot/web-platform/shared/test-utils/e2e'

installE2ESetup({
  portFile: '.e2e-roles-server-port',
  project: 'e2e-roles',
  cookies: true,
})
