// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * The alarm-count rule over the web platform's own source: no surface adds
 * alarm-count fields together to decide what needs attention. The sweep and
 * its reasoning are in `shared/test-utils/alarm-count-sweep`; every package
 * that renders an alarm count runs it over its own source.
 */

import { dirname, resolve } from 'node:path'
import { fileURLToPath } from 'node:url'
import { describeAlarmCountSweep } from '../../../shared/test-utils/alarm-count-sweep'

describeAlarmCountSweep(
  resolve(dirname(fileURLToPath(import.meta.url)), '../../..')
)
