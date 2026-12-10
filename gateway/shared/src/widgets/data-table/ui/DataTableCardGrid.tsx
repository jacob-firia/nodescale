// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * DataTableCardGrid Component
 *
 * Card grid layout for DataTable when layout='card'.
 * Renders data as a responsive grid of cards using the renderCard prop.
 */

import {
  SimpleGrid,
  Box,
  Center,
  Text,
  Card,
  Stack,
  Skeleton,
} from '@mantine/core'
import { clsx } from 'clsx'
import type { RenderCardContext } from '../domain/data-table.types'
import interactiveStyles from '../../../shared/styles/interactive.module.css'
import classes from './DataTableCardGrid.module.css'

export interface DataTableCardGridProps<T> {
  data: T[]
  getRowId: (row: T) => string
  renderCard?:
    | ((row: T, context: RenderCardContext) => React.ReactNode)
    | undefined
  onRowClick?: ((row: T) => void) | undefined
  isLoading?: boolean | undefined
  emptyMessage?: React.ReactNode | undefined
  /** Number of skeleton cards to show during loading */
  skeletonCount?: number | undefined
}

/**
 * Default skeleton card for loading state
 */
function CardSkeleton() {
  return (
    <Card withBorder padding="md">
      <Stack gap="sm">
        <Skeleton height={20} width="60%" />
        <Skeleton height={14} width="40%" />
        <Skeleton height={32} width="100%" mt="sm" />
        <Skeleton height={14} width="80%" />
      </Stack>
    </Card>
  )
}

/**
 * Grid of cards for desktop card view mode.
 */
export function DataTableCardGrid<T>({
  data,
  getRowId,
  renderCard,
  onRowClick,
  isLoading,
  emptyMessage = 'No items found',
  skeletonCount = 8,
}: DataTableCardGridProps<T>) {
  const gridCols = { base: 1, sm: 2, lg: 3, xl: 4 }

  if (isLoading) {
    return (
      <Box p={{ base: 'sm', sm: 'md' }}>
        <SimpleGrid cols={gridCols} spacing="md">
          {Array.from({ length: skeletonCount }).map((_, i) => (
            <CardSkeleton key={i} />
          ))}
        </SimpleGrid>
      </Box>
    )
  }

  if (data.length === 0) {
    return (
      <Center py="xl">
        <Text c="dimmed">{emptyMessage}</Text>
      </Center>
    )
  }

  return (
    <Box p={{ base: 'sm', sm: 'md' }}>
      <SimpleGrid cols={gridCols} spacing="md">
        {data.map((item, index) => {
          const rowId = getRowId(item)
          const context: RenderCardContext = {
            isSelected: false,
            onToggleSelect: () => {},
            rowId,
          }

          const cardContent = renderCard ? (
            renderCard(item, context)
          ) : (
            <Card withBorder padding="md">
              <Text size="sm" c="dimmed">
                No card renderer provided
              </Text>
            </Card>
          )

          return (
            <Box
              key={rowId}
              className={clsx(
                classes['staggerItem'],
                onRowClick && interactiveStyles['interactiveCard']
              )}
              style={{
                animationDelay: `${Math.min(index * 50, 500)}ms`,
              }}
              onClick={onRowClick ? () => onRowClick(item) : undefined}
            >
              {cardContent}
            </Box>
          )
        })}
      </SimpleGrid>
    </Box>
  )
}
