// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * AlarmsTable Component
 *
 * Reusable alarms table with filtering, sorting, pagination, and detail view.
 * Used by:
 * - AlarmsPage (standalone /alarms route)
 * - a pack's section alarms tab (auto-filtered to that pack's kinds)
 *
 * Uses AppShell.Aside for detail view via the global aside store.
 * Uses DataTable's declarative filter system via filterConfig.
 */

import { useMemo, useCallback, useEffect, useRef } from 'react'
import { useSearchParams } from 'react-router-dom'
import { IconBellRinging } from '@tabler/icons-react'
import {
  DataTable,
  useCompactFilters,
  useDataTable,
  type DataTableColumn,
  type SortOption,
} from '@iot/ui/widgets/data-table'
import { useIsMobile } from '@iot/ui/shared/hooks'
import { FullBleedLayout } from '@iot/ui/layouts'
import { Box, Group, Text, Title } from '@mantine/core'
import { CompactMobileHeader } from '@iot/ui/layouts'
import type { AlarmDetail as Alarm } from '../../../shared/api/generated/types.gen'
import type { AlarmFilters } from '../../../shared/lib/filters.schema'
import type { Timestamp } from '../../../shared/lib/timestamp'
import type { NavigationContext } from '../../../shared/lib/navigation-context'
import { DeviceNameLink } from '../../../shared/ui/device-name-link'
import {
  useAlarmList,
  AlarmTypeBadge,
  AlarmStateBadge,
  AlarmDetailContent,
  AlarmMobileCard,
  alarmValueFormat,
  findNextAcknowledgeable,
  getAcknowledgeButtonState,
  type KindWordedAlarm,
} from '../../../entities/alarm'
import { activeDeviceKind, type DeviceKind } from '@iot/web-platform'
import { useDeviceViewModels } from '../../../entities/device'
import { withKindAlarmWording } from '../model/kind-alarm-wording'
import { getAlarmFilterConfig } from '../../../features/filter-alarms'
import {
  useAcknowledgeAlarm,
  AlarmAcknowledgeButton,
} from '../../../features/acknowledge-alarm'
import { useTemperatureFormatter } from '../../../shared/hooks/use-temperature-formatter'
import { useTimezoneStore } from '../../../app/stores/timezone-store'
import { useAlarmsStore } from '../../../app/stores/alarms-store'
import { useAsideStore } from '../../../app/stores/aside-store'
import { useRoleMayDo } from '../../../shared/lib/roles'

/** The widest a tablet's device name runs before it ends in an ellipsis. */
const TABLET_NAME_CAP = 160

const BOX_FLEX_STYLE = {
  display: 'flex',
  flexDirection: 'column' as const,
  flex: 1,
  minHeight: 0,
} as const
const BOX_P = { base: 0, sm: 'md' } as const
const GROUP_FLEX_SHRINK_STYLE = { flexShrink: 0 } as const

const ALARM_SORT_OPTIONS: SortOption[] = [
  { value: 'timestamp', label: 'Time' },
  { value: 'type', label: 'Type' },
  { value: 'nodeName', label: 'Device' },
]

/**
 * Composes the acknowledge-alarm feature into a slot for AlarmDetailContent (FSD composition).
 * Renders nothing for a role the gateway would refuse the acknowledge.
 */
export function AcknowledgeSlot({
  alarm,
  onAcknowledged,
}: {
  alarm: Alarm
  onAcknowledged?: () => void
}) {
  const ack = useAcknowledgeAlarm()
  const canAcknowledge = useRoleMayDo(
    'POST /api/v1/alarms/{alarm_id}/acknowledge'
  )
  if (!canAcknowledge) return null
  return (
    <>
      <AlarmAcknowledgeButton
        alarm={alarm}
        onAcknowledge={() =>
          ack.mutate(
            { alarmId: alarm.id },
            { onSuccess: () => onAcknowledged?.() }
          )
        }
        isPending={ack.isPending}
      />
      <div role="alert" aria-live="polite">
        {ack.isError && (
          <Text size="sm" c="red" mt={4}>
            Failed to acknowledge alarm
          </Text>
        )}
      </div>
    </>
  )
}

const COPY_LINE_STYLE = { display: 'block' } as const

/**
 * Where to look for the recovered alarms, naming the control that is on
 * screen: the State select on a desktop, the Filters button that holds it on
 * a tablet or phone. One sentence a line, so the second can wrap evenly.
 */
function NothingInAlarmCopy() {
  const compact = useCompactFilters()
  return (
    <>
      <span style={COPY_LINE_STYLE}>
        Alarms that returned to normal are still recorded.
      </span>
      <span style={COPY_LINE_STYLE}>
        {compact
          ? 'Open Filters and set State to All States to see them.'
          : 'Set State to All States to see them.'}
      </span>
    </>
  )
}

export interface AlarmsTableProps {
  /** Scope the list to one registered device kind (its role name). */
  deviceType?: DeviceKind
  /** Filter to a specific node (for device detail views) */
  nodeId?: string
  /** Optional subheader title */
  title?: string
  /**
   * Optional navigation context threaded through the device-name links in
   * each row. Lets the destination device-detail page render the correct
   * breadcrumb trail (e.g. "Site → Alarms → N-5") and highlight the
   * right sidebar section. When omitted, falls back to the default Site List
   * trail on the detail page.
   */
  navContext?: NavigationContext
}

export function AlarmsTable({
  deviceType,
  nodeId,
  title,
  navContext,
}: AlarmsTableProps) {
  const isMobile = useIsMobile()
  const tempFormatter = useTemperatureFormatter()
  // The site's units for an alarm's values, and for its kind's wording of them.
  const alarmFormat = useMemo(
    () => alarmValueFormat(tempFormatter),
    [tempFormatter]
  )
  const tz = useTimezoneStore(state => state.timezone)

  // Column definitions - memoized to avoid recreation on each render
  // Column order answers the operator's questions in the order they ask
  // them while scanning an alarm summary: when did it happen, which row,
  // what kind, then the detail. Time leads because the table sorts by it by
  // default (newest first), and a sort key the eye cannot find in the
  // left-most column makes a descending list look unordered.
  const columns: DataTableColumn<KindWordedAlarm>[] = useMemo(
    () => [
      {
        accessorKey: 'timestamp',
        header: 'Time',
        size: 180,
        // A timestamp read across a line break is easy to misread.
        fit: 'content',
        enableSorting: true,
        cell: ({ getValue }) => (getValue() as Timestamp).format('datetime'),
        // A tablet's narrower table keeps the day and the minute.
        tabletCell: row => row.timestamp.format('short'),
        cardLabel: 'Time',
        priority: 'essential',
      },
      {
        accessorKey: 'nodeName',
        header: 'Device Name',
        // Shares the room the other columns leave with the message and the
        // sensor, by how much each has to show, so the row still fits when
        // the alarm detail drawer narrows the table.
        fit: 'fill',
        enableSorting: true,
        truncate: true,
        cell: ({ row }) => (
          <DeviceNameLink
            deviceId={row.original.nodeId}
            name={row.original.nodeName}
            truncate
            {...(navContext && { navContext })}
          />
        ),
        // On a tablet the header takes two lines, and the name one: as wide
        // as it is, up to a cap, then cut with an ellipsis. Left to wrap like
        // the message, the column would shrink to the name's longest word and
        // break the name, since the two-line header does not hold it open.
        tabletWrap: true,
        tabletCell: row => (
          <Box
            maw={TABLET_NAME_CAP}
            style={{
              overflow: 'hidden',
              textOverflow: 'ellipsis',
              whiteSpace: 'nowrap',
            }}
          >
            <DeviceNameLink
              deviceId={row.nodeId}
              name={row.nodeName}
              {...(navContext && { navContext })}
            />
          </Box>
        ),
        cardLabel: 'Device',
        cardCell: row => (
          <DeviceNameLink
            deviceId={row.nodeId}
            name={row.nodeName}
            truncate
            {...(navContext && { navContext })}
          />
        ),
        priority: 'essential',
      },
      {
        accessorKey: 'type',
        header: 'Type',
        size: 110,
        // A type's pill is as wide as its label; it is never cut.
        fit: 'content',
        enableSorting: true,
        cell: ({ row }) => (
          <AlarmTypeBadge
            type={row.original.type}
            color={row.original.typeColor}
          />
        ),
        cardLabel: 'Type',
        cardCell: row => (
          <AlarmTypeBadge type={row.type} color={row.typeColor} />
        ),
        // The message names the kind of alarm, so a tablet gives the type's
        // room to the message.
        priority: 'medium',
      },
      {
        accessorKey: 'message',
        header: 'Message',
        // The message, with the device name, gives way when the row is short
        // of room, so the pills stay whole and the last column stays on
        // screen.
        fit: 'fill',
        enableSorting: false,
        truncate: true,
        // On a tablet the message wraps onto lines rather than being cut,
        // spaced as small text so its two lines keep the row short.
        tabletWrap: true,
        tabletCell: row => <Text size="sm">{row.message}</Text>,
        cardLabel: 'Message',
        priority: 'high',
      },
      {
        id: 'state',
        header: 'State',
        size: 90,
        fit: 'content',
        enableSorting: false,
        cell: ({ row }) => (
          <AlarmStateBadge
            active={row.original.active}
            acknowledged={row.original.acknowledged}
          />
        ),
        cardLabel: 'State',
        cardCell: row => (
          <AlarmStateBadge
            active={row.active}
            acknowledged={row.acknowledged}
          />
        ),
        priority: 'essential',
      },
      {
        accessorKey: 'sensorName',
        header: 'Sensor',
        // Most alarms name no sensor, so this takes only the width it needs.
        fit: 'fill',
        truncate: true,
        enableSorting: false,
        nullDisplay: 'dash',
        cardLabel: 'Sensor',
        showInCard: false,
        priority: 'low',
      },
      {
        accessorKey: 'sensorValue',
        header: 'Value',
        size: 80,
        enableSorting: false,
        // The alarm's value, in the unit of its threshold.
        cell: ({ getValue, row }) =>
          alarmFormat.value(getValue() as number, row.original.thresholdUnit),
        nullDisplay: 'dash',
        cardLabel: 'Value',
        showInCard: false,
        numeric: true,
        priority: 'low',
      },
    ],
    // `tz` is a rebuild trigger, not a value input: no cell reads it (a
    // Timestamp formats itself from the store at render), but a timezone change
    // must produce new column identities so the table re-renders every cell
    // rather than reusing memoised output. Dropping it would also orphan the
    // subscription above.
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [alarmFormat, tz, navContext]
  )

  // Compute hidden filters from deviceType and nodeId props
  const hiddenFilters = useMemo((): Partial<AlarmFilters> | undefined => {
    const f: Partial<AlarmFilters> = {}
    // `deviceType` is already a role name, so it goes straight through, and
    // any kind a pack registers filters without core listing it.
    if (deviceType) f.role = deviceType
    if (nodeId) f.nodeId = nodeId
    return Object.keys(f).length > 0 ? f : undefined
  }, [deviceType, nodeId])

  // Filter out Node column when viewing a specific node's alarms.
  // With an alarm's detail panel open beside the table, Sensor and Value go
  // too: the panel shows both for the alarm open, and the message takes
  // their room.
  const panelOpen = useAlarmsStore(state => state.selectedAlarmId != null)
  const visibleColumns = useMemo(() => {
    const beside = new Set(['sensorName', 'sensorValue'])
    return columns.filter(col => {
      const key = 'accessorKey' in col ? col.accessorKey : undefined
      if (nodeId && key === 'nodeName') return false
      if (panelOpen && key != null && beside.has(String(key))) return false
      return true
    })
  }, [nodeId, panelOpen, columns])

  const filterConfig = useMemo(
    () => getAlarmFilterConfig(deviceType),
    [deviceType]
  )

  const { tableProps, query } = useDataTable<Alarm, AlarmFilters>({
    useQueryFn: useAlarmList,
    filterConfig,
    defaultSort: { sortBy: 'timestamp', sortOrder: 'desc' },
    defaultPageSize: 25,
    pageSizeOptions: [25, 50],
    hiddenFilters,
  })
  const { pagination, onPageChange } = tableProps

  // Each row in its device kind's words: the record carries only the data
  // model's label, and the device's view model holds the threshold and the
  // reading the label leaves out.
  const { data: deviceViewModels } = useDeviceViewModels()
  const rows = useMemo(
    () =>
      withKindAlarmWording(
        tableProps.data,
        deviceViewModels,
        activeDeviceKind,
        alarmFormat
      ),
    [tableProps.data, deviceViewModels, alarmFormat]
  )

  const { selectedAlarmId, selectAlarmId, closeDetailPanel } = useAlarmsStore()
  const { openAside, closeAside, reset: resetAside } = useAsideStore()
  const pendingAdvanceRef = useRef<number | false>(false)
  const [searchParams, setSearchParams] = useSearchParams()

  // Sync ?selected= URL param to alarm store on mount (deep-link from an overview page)
  const deepLinkAppliedRef = useRef(false)
  useEffect(() => {
    if (deepLinkAppliedRef.current) return
    const selectedFromUrl = searchParams.get('selected')
    if (selectedFromUrl) {
      deepLinkAppliedRef.current = true
      selectAlarmId(selectedFromUrl)
      setSearchParams({}, { replace: true })
    }
  }, [searchParams, selectAlarmId, setSearchParams])

  // Derive selected alarm from query data to ensure it stays in sync after mutations
  const selectedAlarm = useMemo(() => {
    if (!selectedAlarmId) return null
    return rows.find(alarm => alarm.id === selectedAlarmId) ?? null
  }, [selectedAlarmId, rows])

  // Auto-advance: find next acknowledgeable alarm after ack
  const handleAlarmAcknowledged = useCallback(
    (acknowledgedId: string) => {
      const items = query.data?.items ?? []
      const nextId = findNextAcknowledgeable(acknowledgedId, items)

      if (nextId) {
        selectAlarmId(nextId)
      } else if (pagination.page < pagination.totalPages) {
        // No candidate on this page — try next page
        onPageChange(pagination.page + 1)
        pendingAdvanceRef.current = pagination.page + 1
      } else {
        // No more candidates anywhere — close the panel
        closeDetailPanel()
        closeAside()
      }
    },
    [
      query.data?.items,
      selectAlarmId,
      closeDetailPanel,
      closeAside,
      pagination,
      onPageChange,
    ]
  )

  // Cross-page advance: when page data settles after a pendingAdvance page change,
  // scan the new page for the first acknowledgeable alarm
  useEffect(() => {
    if (pendingAdvanceRef.current === false || query.isFetching) return
    if (pagination.page !== pendingAdvanceRef.current) {
      // User navigated away from the advance target — cancel
      pendingAdvanceRef.current = false
      return
    }

    pendingAdvanceRef.current = false
    const items = query.data?.items ?? []

    // Find first acknowledgeable on the new page
    const candidate = items.find(
      a => getAcknowledgeButtonState(a) === 'acknowledge'
    )

    if (candidate) {
      selectAlarmId(candidate.id)
    } else if (pagination.page < pagination.totalPages) {
      // Still no candidate — try next page
      onPageChange(pagination.page + 1)
      pendingAdvanceRef.current = pagination.page + 1
    } else {
      // Exhausted all pages — close the panel
      closeDetailPanel()
      closeAside()
    }
  }, [
    query.isFetching,
    query.data?.items,
    selectAlarmId,
    closeDetailPanel,
    closeAside,
    pagination,
    onPageChange,
  ])

  const handleAcknowledged = useCallback(() => {
    if (selectedAlarm) {
      handleAlarmAcknowledged(selectedAlarm.id)
    }
  }, [selectedAlarm, handleAlarmAcknowledged])

  // Update aside content when selected alarm changes
  useEffect(() => {
    if (selectedAlarm) {
      openAside({
        title: 'Alarm Details',
        content: (
          <AlarmDetailContent
            alarm={selectedAlarm}
            acknowledgeSlot={
              <AcknowledgeSlot
                alarm={selectedAlarm}
                onAcknowledged={handleAcknowledged}
              />
            }
          />
        ),
        width: 384,
      })
    }
  }, [selectedAlarm, openAside, handleAcknowledged])

  // Reset stores when leaving page
  useEffect(() => {
    return () => {
      useAlarmsStore.getState().reset()
      resetAside()
    }
  }, [resetAside])

  const handleRowClick = useCallback(
    (alarm: Alarm) => {
      selectAlarmId(alarm.id)
    },
    [selectAlarmId]
  )

  // Custom mobile card renderer
  const renderAlarmCard = useCallback(
    (alarm: Alarm) => (
      <AlarmMobileCard
        alarm={alarm}
        onOpen={() => handleRowClick(alarm)}
        {...(navContext && { navContext })}
      />
    ),
    [navContext, handleRowClick]
  )

  // Mobile prefix header: icon + title + description (collapses on scroll)
  const prefixTitle = title ?? 'Alarms'
  const prefixDescription = useMemo(() => {
    if (nodeId) return 'Alarm history for this device'
    const scoped = deviceType
      ? activeDeviceKind(deviceType)?.listFilters.alarmsDescription
      : undefined
    return scoped ?? 'Active and historical alarm events'
  }, [nodeId, deviceType])

  const mobileHeaderPrefix = useMemo(
    () => (
      <CompactMobileHeader
        icon={IconBellRinging}
        title={prefixTitle}
        description={prefixDescription}
      />
    ),
    [prefixTitle, prefixDescription]
  )

  const getAlarmRowId = useCallback((alarm: Alarm) => alarm.id, [])

  return (
    <FullBleedLayout>
      <Box p={BOX_P} style={BOX_FLEX_STYLE}>
        {title && !isMobile && (
          <Group
            justify="space-between"
            align="center"
            mb="lg"
            style={GROUP_FLEX_SHRINK_STYLE}
            px="lg"
            pt="lg"
          >
            <Title order={1}>{title}</Title>
          </Group>
        )}
        <DataTable
          {...tableProps}
          data={rows}
          columns={visibleColumns}
          getRowId={getAlarmRowId}
          activeRowId={selectedAlarmId}
          // Beside the detail panel the table has a tablet's width, so the
          // device name and message wrap rather than end in an ellipsis.
          narrow={panelOpen}
          sortOptions={ALARM_SORT_OPTIONS}
          // Written for the default view, and only ever shown there: DataTable
          // replaces this copy with its own "filters are hiding every row"
          // message whenever any filter sits off its default value, and the
          // State filter defaults to Active. So an empty table under this
          // message means nothing on the site is currently wrong -- good news,
          // not a failed search. It has to say so, because a table that used
          // to be full of recovered alarms and is now blank reads as breakage
          // otherwise.
          emptyTitle="Nothing is currently in alarm"
          emptyMessage={<NothingInAlarmCopy />}
          onRowClick={handleRowClick}
          // The phone card holds the device link and its own open button.
          cardOwnsControls
          variant="card"
          renderCard={renderAlarmCard}
          mobileTitle
          mobileHeaderPrefix={mobileHeaderPrefix}
        />
      </Box>
    </FullBleedLayout>
  )
}
