// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import type { KeyboardEvent } from 'react'

/**
 * Returns an onKeyDown handler that calls `handler` on Enter or Space,
 * matching the native button keyboard contract.
 *
 * Usage: <Card role="button" tabIndex={0} onKeyDown={onActivate(handler)}>
 */
export function onActivate(handler: () => void) {
  return (e: KeyboardEvent) => {
    if (e.key === 'Enter' || e.key === ' ') {
      e.preventDefault()
      handler()
    }
  }
}
