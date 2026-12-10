// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import type { ComponentType } from 'react'
import type { BrandConfig, BrandMarkProps } from '@iot/ui/theme'

import type { RouteOperation } from '../shared/lib/roles'

/** The brand the console draws: the wordmark, and the mark for the collapsed rail. */
export interface ConsoleBrand extends BrandConfig {
  readonly mark: ComponentType<BrandMarkProps>
}

/** One of the app's own rail entries. */
export interface ConsoleNavItem {
  readonly to: string
  readonly label: string
  readonly icon: ComponentType<{ size?: number }>
  /** Shown only to a role the gateway lets do this. */
  readonly operation?: RouteOperation
  /** A live badge, shown beside the label. */
  readonly badge?: ComponentType | undefined
}

/** What an app gives the console: its brand, the sign-in tagline and its rail. */
export interface ConsoleConfig {
  readonly brand: ConsoleBrand
  /** The line under the wordmark on the sign-in screens. */
  readonly tagline: string
  /** The app's own rail entries, in order; the packs' pages follow them. */
  readonly nav: readonly ConsoleNavItem[]
}
