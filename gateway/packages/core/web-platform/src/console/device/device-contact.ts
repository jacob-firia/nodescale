// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * A device's mesh contact, as the freshness dot reads it: on the device page's
 * header and on every roster row. Pure.
 */
import type { ContactBearing } from '../../shared/lib/freshness'

import type { GenericNodeViewModel } from '../../shared/api/generated/types.gen'

/** The poll-loop fields the freshness dot is fed from. */
export type DeviceContactInput = Pick<
  GenericNodeViewModel,
  | 'lastSeen'
  | 'isOnline'
  | 'failedPolls'
  | 'maxFailedPolls'
  | 'nextPollAt'
  | 'pollIntervalSec'
>

/**
 * The device's mesh contact as the shared freshness dot reads it: the gateway's
 * last successful poll, its online verdict, and its poll-loop facts. These are
 * the gateway's own stamps, never a browser fetch time.
 */
export function toDeviceContact(device: DeviceContactInput): ContactBearing {
  return {
    lastSeen: device.lastSeen,
    online: device.isOnline,
    failedPolls: device.failedPolls,
    maxFailedPolls: device.maxFailedPolls,
    nextPollAt: device.nextPollAt,
    pollIntervalSec: device.pollIntervalSec,
  }
}
