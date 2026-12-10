// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * GatewayTabbedSectionLayout — the gateway console's wrapper.
 *
 * Thin wrapper around @iot/ui TabbedSectionLayout that injects
 * usePageTitle (the browser-tab title) and MOBILE_HEADER_HEIGHT.
 */

import { TabbedSectionLayout as BaseTabbedSectionLayout } from '@iot/ui/layouts'
import type { TabbedSectionLayoutProps as BaseProps } from '@iot/ui/layouts'
import { usePageTitle } from '../../hooks/use-page-title'
import { MOBILE_HEADER_HEIGHT } from '../../config/layout-constants'
import { FreshnessProvider } from '../../lib/freshness'
import { FreshnessDot } from '../freshness-dot'

export type TabbedSectionLayoutProps = Omit<BaseProps, 'mobileHeaderHeight'>

export function TabbedSectionLayout(props: TabbedSectionLayoutProps) {
  usePageTitle(props.title)
  return (
    <FreshnessProvider>
      <BaseTabbedSectionLayout
        {...props}
        mobileHeaderHeight={MOBILE_HEADER_HEIGHT}
        actions={<FreshnessDot />}
      />
    </FreshnessProvider>
  )
}
