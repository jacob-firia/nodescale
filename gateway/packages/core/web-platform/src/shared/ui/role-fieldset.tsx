// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import type { ReactNode } from 'react'
import { Fieldset } from '@mantine/core'

import { DisabledReasonView } from './disabled-reason'

import { useCan } from '../hooks/use-can'
import { minimumRole, type RouteOperation } from '../lib/roles'

interface RoleFieldsetProps {
  /** The operation the form's controls perform, as `'METHOD /path'`. */
  readonly operation: RouteOperation
  readonly children: ReactNode
}

/**
 * Wraps a form's controls. For a role the gateway would refuse `operation`,
 * every control inside is disabled (a native disabled fieldset) and a line says
 * which role can change them; the values still read.
 */
export function RoleFieldset({ operation, children }: RoleFieldsetProps) {
  const allowed = useCan(operation)
  return (
    <Fieldset variant="unstyled" disabled={!allowed} p={0} m={0}>
      {!allowed && <DisabledReasonView need={minimumRole(operation)} mb="sm" />}
      {children}
    </Fieldset>
  )
}
