// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import { Box, Center, Skeleton, Text } from '@mantine/core'

interface MapLoadingSkeletonProps {
  readonly className?: string
}

export function MapLoadingSkeleton({
  className,
}: MapLoadingSkeletonProps): React.ReactElement {
  return (
    <Box pos="relative" w="100%" h="100%" className={className}>
      <Skeleton height="100%" width="100%" radius={0} />
      <Center
        pos="absolute"
        top={0}
        left={0}
        right={0}
        bottom={0}
        style={{ pointerEvents: 'none' }}
      >
        <Text c="dimmed" size="sm">
          Loading map...
        </Text>
      </Center>
    </Box>
  )
}
