// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * Node status visual configuration.
 * Single source of truth for status icons, colors, and labels.
 * Uses thermal color tokens for ISA-101 compliance.
 */

import {
  IconOctagonFilled,
  IconTriangleFilled,
  IconCircleCheck,
  IconCircleDashed,
  IconCircleFilled,
  IconClock,
} from '@tabler/icons-react'

import { createStatusConfig } from '../../../shared/lib/create-status-config'

// ---------------------------------------------------------------------------
// Status Config
// ---------------------------------------------------------------------------

export type NodeStatusKey =
  | 'alarm'
  | 'acknowledged'
  | 'rtn'
  | 'normal'
  | 'offline'
  | 'online'
  | 'pending'

type NodeStatusConfig = {
  readonly icon: React.ElementType
  readonly color: string
  readonly label: string
  readonly shortLabel: string
}

const nodeStatus = createStatusConfig({
  config: {
    alarm: {
      icon: IconOctagonFilled,
      color: 'thermal-critical',
      label: 'Alarm',
      shortLabel: 'Alarm',
    },
    acknowledged: {
      icon: IconTriangleFilled,
      color: 'thermal-warning',
      label: 'Acknowledged',
      shortLabel: 'Ack',
    },
    rtn: {
      icon: IconTriangleFilled,
      color: 'thermal-caution',
      label: 'RTN',
      shortLabel: 'RTN',
    },
    normal: {
      icon: IconCircleCheck,
      color: 'thermal-normal',
      label: 'Normal',
      shortLabel: 'Normal',
    },
    offline: {
      icon: IconCircleDashed,
      color: 'thermal-offline',
      label: 'Offline',
      shortLabel: 'Offline',
    },
    online: {
      icon: IconCircleFilled,
      color: 'thermal-normal',
      label: 'Online',
      shortLabel: 'Online',
    },
    pending: {
      icon: IconClock,
      color: 'thermal-offline',
      label: 'Pending',
      shortLabel: 'Pending',
    },
  } satisfies Record<NodeStatusKey, NodeStatusConfig>,
})

export const NODE_STATUS_CONFIG = nodeStatus.config

// ---------------------------------------------------------------------------
// StatusIconKey — domain-layer abstraction for presenters
// ---------------------------------------------------------------------------

/**
 * ISA-101 status icon key — shape conveys severity for color-blind users.
 * Used by domain presenters (kind presenters, fleet commands) that must remain
 * React-free.
 * The UI layer resolves these keys to actual icon components via STATUS_ICON_TO_COMPONENT.
 */
type StatusIconKey = 'octagon' | 'triangle' | 'circle-dashed' | 'circle-check'

export const STATUS_ICON_TO_COMPONENT: Record<
  StatusIconKey,
  React.ElementType
> = {
  octagon: IconOctagonFilled,
  triangle: IconTriangleFilled,
  'circle-dashed': IconCircleDashed,
  'circle-check': IconCircleCheck,
}
