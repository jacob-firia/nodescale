// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * Per-worker setup for the `e2e` project: reads the port the globalSetup wrote
 * into the URL globals the API client and the harness dial, and holds the
 * project to its scenario. Runs after `vitest.setup.ts`.
 *
 * The reference application composes no pack, so there is no composition
 * import here; its device screens read the gateway's schema and values alone.
 */

import { installE2ESetup } from '@iot/web-platform/shared/test-utils/e2e'

installE2ESetup({ portFile: '.e2e-server-port', project: 'e2e' })
