// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * GatewaySimplePageLayout — the gateway console's wrapper.
 *
 * Thin wrapper around @iot/ui SimplePageLayout that injects
 * usePageTitle (the browser-tab title) and the gateway-specific
 * MOBILE_HEADER_HEIGHT constant.
 */

import { SimplePageLayout as BaseSimplePageLayout } from '@iot/ui/layouts'
import type { SimplePageLayoutProps as BaseProps } from '@iot/ui/layouts'
import { usePageTitle } from '../../hooks/use-page-title'
import { MOBILE_HEADER_HEIGHT } from '../../config/layout-constants'
import { FreshnessProvider } from '../../lib/freshness'
import { FreshnessDot } from '../freshness-dot'

export type SimplePageLayoutProps = Omit<BaseProps, 'mobileHeaderHeight'>

export function SimplePageLayout(props: SimplePageLayoutProps) {
  usePageTitle(props.title)
  return (
    <FreshnessProvider>
      <BaseSimplePageLayout
        {...props}
        mobileHeaderHeight={MOBILE_HEADER_HEIGHT}
        actions={<FreshnessDot />}
      />
    </FreshnessProvider>
  )
}
