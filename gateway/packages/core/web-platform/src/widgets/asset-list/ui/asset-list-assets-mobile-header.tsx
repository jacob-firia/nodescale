// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import { IconDevices } from '@tabler/icons-react'
import { CompactMobileHeader } from '@iot/ui/layouts'

export function AssetsMobileHeader(): React.ReactElement {
  return (
    <CompactMobileHeader
      icon={IconDevices}
      title="Site List"
      description="All devices across the mesh network"
    />
  )
}
