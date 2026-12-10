// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * Per-worker setup for the `e2e-alarms` project: the URL globals the API client
 * and the harness dial, and the scenario guard. Runs after `vitest.setup.ts`.
 */

import { installE2ESetup } from '@iot/web-platform/shared/test-utils/e2e'

installE2ESetup({ portFile: '.e2e-alarms-server-port', project: 'e2e-alarms' })
