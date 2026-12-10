// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * The device log API over the platform client, for an app that uses it.
 * Kept out of the widget's barrel, like the mesh entity's: the
 * platform client brings the platform's stores, which an app with its own
 * client does not load.
 */

import { z } from 'zod'

import { fetchResource, mutateResource } from '../../../shared/lib/api-client'
import type { DeviceLogApi } from './device-log-api'

export const platformDeviceLogApi: DeviceLogApi = {
  get: path => fetchResource(path, z.unknown()),
  post: path => mutateResource(path, 'POST', z.unknown()),
}
