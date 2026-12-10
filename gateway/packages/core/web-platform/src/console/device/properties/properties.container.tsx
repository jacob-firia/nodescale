// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import { useCallback, useMemo, useState, type ReactElement } from 'react'
import {
  ActionIcon,
  Alert,
  Button,
  Group,
  Skeleton,
  Stack,
  Text,
  TextInput,
} from '@mantine/core'
import {
  IconAlertCircle,
  IconRefresh,
  IconSearch,
  IconX,
} from '@tabler/icons-react'
import { toast } from 'sonner'
import { useMediaQuery } from '@mantine/hooks'
import { useIsMobile } from '@iot/ui/shared/hooks'
import { matchQueryStatus } from '@iot/ui/shared/lib/match-query-status'
import { useCan } from '../../../shared/hooks/use-can'
import { DisabledReason } from '../../../shared/ui/disabled-reason'

import type {
  AdvancedSchemaResponse,
  AdvancedValuesResponse,
} from '../../../shared/api/generated/types.gen'
import { FeatureSetSection, type PropertiesLayout } from './FeatureSetSection'
import {
  useAdvancedProperties,
  useRefreshProperties,
} from './properties.queries'
import { filterFeatureSets } from './properties.rules'

/** Writing a property: what the Edit column, the pencils and the writable counts are for. */
const WRITE_OPERATION =
  'PATCH /api/v1/nodes/{node_id}/advanced/properties/{feature_set}/{property_name}'

/**
 * The device's Properties tab: every feature set the node reports, each
 * property's reported value beside its target, inline edits and the force-read
 * of volatile properties. A product's console may extend it with cases its own
 * packs add.
 */
export function PropertiesContainer({
  deviceId,
}: {
  readonly deviceId: string
}): ReactElement {
  const query = useAdvancedProperties(deviceId)
  const refresh = useRefreshProperties(deviceId)

  const onRefresh = () =>
    refresh.mutate(undefined, {
      onError: error =>
        toast.error('Failed to refresh properties', {
          description: error.message,
        }),
    })

  return matchQueryStatus(query, {
    pending: () => <PropertiesSkeleton />,
    error: error => (
      <Alert color="red" icon={<IconAlertCircle size={16} />}>
        <Text size="sm" fw={500}>
          Failed to load properties
        </Text>
        <Text size="sm">
          {error instanceof Error ? error.message : 'Unknown error'}
        </Text>
      </Alert>
    ),
    success: ([schema, values]) => (
      <PropertiesView
        deviceId={deviceId}
        schema={schema}
        values={values}
        onRefresh={onRefresh}
        isRefreshing={refresh.isPending}
      />
    ),
  })
}

function PropertiesSkeleton(): ReactElement {
  return (
    <Stack gap="md" aria-label="Loading properties">
      <Skeleton h={36} />
      <Skeleton h={160} />
      <Skeleton h={160} />
    </Stack>
  )
}

function PropertiesView({
  deviceId,
  schema,
  values,
  onRefresh,
  isRefreshing,
}: {
  readonly deviceId: string
  readonly schema: AdvancedSchemaResponse
  readonly values: AdvancedValuesResponse
  readonly onRefresh: () => void
  readonly isRefreshing: boolean
}): ReactElement {
  // Refresh asks the node for every value now, which only an operator may; it
  // shows no state, so a role below that does not get it at all.
  const canRefresh = useCan('POST /api/v1/nodes/{node_id}/advanced/refresh')
  const canWrite = useCan(WRITE_OPERATION)
  const isPhone = useIsMobile()
  const isTablet = useMediaQuery('(max-width: 74.99em)') ?? false
  const layout: PropertiesLayout = isPhone ? 'phone' : isTablet ? 'tablet' : 'desktop'
  const [search, setSearch] = useState('')
  // The sets whose open-or-closed state the person has flipped. A phone opens
  // the first set alone (the device's own application data, the reason to open
  // this tab on a phone) and the platform's sets after it closed, so the page
  // is one set's cards and a few headers rather than every property as a card.
  const [flipped, setFlipped] = useState<ReadonlySet<string>>(new Set())

  const featureSets = useMemo(
    () => Object.values(schema.featureSets),
    [schema.featureSets]
  )
  const shown = useMemo(
    () => filterFeatureSets(featureSets, search),
    [featureSets, search]
  )
  const isSearching = search.trim() !== ''

  const toggle = useCallback((name: string) => {
    setFlipped(prev => {
      const next = new Set(prev)
      if (next.has(name)) next.delete(name)
      else next.add(name)
      return next
    })
  }, [])
  const isCollapsed = (name: string, index: number) =>
    (layout === 'phone' && index > 0 && !isSearching) !== flipped.has(name)

  const updated = values.timestamp.format('datetime')

  return (
    <Stack gap="md">
      <Stack gap={4}>
        <Group
          justify="space-between"
          align={layout === 'phone' ? 'flex-start' : 'center'}
          wrap="nowrap"
          gap="sm"
          style={layout === 'phone' ? { flexDirection: 'column' } : undefined}
        >
          <Text size="sm" c="dimmed">
            {values.online
              ? 'Values update every 5 s.'
              : 'Device offline. Only persistent (NV) properties can be edited; the change applies on reconnect.'}{' '}
            {/* The time is kept whole: where the line runs out (beside the
                Refresh button, or on a phone) it breaks before the time
                rather than inside the date. */}
            <span style={{ whiteSpace: 'nowrap' }}>
              Last updated {updated}.
            </span>
          </Text>
          {canRefresh && (
            <Button
              size="xs"
              variant="light"
              leftSection={<IconRefresh size={14} />}
              onClick={onRefresh}
              loading={isRefreshing}
              style={{ flexShrink: 0 }}
            >
              Refresh
            </Button>
          )}
        </Group>
        <DisabledReason operation={WRITE_OPERATION} />
      </Stack>

      {featureSets.length > 0 && (
        <TextInput
          placeholder="Search properties by name or description..."
          leftSection={<IconSearch size={16} aria-hidden="true" />}
          rightSection={
            isSearching ? (
              <ActionIcon
                size="sm"
                variant="subtle"
                color="gray"
                onClick={() => setSearch('')}
                aria-label="Clear search"
              >
                <IconX size={14} />
              </ActionIcon>
            ) : undefined
          }
          value={search}
          onChange={e => setSearch(e.currentTarget.value)}
          aria-label="Search properties"
        />
      )}

      {shown.map((fs, index) => (
        <FeatureSetSection
          key={fs.name}
          deviceId={deviceId}
          featureSet={fs}
          values={values.values[fs.name]}
          isOnline={values.online}
          layout={layout}
          canWrite={canWrite}
          isCollapsed={isCollapsed(fs.name, index)}
          onToggleCollapse={() => toggle(fs.name)}
        />
      ))}

      {shown.length === 0 && isSearching && (
        <Alert color="gray" icon={<IconAlertCircle size={16} />}>
          No properties match &ldquo;{search.trim()}&rdquo;
        </Alert>
      )}
      {featureSets.length === 0 && (
        <Alert color="blue" icon={<IconAlertCircle size={16} />}>
          No feature sets available for this device.
        </Alert>
      )}
    </Stack>
  )
}
