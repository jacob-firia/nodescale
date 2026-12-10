// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/** Query keys for one device's log, as the gateway reads it from the node. */

export const deviceLogKeys = {
  all: ['device-log'] as const,
  detail: (nodeId: string, limit: number) =>
    [...deviceLogKeys.all, nodeId, { limit }] as const,
}
