// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import { Suspense, type ReactElement } from 'react'
import {
  Badge,
  Box,
  Card,
  Collapse,
  Group,
  Stack,
  Table,
  Text,
  Tooltip,
  UnstyledButton,
} from '@mantine/core'
import { IconChevronDown, IconList, IconPencil } from '@tabler/icons-react'
import { Explainer, type ExplainerContent } from '@iot/ui/atoms'

import type {
  FeatureSetSchema,
  PropertyValueInfo,
} from '../../../shared/api/generated/types.gen'
import { getPropertyAnnotation } from '../../../shared/ui/property-annotation-slots'
import { PropertyCard } from './PropertyCard'
import { PropertyRow } from './PropertyRow'
import {
  featureSetLabel,
  originLabel,
  toFeatureSetCounts,
} from './properties.rules'
import styles from './FeatureSetSection.module.css'

/**
 * The one place the Reported / Target pairing is explained. The column is
 * Target rather than Desired: an operator setting a threshold is not wishing.
 */
const TARGET_COLUMN_EXPLAINER: ExplainerContent = {
  title: 'Reported vs Target',
  body:
    'Reported is the value the device last told us it holds. Target is the value you asked for. ' +
    'The two differ while a write is on its way. A write only counts as landed once Reported ' +
    'catches up, not when the device acknowledges receiving it.',
}

/** How the properties are laid out: the desktop table, the tablet's, or phone cards. */
export type PropertiesLayout = 'desktop' | 'tablet' | 'phone'

/*
  One set of column widths for every set's table, so the columns line up from
  one card to the next. Property takes what is left, so a long label wraps
  rather than truncates; Reported is wide enough for an asset tag's MAC address
  on one line (at a tablet's 12 px mono, 17 characters take 122.4 px, so its
  Reported column is 132 wide), and Reported and Target are right-aligned so
  decimal points stack. A tablet's cells are padded closer (styles.tablet), so a label like
  "High temperature alarm at" keeps to one line beside three value columns.
*/
const COLUMN_WIDTHS = {
  desktop: { type: 125, access: 125, reported: 170, target: 150, edit: 72 },
  tablet: { reported: 132, target: 89, edit: 36 },
} as const

export interface FeatureSetSectionProps {
  readonly deviceId: string
  readonly featureSet: FeatureSetSchema
  readonly values: Record<string, PropertyValueInfo> | undefined
  readonly isOnline: boolean
  readonly layout: PropertiesLayout
  /** Whether the signed-in role may write properties: the Edit column and the writable count are for it. */
  readonly canWrite: boolean
  readonly isCollapsed: boolean
  readonly onToggleCollapse: () => void
}

/**
 * What a composed pack has to say about one feature set
 * (`WebPack.propertyAnnotations`), or nothing. Nothing at all while a lazy
 * annotation loads: a line of supplementary text that fills in a moment later
 * needs no skeleton drawing the eye to it.
 */
function PropertyAnnotation({
  featureSet,
}: {
  readonly featureSet: string
}): ReactElement | null {
  const Annotation = getPropertyAnnotation(featureSet)
  if (!Annotation) return null
  return (
    <Box ml="auto">
      <Suspense fallback={null}>
        <Annotation />
      </Suspense>
    </Box>
  )
}

/**
 * One feature set: a collapsible header with its counts and any pack's
 * annotation, then its properties.
 */
export function FeatureSetSection({
  deviceId,
  featureSet,
  values,
  isOnline,
  layout,
  canWrite,
  isCollapsed,
  onToggleCollapse,
}: FeatureSetSectionProps): ReactElement {
  const { propertyCount, writableCount } = toFeatureSetCounts(
    featureSet.properties
  )
  const label = featureSetLabel(featureSet)
  const origin = originLabel(featureSet.origin)
  const description = featureSet.hints?.help || featureSet.description
  const item = (property: FeatureSetSchema['properties'][number]) => ({
    key: property.name,
    deviceId,
    featureSet: featureSet.name,
    property,
    value: values?.[property.name],
    isOnline,
  })

  return (
    <section aria-label={`Feature set ${featureSet.name}`}>
      <Card withBorder padding="md">
        <Stack gap="md">
          <UnstyledButton
            onClick={onToggleCollapse}
            aria-expanded={!isCollapsed}
            w="100%"
          >
            <Group gap="sm" wrap="nowrap">
              <IconChevronDown
                size={18}
                aria-hidden="true"
                style={{
                  opacity: 0.6,
                  transition: 'transform 150ms ease',
                  transform: isCollapsed ? 'rotate(-90deg)' : undefined,
                }}
              />
              {label === featureSet.name ? (
                <Text fw={500} ff="monospace">
                  {featureSet.name}
                </Text>
              ) : (
                <Group gap={6} wrap="nowrap">
                  <Text fw={500}>{label}</Text>
                  <Text size="xs" ff="monospace" c="dimmed">
                    {featureSet.name}
                  </Text>
                </Group>
              )}
              {origin && (
                <Tooltip label="Read from the application bundle this device runs">
                  <Badge size="sm" variant="outline" color="grape">
                    {origin}
                  </Badge>
                </Tooltip>
              )}
              <Badge
                size="sm"
                color="gray"
                leftSection={<IconList size={10} aria-hidden="true" />}
              >
                {propertyCount}
                <Text span inherit visibleFrom="sm">
                  {' '}
                  properties
                </Text>
              </Badge>
              {canWrite && writableCount > 0 && (
                <Badge
                  size="sm"
                  color="blue"
                  leftSection={<IconPencil size={10} aria-hidden="true" />}
                >
                  {writableCount}
                  <Text span inherit visibleFrom="sm">
                    {' '}
                    writable
                  </Text>
                </Badge>
              )}
              <PropertyAnnotation featureSet={featureSet.name} />
            </Group>
          </UnstyledButton>
          <Collapse in={!isCollapsed}>
            {/* The description belongs to the set's body: a collapsed set is
                its header alone, so a phone page of folded sets stays short. */}
            {description && (
              <Text size="sm" c="dimmed" mb="md">
                {description}
              </Text>
            )}
            {layout === 'phone' ? (
              <Stack gap="sm">
                {featureSet.properties.map(p => {
                  const { key, ...props } = item(p)
                  return <PropertyCard key={key} {...props} />
                })}
              </Stack>
            ) : (
              <Table
                striped
                highlightOnHover
                verticalSpacing="xs"
                layout="fixed"
                className={layout === 'tablet' ? styles['tablet'] : undefined}
              >
                <Table.Thead>
                  <Table.Tr>
                    <Table.Th>Property</Table.Th>
                    {layout === 'desktop' && (
                      <>
                        <Table.Th w={COLUMN_WIDTHS.desktop.type}>Type</Table.Th>
                        <Table.Th w={COLUMN_WIDTHS.desktop.access}>
                          Access
                        </Table.Th>
                      </>
                    )}
                    <Table.Th w={COLUMN_WIDTHS[layout].reported} ta="right">
                      Reported
                    </Table.Th>
                    <Table.Th w={COLUMN_WIDTHS[layout].target} ta="right">
                      <Group
                        gap={2}
                        wrap="nowrap"
                        align="center"
                        justify="flex-end"
                      >
                        Target
                        <Explainer
                          content={TARGET_COLUMN_EXPLAINER}
                          label="Explain the Reported and Target columns"
                          size={12}
                        />
                      </Group>
                    </Table.Th>
                    {canWrite && (
                      <Table.Th w={COLUMN_WIDTHS[layout].edit} ta="right">
                        Edit
                      </Table.Th>
                    )}
                  </Table.Tr>
                </Table.Thead>
                <Table.Tbody>
                  {featureSet.properties.map(p => {
                    const { key, ...props } = item(p)
                    return (
                      <PropertyRow
                        key={key}
                        layout={layout}
                        showEdit={canWrite}
                        {...props}
                      />
                    )
                  })}
                </Table.Tbody>
              </Table>
            )}
          </Collapse>
        </Stack>
      </Card>
    </section>
  )
}
