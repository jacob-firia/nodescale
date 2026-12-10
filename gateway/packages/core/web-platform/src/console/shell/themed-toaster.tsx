// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import type { ReactElement } from 'react'
import { useComputedColorScheme } from '@mantine/core'
import { Toaster } from 'sonner'

/**
 * Where the console's notifications ("Name saved", "Password changed")
 * show: bottom right, in the success and error colours, in the page's
 * colour scheme.
 */
export function ThemedToaster(): ReactElement {
  const colorScheme = useComputedColorScheme('light')
  return (
    <Toaster
      position="bottom-right"
      richColors
      closeButton
      theme={colorScheme}
    />
  )
}
