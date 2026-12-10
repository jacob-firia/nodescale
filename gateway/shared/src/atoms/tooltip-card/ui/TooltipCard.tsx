// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import { Card } from '@mantine/core'

export interface TooltipCardProps {
  children: React.ReactNode
  className?: string
}

export function TooltipCard({
  children,
  className,
}: TooltipCardProps): React.ReactElement {
  return (
    <Card
      withBorder
      shadow="md"
      p="sm"
      radius="sm"
      {...(className !== undefined && { className })}
    >
      {children}
    </Card>
  )
}
