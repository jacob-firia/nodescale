// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * Firmware: the library's kinds and versions, and a node's progress through an
 * update in words. Product-neutral domain shared by every app's firmware
 * screens (such as the demo's `widgets/firmware-updates`). Pure: no React, no
 * API client. The served target list's query is in `./api`
 * (`@iot/web-platform/entities/firmware/api`); its pure query options, which
 * carry no client, are re-exported here.
 */

export * from './model/firmware-processor'
export * from './model/firmware-filename'
export * from './model/firmware-version'
export * from './model/firmware-progress'
export * from './model/firmware-library'
export * from './model/firmware-versions'
export {
  FIRMWARE_TARGETS_STALE_MS,
  firmwareTargetsKey,
  firmwareTargetsQuery,
} from './api/firmware-targets.query'
