// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import { MantineProvider } from '@mantine/core'

export function TestProviders({
  children,
}: {
  readonly children: React.ReactNode
}) {
  return <MantineProvider env="test">{children}</MantineProvider>
}
