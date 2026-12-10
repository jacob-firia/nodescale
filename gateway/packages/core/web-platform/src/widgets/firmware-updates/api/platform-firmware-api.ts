// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * The firmware screens' API over the platform client, for an app that uses
 * it. Kept out of the widget's barrel, like the device log's: the platform
 * client brings the platform's stores, which an app with its own client does
 * not load. The screens parse each answer with their own schemas, so this
 * only carries requests.
 */

import { z } from 'zod'

import { fetchResource, mutateResource } from '../../../shared/lib/api-client'
import type { FirmwareApi } from './firmware-api'

export const platformFirmwareApi: FirmwareApi = {
  get: path => fetchResource(path, z.unknown()),
  send: (method, path, body) => mutateResource(path, method, z.unknown(), body),
  upload: (path, form) => mutateResource(path, 'POST', z.unknown(), form),
}
