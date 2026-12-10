// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * The device Settings tab: the one home of every setting an operator edits.
 *
 * Three cards. Device: the node's name, the settings its spec marks for
 * setup, where it is, then its other settings. Alarm thresholds: the
 * settings its alarms compare against. Service: whether it counts as in
 * service, for a kind that has a service state. A row the node's checklist
 * still needs is tinted, with its To do tag; the checklist alone says what is
 * done. Nothing here names a feature set or a property: the schema's hints and
 * the checklist decide, so a new application's settings appear with no change
 * here.
 *
 * Each control is gated by the signed-in role. A viewer sees every value with
 * each control disabled, and one line above the cards says which role can
 * change them. On a phone each card is a list of rows, and a row opens its
 * own editor beneath it.
 */
import {
  Suspense,
  useId,
  useState,
  type ReactElement,
  type ReactNode,
} from 'react'
import {
  Badge,
  Button,
  Group,
  NumberInput,
  Stack,
  Switch,
  Text,
  TextInput,
  Tooltip,
} from '@mantine/core'
import { useMediaQuery } from '@mantine/hooks'
import {
  IconAdjustmentsHorizontal,
  IconChevronDown,
  IconChevronRight,
  IconDeviceUnknown,
  IconPencil,
  IconPower,
} from '@tabler/icons-react'
import { toast } from 'sonner'
import { InfoCard } from '@iot/ui/atoms'
import { useCan } from '../../../shared/hooks/use-can'
import { DimmedDash } from '../../../shared/ui/primary-value-cell'
import { DisabledReason } from '../../../shared/ui/disabled-reason'
import { ROLE_REFUSAL } from '../../../shared/lib/roles'
import { openConfirmModal } from '../../../shared/lib'
import { getDeviceIdentityFacts } from '../../../shared/ui/device-identity-fact-slots'

import type {
  AdvancedValuesResponse,
  ChecklistItem,
  PropertySchema,
} from '../../../shared/api/generated/types.gen'
import type { ConsoleDevice } from '../device-detail.queries'
import { TodoRow } from '../setup-status'
import { useAdvancedProperties } from '../properties/properties.queries'
import { PropertyEditInput } from '../properties/PropertyEditInput'
import { formatValue, propertyLabel } from '../properties/properties.rules'
import { usePropertyEdit } from '../properties/use-property-edit'
import {
  useChecklist,
  useRefreshChecklist,
  useRenameNode,
  useSetInService,
  useSetLocation,
} from './settings-tab.queries'
import {
  ITEM_STATE_COLORS,
  ITEM_STATE_LABELS,
  isBand,
  itemOfKind,
  labelUnder,
  nodeLocation,
  parseLocation,
  settingItem,
  settingsSections,
  unitTokens,
  type BoxSetting,
} from './settings-tab.rules'
import classes from './settings-tab.module.css'

/** The operation every setting, the location and the switch's line go through. */
const SET_PROPERTIES = 'PUT /api/v1/nodes/{node_id}/properties'
const RENAME = 'PUT /api/v1/nodes/{node_id}/name'
const SET_IN_SERVICE = 'PATCH /api/v1/nodes/{node_id}/commissioned'

const THRESHOLDS_TITLE = 'Alarm thresholds'
const PHONE = '(max-width: 35.99em)'

type SettingValue = AdvancedValuesResponse['values'][string][string] | undefined

export function SettingsTab({
  device,
}: {
  readonly device: ConsoleDevice
}): ReactElement {
  const checklist = useChecklist(device.id)
  const properties = useAdvancedProperties(device.id)
  const phone = useMediaQuery(PHONE) ?? false

  if (checklist.isPending || properties.data === undefined) {
    return <InfoCard title="Device" icon={IconDeviceUnknown} loading />
  }

  // No checklist (a refused read): the settings still show and edit, with
  // nothing marked to do.
  const items = checklist.data?.items ?? []
  const inService = itemOfKind(items, 'in_service')
  const [schema, values] = properties.data
  const sections = settingsSections(schema, inService)
  const isOnline = values.online ?? device.isOnline
  const rowFor = (setting: BoxSetting) => ({
    setting,
    item: settingItem(items, setting),
    value: values.values[setting.featureSet]?.[setting.property.name],
  })
  const context: RowContext = { deviceId: device.id, isOnline }

  return (
    <Stack gap="md">
      <DisabledReason operation={SET_PROPERTIES} mt={2} />
      <div
        className={classes.grid}
        data-single={sections.thresholds.length === 0 || undefined}
      >
        <section aria-label="Device settings">
          <InfoCard title="Device" icon={IconDeviceUnknown}>
            <DeviceCardBody
              device={device}
              phone={phone}
              nameItem={itemOfKind(items, 'name')}
              values={values}
              context={context}
              commission={sections.commission.map(rowFor)}
              others={sections.device.map(rowFor)}
            />
          </InfoCard>
        </section>
        {sections.thresholds.length > 0 && (
          <section aria-label={THRESHOLDS_TITLE}>
            <ThresholdsCard
              rows={sections.thresholds.map(rowFor)}
              context={context}
              phone={phone}
            />
          </section>
        )}
      </div>
      {inService && (
        <section
          aria-label="Service"
          className={classes.service}
          data-todo-card={inService.state !== 'done' || undefined}
        >
          <ServiceCard device={device} item={inService} />
        </section>
      )}
    </Stack>
  )
}

interface RowContext {
  readonly deviceId: string
  readonly isOnline: boolean
}

interface SettingRowData {
  readonly setting: BoxSetting
  readonly item: ChecklistItem | null
  readonly value: SettingValue
}

/** The Done, Waiting for the node or To do tag of a checklist item. */
function ChecklistTag({ item }: { readonly item: ChecklistItem }): ReactElement {
  return (
    <Badge
      variant="light"
      radius="sm"
      color={ITEM_STATE_COLORS[item.state]}
      style={{ flexShrink: 0 }}
    >
      {ITEM_STATE_LABELS[item.state]}
    </Badge>
  )
}

const isTodo = (item: ChecklistItem | null): boolean =>
  item !== null && item.state !== 'done'

/**
 * A band's value in each of its units: one number that applies to every
 * threshold in that threshold's own unit, so "2.0 °C / 2.0 %RH".
 */
function bandText(value: unknown, property: PropertySchema): string | null {
  const number = formatValue(value, property.propType, {
    ...property.hints!,
    unit: null,
  })
  if (number === null) return null
  return unitTokens(property.hints?.unit)
    .map(unit => `${number} ${unit}`)
    .join(' / ')
}

/**
 * A setting's value as the node reports it. A value the checklist still wants
 * set is the node's own default, and says so, so it is not taken for one set
 * here.
 */
function settingText(
  row: SettingRowData,
  { withOrigin }: { readonly withOrigin: boolean }
): string | null {
  const { property } = row.setting
  const reported = row.value?.reported
  const text =
    reported === null || reported === undefined
      ? null
      : isBand(property)
        ? bandText(reported, property)
        : formatValue(reported, property.propType, property.hints)
  if (text === null) return null
  return withOrigin && isTodo(row.item) ? `${text} · node’s own` : text
}

function DeviceCardBody({
  device,
  phone,
  nameItem,
  values,
  context,
  commission,
  others,
}: {
  readonly device: ConsoleDevice
  readonly phone: boolean
  readonly nameItem: ChecklistItem | null
  readonly values: AdvancedValuesResponse
  readonly context: RowContext
  readonly commission: readonly SettingRowData[]
  readonly others: readonly SettingRowData[]
}): ReactElement {
  const canSet = useCan(SET_PROPERTIES)
  const canRename = useCan(RENAME)
  const { saved, reported } = nodeLocation(values)
  const where = saved ?? reported

  if (phone) {
    return (
      <div className={classes.list}>
        <PhoneRow
          label="Name"
          value={device.name}
          item={nameItem}
          disabled={!canRename}
        >
          <NameField device={device} />
        </PhoneRow>
        <IdentityFacts />
        {commission.map(row => (
          <PhoneSettingRow key={rowKey(row)} row={row} context={context} />
        ))}
        <PhoneRow
          label="Location"
          sub="Optional"
          value={
            where ? `${where.lat.toFixed(4)}, ${where.lng.toFixed(4)}` : null
          }
          item={null}
          disabled={!canSet}
        >
          <LocationFields device={device} values={values} />
        </PhoneRow>
        {others.map(row => (
          <PhoneSettingRow key={rowKey(row)} row={row} context={context} />
        ))}
      </div>
    )
  }

  return (
    <div className={classes.list}>
      <TodoRow todo={isTodo(nameItem)}>
        <div className={classes.block}>
          <div className={classes.blockHead}>
            <Text size="sm" fw={600}>
              Name
            </Text>
            {nameItem && <ChecklistTag item={nameItem} />}
          </div>
          <NameField device={device} />
        </div>
      </TodoRow>
      <IdentityFacts />
      {commission.map(row => (
        <SettingRow key={rowKey(row)} row={row} context={context} />
      ))}
      <div>
        <div className={classes.block}>
          <Text size="sm" fw={600}>
            Location{' '}
            <Text span size="xs" c="dimmed">
              (optional)
            </Text>
          </Text>
          <LocationFields device={device} values={values} />
        </div>
      </div>
      {others.map(row => (
        <SettingRow key={rowKey(row)} row={row} context={context} />
      ))}
    </div>
  )
}

/**
 * What the composed packs know about any device they serve
 * (`WebPack.deviceIdentityFacts`), under its name, in their order. Each fact
 * reads the device off the device page's outlet and fetches what it shows;
 * none renders nothing at all.
 */
function IdentityFacts(): ReactElement | null {
  const facts = getDeviceIdentityFacts()
  if (facts.length === 0) return null
  return (
    <div className={classes.block}>
      {/* Registered at boot and never reordered, so the index is a stable key. */}
      {facts.map((Fact, i) => (
        <Suspense key={i} fallback={null}>
          <Fact />
        </Suspense>
      ))}
    </div>
  )
}

const rowKey = (row: SettingRowData) =>
  `${row.setting.featureSet}.${row.setting.property.name}`

function ThresholdsCard({
  rows,
  context,
  phone,
}: {
  readonly rows: readonly SettingRowData[]
  readonly context: RowContext
  readonly phone: boolean
}): ReactElement {
  const canSet = useCan(SET_PROPERTIES)
  const band = rows.find(row => isBand(row.setting.property)) ?? null
  const bandLabel = band
    ? labelUnder(propertyLabel(band.setting.property), THRESHOLDS_TITLE)
    : null
  const count = rows.length - (band ? 1 : 0)
  const subtitle = bandLabel
    ? `${bandLabel} is the return-to-normal band, in each threshold's own unit`
    : undefined

  if (phone) {
    // One row for the card; it opens every threshold's own row.
    const bandValue = band?.value?.reported
    const bandNumber =
      band && bandValue !== null && bandValue !== undefined
        ? formatValue(bandValue, band.setting.property.propType, {
            ...band.setting.property.hints!,
            unit: null,
          })
        : null
    return (
      <InfoCard title={THRESHOLDS_TITLE} icon={IconAdjustmentsHorizontal}>
        <div className={classes.list}>
          <PhoneRow
            label={`${count} ${count === 1 ? 'threshold' : 'thresholds'}`}
            value={bandLabel && bandNumber ? `${bandLabel} ${bandNumber}` : null}
            item={null}
            disabled={!canSet}
          >
            <div className={classes.list}>
              {rows.map(row => (
                <SettingRow key={rowKey(row)} row={row} context={context} />
              ))}
            </div>
          </PhoneRow>
        </div>
      </InfoCard>
    )
  }

  return (
    <InfoCard
      title={THRESHOLDS_TITLE}
      icon={IconAdjustmentsHorizontal}
      {...(subtitle ? { subtitle } : {})}
    >
      <div className={classes.list}>
        {rows.map(row => (
          <SettingRow key={rowKey(row)} row={row} context={context} />
        ))}
      </div>
    </InfoCard>
  )
}

/**
 * A phone's row: the setting's name and value, opening its editor beneath.
 * For a role that cannot change it, the row is read-only: no chevron, and
 * not a button.
 */
function PhoneRow({
  label,
  sub,
  value,
  item,
  disabled,
  children,
}: {
  readonly label: string
  readonly sub?: string
  readonly value: string | null
  readonly item: ChecklistItem | null
  readonly disabled: boolean
  readonly children: ReactNode
}): ReactElement {
  const [open, setOpen] = useState(false)
  const content = (
    <>
      <span className={classes.rowLabel}>
        <Text size="sm" component="span">
          {label}
        </Text>
        {sub && (
          <Text size="xs" c="dimmed" component="span">
            {sub}
          </Text>
        )}
      </span>
      <span className={classes.rowEnd}>
        {value === null ? (
          <DimmedDash size="sm" name="No value" />
        ) : (
          <span className={classes.rowValue}>{value}</span>
        )}
        {item && <ChecklistTag item={item} />}
        {!disabled &&
          (open ? (
            <IconChevronDown size={18} aria-hidden />
          ) : (
            <IconChevronRight size={18} aria-hidden />
          ))}
      </span>
    </>
  )

  return (
    <TodoRow todo={isTodo(item)}>
      {disabled ? (
        <div
          className={classes.row}
          role="group"
          aria-label={label}
          aria-disabled="true"
        >
          {content}
        </div>
      ) : (
        <button
          type="button"
          className={classes.row}
          aria-expanded={open}
          onClick={() => setOpen(v => !v)}
        >
          {content}
        </button>
      )}
      {open && !disabled && <div className={classes.rowEditor}>{children}</div>}
    </TodoRow>
  )
}

function PhoneSettingRow({
  row,
  context,
}: {
  readonly row: SettingRowData
  readonly context: RowContext
}): ReactElement {
  const canSet = useCan(SET_PROPERTIES)
  return (
    <PhoneRow
      label={propertyLabel(row.setting.property)}
      value={settingText(row, { withOrigin: false })}
      item={row.item}
      disabled={!canSet}
    >
      <div className={classes.list}>
        <SettingRow row={row} context={context} />
      </div>
    </PhoneRow>
  )
}

/** The label, the property's key in mono, and the checklist's tag, wrapping as one. */
function SettingName({ row }: { readonly row: SettingRowData }): ReactElement {
  const { property } = row.setting
  const label = propertyLabel(property)
  const help = property.hints?.help || property.description
  const name = (
    <Group
      gap={6}
      align="baseline"
      wrap="wrap"
      style={help ? { cursor: 'help' } : undefined}
    >
      {label !== property.name && (
        <Text size="sm" fw={500}>
          {label}
        </Text>
      )}
      <Text
        size={label === property.name ? 'sm' : 'xs'}
        c={label === property.name ? undefined : 'dimmed'}
        ff="monospace"
      >
        {property.name}
      </Text>
      {row.item && <ChecklistTag item={row.item} />}
    </Group>
  )
  return help ? (
    <Tooltip label={help} multiline w={300}>
      {name}
    </Tooltip>
  ) : (
    name
  )
}

function SettingRow({
  row,
  context,
}: {
  readonly row: SettingRowData
  readonly context: RowContext
}): ReactElement {
  const { setting, value } = row
  const { property } = setting
  const refreshChecklist = useRefreshChecklist(context.deviceId)
  const state = usePropertyEdit({
    deviceId: context.deviceId,
    featureSet: setting.featureSet,
    property,
    value,
    isOnline: context.isOnline,
    onSaved: refreshChecklist,
  })
  const canEdit = state.disabledReason === null
  const syncing = state.desired !== null && state.desired !== state.reported
  const text = settingText(row, { withOrigin: true })

  return (
    <TodoRow todo={isTodo(row.item)}>
      <div className={classes.setting}>
        <div className={classes.label}>
          <SettingName row={row} />
        </div>
        {text === null ? (
          <div className={classes.value}>
            <DimmedDash size="sm" name="No value" />
          </div>
        ) : (
          <Text size="sm" className={classes.value}>
            {text}
          </Text>
        )}
        <div>
          {!state.editing && (
            <Tooltip
              label={
                state.disabledReason ??
                state.queuedReason ??
                `Change ${property.name}`
              }
            >
              <Button
                size="compact-sm"
                variant="light"
                leftSection={<IconPencil size={14} aria-hidden />}
                onClick={state.handleStartEdit}
                disabled={!canEdit}
                aria-label={`Change ${property.name}`}
              >
                Change
              </Button>
            </Tooltip>
          )}
        </div>
        {syncing && (
          <div className={classes.full}>
            <Badge color="yellow" variant="light">
              Sending {state.desired}
            </Badge>
          </div>
        )}
        {state.editing && (
          <Group gap="xs" wrap="wrap" align="center" className={classes.full}>
            <PropertyEditInput
              property={property}
              value={state.editValue}
              onChange={state.setEditValue}
              onSave={state.handleSave}
              onCancel={state.handleCancel}
              isSaving={state.isSaving}
              size="xs"
            />
            <Button
              size="compact-sm"
              onClick={state.handleSave}
              loading={state.isSaving}
            >
              Save
            </Button>
            <Button
              size="compact-sm"
              variant="subtle"
              onClick={state.handleCancel}
            >
              Cancel
            </Button>
          </Group>
        )}
        {state.saveError && (
          <Text size="xs" c="red" role="alert" className={classes.full}>
            {state.saveError}
          </Text>
        )}
      </div>
    </TodoRow>
  )
}

function NameField({
  device,
}: {
  readonly device: ConsoleDevice
}): ReactElement {
  const rename = useRenameNode(device.id)
  const canRename = useCan(RENAME)
  const [name, setName] = useState(device.name)
  const changed = name.trim() !== '' && name.trim() !== device.name

  const save = () =>
    rename.mutate(name.trim(), {
      onSuccess: () => toast.success('Name saved'),
      onError: error =>
        toast.error('Could not rename the node', {
          description: error.message,
        }),
    })

  return (
    <Group gap="xs" align="flex-end" wrap="wrap">
      <TextInput
        value={name}
        onChange={e => setName(e.currentTarget.value)}
        aria-label="Node name"
        disabled={!canRename}
        title={canRename ? undefined : ROLE_REFUSAL}
        maxLength={100}
        className={classes.readOnly}
        style={{ flex: '1 1 12rem', minWidth: 0 }}
        // The theme paints every text field's background, which hides the
        // grey a disabled field otherwise gets; put it back for a viewer.
        {...(canRename
          ? {}
          : {
              styles: {
                input: { backgroundColor: 'var(--mantine-color-disabled)' },
              },
            })}
      />
      <Button
        onClick={save}
        disabled={!canRename || !changed}
        loading={rename.isPending}
        title={canRename ? undefined : ROLE_REFUSAL}
      >
        Save name
      </Button>
    </Group>
  )
}

/**
 * The node's position: the one the gateway holds for it when there is one,
 * else the one the node reports, offered for saving. Typing replaces either.
 */
function LocationFields({
  device,
  values,
}: {
  readonly device: ConsoleDevice
  readonly values: AdvancedValuesResponse
}): ReactElement {
  const setLocation = useSetLocation(device.id)
  const canSet = useCan(SET_PROPERTIES)
  const { saved, reported } = nodeLocation(values)
  const start = saved ?? reported
  const [typed, setTyped] = useState<{
    lat: string | number
    lng: string | number
  } | null>(null)
  const lat = typed?.lat ?? start?.lat ?? ''
  const lng = typed?.lng ?? start?.lng ?? ''
  const location = parseLocation(lat, lng)
  const help =
    typed !== null
      ? null
      : saved !== null
        ? 'The position saved for this device.'
        : reported !== null
          ? 'The position the node reports; not saved yet.'
          : null
  const disabledStyles = canSet
    ? {}
    : { styles: { input: { backgroundColor: 'var(--mantine-color-disabled)' } } }

  const save = () => {
    if (!location) return
    setLocation.mutate(location, {
      onSuccess: () => {
        setTyped(null)
        toast.success('Location saved')
      },
      onError: error =>
        toast.error('Could not set the location', {
          description: error.message,
        }),
    })
  }

  return (
    <Stack gap={6}>
      {help && (
        <Text size="xs" c="dimmed">
          {help}
        </Text>
      )}
      <Group gap="xs" align="flex-end" wrap="wrap">
        <NumberInput
          label="Latitude"
          value={lat}
          onChange={value => setTyped({ lat: value, lng })}
          min={-90}
          max={90}
          decimalScale={6}
          disabled={!canSet}
          title={canSet ? undefined : ROLE_REFUSAL}
          className={classes.readOnly}
          style={{ flex: '1 1 8rem', minWidth: 0 }}
          {...disabledStyles}
        />
        <NumberInput
          label="Longitude"
          value={lng}
          onChange={value => setTyped({ lat, lng: value })}
          min={-180}
          max={180}
          decimalScale={6}
          disabled={!canSet}
          title={canSet ? undefined : ROLE_REFUSAL}
          className={classes.readOnly}
          style={{ flex: '1 1 8rem', minWidth: 0 }}
          {...disabledStyles}
        />
        <Button
          onClick={save}
          disabled={!canSet || location === null}
          loading={setLocation.isPending}
          title={canSet ? undefined : ROLE_REFUSAL}
        >
          Save location
        </Button>
      </Group>
    </Stack>
  )
}

/**
 * Whether the node counts as in service. Either way the change is confirmed
 * first, in a dialog that names the node, so a switch flipped on the wrong
 * node's page is caught before anything is sent.
 */
function ServiceCard({
  device,
  item,
}: {
  readonly device: ConsoleDevice
  readonly item: ChecklistItem
}): ReactElement {
  const setInService = useSetInService(device.id)
  const canSet = useCan(SET_IN_SERVICE)
  const inService = item.state === 'done'
  // The switch is named by its label alone; the line under it describes it.
  const lineId = useId()

  const confirm = (next: boolean) =>
    openConfirmModal({
      title: next
        ? `Put ${device.name} in service?`
        : `Take ${device.name} out of service?`,
      message: next
        ? `${device.name} will count toward alarms and site health on every screen and for every tool that reads its checklist.`
        : `${device.name} keeps its name and settings, and no longer counts toward alarms and site health.`,
      confirmLabel: next ? 'Put in service' : 'Take out of service',
      variant: next ? 'info' : 'warning',
      onConfirm: () =>
        setInService.mutate(next, {
          onSuccess: () =>
            toast.success(
              next
                ? `${device.name} is in service`
                : `${device.name} is out of service`
            ),
          onError: error =>
            toast.error('Could not change service', {
              description: error.message,
            }),
        }),
    })

  return (
    <InfoCard
      title="Service"
      icon={IconPower}
      actions={<ChecklistTag item={item} />}
    >
      <Switch
        label="In service"
        aria-label="In service"
        aria-describedby={lineId}
        classNames={{ description: classes.serviceLine }}
        description={
          <span id={lineId}>
            Counts toward alarms and site health. You confirm, naming the
            node, before it changes.
          </span>
        }
        checked={inService}
        onChange={e => confirm(e.currentTarget.checked)}
        disabled={!canSet || setInService.isPending}
        title={canSet ? undefined : ROLE_REFUSAL}
      />
    </InfoCard>
  )
}
