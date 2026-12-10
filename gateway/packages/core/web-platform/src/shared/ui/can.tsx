// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import type { ReactNode } from 'react'

import { useCan } from '../hooks/use-can'
import type { RouteOperation } from '../lib/roles'

interface CanProps {
  /** The operation the children perform, as `'METHOD /path'`. */
  readonly do: RouteOperation
  readonly children: ReactNode
  /** Shown instead when the role may not, if anything. */
  readonly fallback?: ReactNode
}

/** Renders its children only for a role the gateway lets do `do`. */
export function Can({ do: operation, children, fallback = null }: CanProps) {
  return <>{useCan(operation) ? children : fallback}</>
}
