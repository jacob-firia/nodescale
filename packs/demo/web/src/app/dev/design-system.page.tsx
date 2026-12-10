// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * The design system page: the console's tokens and shared components, each in its states, on one
 * page. It is the reference the screens are composed from.
 *
 * Development only: the router mounts it under `import.meta.env.DEV`, outside the sign-in guard and
 * the settings bootstrap, so it needs no gateway, and the production build carries none of it.
 * Every value is static, and the page asks the gateway nothing: a specimen that reads the mesh
 * configuration (the device card's mesh badge) reads a gateway with no radios.
 */
import { useEffect, useRef, useState, type ReactElement, type ReactNode } from 'react'
import {
  Alert,
  Badge,
  Box,
  Button,
  Card,
  Code,
  Fieldset,
  Group,
  NavLink,
  NumberInput,
  SegmentedControl,
  Select,
  SimpleGrid,
  Stack,
  Switch,
  Text,
  TextInput,
  Textarea,
  Title,
  type MantineColor,
} from '@mantine/core'
import {
  IconAlertTriangle,
  IconApi,
  IconCpu,
  IconDevices,
  IconDownload,
  IconInfoCircle,
  IconLayoutDashboard,
  IconList,
  IconMap,
  IconMapPin,
  IconPencil,
  IconPlugConnected,
  IconRouter,
  IconServer,
  IconSettings,
  IconShieldCog,
  IconTag,
  IconTemperature,
  IconTopologyRing,
  type Icon,
} from '@tabler/icons-react'
import {
  BaseCard,
  DataField,
  DataList,
  EntityCard,
  Explainer,
  InfoCard,
  MetricRow,
  PageHeader,
  SectionLabel,
} from '@iot/ui/atoms'
import {
  DataTable,
  DataTableEmpty,
  DataTableError,
  DataTableLoading,
  QueryCard,
  SnapSheet,
} from '@iot/ui/widgets'
import { LoginShell } from '@iot/ui/layouts/login-shell'
import { CompactMobileHeader, FullBleedLayout, SettingsLayout } from '@iot/ui/layouts'
import { PageHeading } from '@iot/web-platform/shared/ui/page-heading'
import { PageTabs } from '@iot/web-platform/shared/ui/page-tabs'
import { RailDock } from '@iot/web-platform/shared/ui/rail-dock'
import { ChangePasswordItem } from '@iot/web-platform/shared/ui/change-password-item'
import { AlarmCountBadge } from '@iot/web-platform/shared/ui/alarm-count-badge'
import { SignalBars } from '@iot/web-platform/shared/ui/signal-bars'
import { BatteryIndicator } from '@iot/web-platform/shared/ui/battery-indicator'
// Each from its own module: the shared/ui barrel also carries code this app's stricter compiler
// settings reject.
import { DeviceNameLink } from '@iot/web-platform/shared/ui/device-name-link'
import { DisabledReasonView } from '@iot/web-platform/shared/ui/disabled-reason'
import { LampBadge } from '@iot/web-platform/shared/ui/lamp-badge'
import { OnlineIndicator } from '@iot/web-platform/shared/ui/online-indicator'
import { DimmedDash, PrimaryValueCell } from '@iot/web-platform/shared/ui/primary-value-cell'
import { RestrictionNoticeView } from '@iot/web-platform/shared/ui/restriction-notice'
import { KeyStatus } from '@iot/web-platform/shared/ui/key-status'
import { RowActions } from '@iot/web-platform/shared/ui/row-actions'
import { SecretOnce } from '@iot/web-platform/shared/ui/secret-once'
import type { PersonAgentKey } from '@iot/web-platform/shared/api/generated/types.gen'
import {
  AlarmCausalityIcon,
  AlarmStateBadge,
  AlarmDetailContent,
  AlarmMobileCard,
  AlarmTypeBadge,
  type KindWordedAlarm,
} from '@iot/web-platform/entities/alarm'
import { DeviceCard, StatusIndicator, NodeStatusBadge } from '@iot/web-platform/widgets/asset-list'
import { MeshConfigApiProvider, type MeshConfigApi } from '@iot/web-platform/entities/mesh'
import { IdentifyToggleView } from '@iot/web-platform/features/identify-node'
import { AlarmAcknowledgeButton } from '@iot/web-platform/features/acknowledge-alarm'
import { alarmFilterConfig } from '@iot/web-platform/features/filter-alarms'
import type { NodeSummary } from '@iot/web-platform/shared/api'
import { Timestamp } from '@iot/web-platform/shared/lib'
import { ClaimGatewayForm } from '@iot/web-platform/features/claim-gateway'
import {
  ColorSchemeMenu,
  KpiStat,
  SetupChip,
  SetupStrip,
  TodoRow,
  TodoTag,
  ToneBadge,
  type KpiVm,
} from '@iot/web-platform/console'
import { demoBrand } from '../brand'
import { Mark, Wordmark } from '../logo'
import type { ChecklistItem } from '@iot/web-platform/shared/api/generated/types.gen'
import classes from '@iot/web-platform/console/shell/console-layout.module.css'

/** The string the production-build check looks for: it must never ship. */
export const DESIGN_SYSTEM_MARKER = 'design-system-dev-only'

// ---- contrast ---------------------------------------------------------------

/** A computed colour's channels; a translucent colour is laid over white, as on the page. */
function channels(css: string): [number, number, number] | null {
  const m = css.match(/rgba?\(([\d.]+),\s*([\d.]+),\s*([\d.]+)(?:,\s*([\d.]+))?/)
  if (!m) return null
  const a = m[4] === undefined ? 1 : Number(m[4])
  const over = (c: string) => Number(c) * a + 255 * (1 - a)
  return [over(m[1]!), over(m[2]!), over(m[3]!)]
}

function luminance([r, g, b]: [number, number, number]): number {
  const lin = (c: number) => {
    const s = c / 255
    return s <= 0.03928 ? s / 12.92 : ((s + 0.055) / 1.055) ** 2.4
  }
  return 0.2126 * lin(r) + 0.7152 * lin(g) + 0.0722 * lin(b)
}

/** A computed rgb() colour as #rrggbb. */
function toHex(css: string): string {
  const c = channels(css)
  return c ? `#${c.map((v) => Math.round(v).toString(16).padStart(2, '0')).join('')}` : css
}

/** WCAG contrast ratio between two computed colours, to two decimals. */
export function contrast(a: string, b: string): number | null {
  const x = channels(a)
  const y = channels(b)
  if (!x || !y) return null
  const [hi, lo] = [luminance(x), luminance(y)].sort((p, q) => q - p) as [number, number]
  return Math.round(((hi + 0.05) / (lo + 0.05)) * 100) / 100
}

/** A swatch of a colour (any CSS value), with its contrast against white and the page's text. */
function Swatch({ name, value, note, width = 112 }: { readonly name: string; readonly value: string; readonly note?: string; readonly width?: number }): ReactElement {
  const ref = useRef<HTMLDivElement>(null)
  const [ratios, setRatios] = useState<[string, string]>(['', ''])
  useEffect(() => {
    const el = ref.current
    if (!el) return
    const bg = getComputedStyle(el).backgroundColor
    const text = getComputedStyle(document.body).color
    const w = contrast(bg, 'rgb(255, 255, 255)')
    const t = contrast(bg, text)
    const mark = (r: number | null) => (r !== null && r >= 4.5 ? ' ✓' : '')
    setRatios([`white ${w ?? '?'}:1${mark(w)}`, `text ${t ?? '?'}:1${mark(t)}`])
  }, [value])
  return (
    <Stack gap={2} w={width}>
      <Box ref={ref} h={40} style={{ background: value, borderRadius: 'var(--mantine-radius-sm)', border: '1px solid var(--ct-color-border-default, #dee2e6)' }} />
      <Text size="xs" fw={600}>
        {name}
      </Text>
      {note && (
        <Text size="xs" ff="monospace" c="dimmed" style={{ whiteSpace: 'nowrap' }}>
          {note}
        </Text>
      )}
      <Text size="xs" c="dimmed" data-contrast={ratios.join(' · ')}>
        {ratios[0]}
        <br />
        {ratios[1]}
      </Text>
    </Stack>
  )
}

/** Text in a colour on a background, with the pair's measured contrast. */
function TextPair({ label, color, background, hex }: { readonly label: string; readonly color: string; readonly background: string; readonly hex?: true | 'background' }): ReactElement {
  const ref = useRef<HTMLDivElement>(null)
  const [ratio, setRatio] = useState<number | null>(null)
  const [shown, setShown] = useState('')
  useEffect(() => {
    const el = ref.current
    if (!el) return
    const cs = getComputedStyle(el)
    setRatio(contrast(cs.color, cs.backgroundColor))
    if (hex) setShown(toHex(hex === 'background' ? cs.backgroundColor : cs.color))
  }, [color, background, hex])
  return (
    <Group gap="sm" wrap="nowrap">
      <Box ref={ref} px="sm" py={4} style={{ color, background, borderRadius: 'var(--mantine-radius-sm)' }}>
        <Text size="sm" inherit>
          {label}
        </Text>
      </Box>
      <Text size="xs" c="dimmed" ff={hex ? 'monospace' : undefined}>
        {shown ? `${shown} · ` : ''}
        {ratio === null ? '' : `${ratio}:1${ratio >= 4.5 ? ' ✓' : ''}`}
      </Text>
    </Group>
  )
}

/** A computed style of its child, read after layout: the token's value as the browser resolves it. */
function Measured({ children, read }: { readonly children: ReactNode; readonly read: (cs: CSSStyleDeclaration, el: HTMLElement) => string }): ReactElement {
  const ref = useRef<HTMLDivElement>(null)
  const [value, setValue] = useState('')
  useEffect(() => {
    const el = ref.current?.firstElementChild as HTMLElement | null
    if (el) setValue(read(getComputedStyle(el), el))
  }, [read])
  return (
    <Group gap="sm" wrap="nowrap" align="baseline">
      <div ref={ref}>{children}</div>
      <Text size="xs" c="dimmed" ff="monospace">
        {value}
      </Text>
    </Group>
  )
}

const fontOf = (cs: CSSStyleDeclaration) => `${Math.round(parseFloat(cs.fontSize))} px · ${cs.fontWeight} · ${cs.fontFamily.split(',')[0]!.replace(/['"]/g, '')}`

/** A button holding keyboard focus, so its focus ring is on the page (focused without scrolling). */
function FocusedButton(): ReactElement {
  const ref = useRef<HTMLButtonElement>(null)
  useEffect(() => ref.current?.focus({ preventScroll: true }), [])
  return (
    <Button ref={ref} variant="outline" w="fit-content">
      Focused
    </Button>
  )
}

/** The fills the theme draws a palette in, each from its own token where the theme sets one: an
 *  Alert's banner, a Badge's or ThemeIcon's fill (their adaptive variant), a filled Button's. */
const FILLS = [
  { label: 'alert', background: (p: string) => `var(--ct-alert-${p}-bg, var(--mantine-color-${p}-filled))` },
  { label: 'badge', background: (p: string) => `var(--ct-adaptive-${p}-bg, var(--mantine-color-${p}-filled))` },
  { label: 'button', background: (p: string) => `var(--mantine-color-${p}-filled)` },
] as const

/** A palette's fills, one pair for each colour they come to (so a palette whose alert, badge and
 *  button share a fill shows one), each under its label in white or black, whichever passes (as
 *  the theme's auto-contrast draws a filled badge), with the fill's hex and the ratio. */
function FillPairs({ palette }: { readonly palette: MantineColor }): ReactElement {
  const probes = useRef<(HTMLDivElement | null)[]>([])
  const [fills, setFills] = useState<readonly { readonly labels: string; readonly background: string; readonly ink: '#fff' | '#000' }[] | null>(null)
  useEffect(() => {
    const byColour = new Map<string, { labels: string[]; background: string }>()
    FILLS.forEach((f, i) => {
      const el = probes.current[i]
      if (!el) return
      const bg = getComputedStyle(el).backgroundColor
      const seen = byColour.get(bg)
      if (seen) seen.labels.push(f.label)
      else byColour.set(bg, { labels: [f.label], background: f.background(palette) })
    })
    setFills(
      [...byColour.entries()].map(([bg, f]) => ({
        labels: f.labels.join(', '),
        background: f.background,
        ink: (contrast(bg, 'rgb(255, 255, 255)') ?? 0) >= 4.5 ? '#fff' : '#000',
      }))
    )
  }, [palette])
  if (!fills)
    return (
      <>
        {FILLS.map((f, i) => (
          <Box
            key={f.label}
            ref={(el: HTMLDivElement | null) => {
              probes.current[i] = el
            }}
            w={1}
            h={1}
            style={{ background: f.background(palette) }}
          />
        ))}
      </>
    )
  return (
    <>
      {fills.map((f) => (
        <TextPair key={f.labels} label={`${f.ink === '#fff' ? 'white' : 'black'} on its ${f.labels} fill`} color={f.ink} background={f.background} hex="background" />
      ))}
    </>
  )
}

/** How the console draws one palette in the light scheme: its text on white, its text on its own
 *  tint (light badges and buttons), and its fills under the ink the theme puts on them, each with
 *  the measured ratio. */
function RoleRow({ palette }: { readonly palette: MantineColor }): ReactElement {
  return (
    <Group gap="lg" wrap="wrap" data-ds-roles={palette}>
      <Text size="xs" c="dimmed" w={60}>
        as drawn
      </Text>
      <TextPair label="text" color={`var(--mantine-color-${palette}-text)`} background="var(--mantine-color-body)" hex />
      <TextPair label="text on its tint" color={`var(--mantine-color-${palette}-light-color)`} background={`var(--mantine-color-${palette}-light)`} hex />
      <FillPairs palette={palette} />
    </Group>
  )
}

// ---- page structure --------------------------------------------------------

function Section({ id, title, children }: { readonly id: string; readonly title: string; readonly children: ReactNode }): ReactElement {
  return (
    <Stack component="section" gap="sm" aria-labelledby={`ds-${id}`} data-ds-section={id}>
      <Title order={2} id={`ds-${id}`} size="h3">
        {title}
      </Title>
      {children}
    </Stack>
  )
}

/** One component, named as the code names it, with its states side by side. */
function Specimen({ name, path, children }: { readonly name: string; readonly path: string; readonly children: ReactNode }): ReactElement {
  return (
    <Card withBorder padding="md" data-ds-component={name} mb="md" style={{ breakInside: 'avoid' }}>
      <Stack gap={2} mb="sm">
        <Text fw={600}>{name}</Text>
        <Code fz="xs" w="fit-content">
          {path}
        </Code>
      </Stack>
      {children}
    </Card>
  )
}

function State({ label, children }: { readonly label: string; readonly children: ReactNode }): ReactElement {
  return (
    <Stack gap={4}>
      <Text size="xs" c="dimmed" tt="uppercase" fw={600}>
        {label}
      </Text>
      {children}
    </Stack>
  )
}

/** The agent key states the Users page draws, against a fixed clock so the specimen never drifts. */
const DS_NOW = Date.parse('2026-11-20T12:00:00Z')
const DS_DAY = 24 * 60 * 60 * 1000
function dsKey(over: Partial<PersonAgentKey>): PersonAgentKey {
  return {
    state: 'active',
    cap: 'operator',
    actingRole: 'operator',
    createdAt: new Date(DS_NOW - 30 * DS_DAY).toISOString(),
    expiresAt: new Date(DS_NOW + 200 * DS_DAY).toISOString(),
    lastUsed: new Date(DS_NOW - DS_DAY).toISOString(),
    ...over,
  } as PersonAgentKey
}
const DS_LINE =
  'claude mcp remove -s user nodescale-north-warehouse 2>/dev/null; claude mcp add --transport http -s user nodescale-north-warehouse http://192.168.1.20:8787/mcp --header "Authorization: Bearer ' +
  'sample-agent-key-for-the-design-page-only-not-a-real-token-0000"'

/** The console's accent, its brand's primary palette: listed first, and labelled "primary". */
const PRIMARY: MantineColor = demoBrand.primaryColor
const PALETTES: readonly MantineColor[] = [PRIMARY, 'gray', 'red', 'orange', 'yellow', 'green', 'teal', 'cyan', 'blue', 'indigo', 'grape', 'dark']
const SURFACES = [
  ['page', '--mantine-color-body', 'var(--mantine-color-body)'],
  ['app background', '--ct-color-surface-app', 'var(--ct-color-surface-app, var(--mantine-color-gray-1))'],
  ['card', '--ct-color-surface-card', 'var(--ct-color-surface-card, #fff)'],
  ['panel', '--ct-color-surface-panel', 'var(--ct-color-surface-panel, #fff)'],
  ['input', '--ct-color-surface-input', 'var(--ct-color-surface-input, #fff)'],
  ['rail', '--ct-color-surface-nav', 'var(--ct-color-surface-nav, var(--mantine-color-gray-2))'],
] as const
const BADGE_COLORS: readonly MantineColor[] = [PRIMARY, 'green', 'teal', 'red', 'orange', 'yellow', 'blue', 'cyan', 'grape', 'gray']

interface Row extends Record<string, unknown> {
  readonly id: string
  readonly time: string
  readonly device: string
  readonly message: string
}
const ROWS: Row[] = [
  { id: '1', time: 'Nov 16, 2026, 8:35 PM', device: 'Cold Storage A', message: 'Temperature 12.5 °C, above 8.0 °C' },
  { id: '2', time: 'Nov 16, 2026, 7:02 PM', device: 'Maintenance Bay', message: 'Humidity 71 %, above 70 %' },
]

/** Two of the reference fleet's sensors, one normal and one in alarm, as the Site List lists them. */
function dsDevice(name: string, alarm: boolean): NodeSummary {
  return {
    id: name.toLowerCase().replace(/ /g, '-'),
    name,
    kind: 'env_sensor',
    online: true,
    signalStrength: 84,
    lastSeen: new Timestamp(new Date().toISOString()),
    nodeStatus: alarm ? 'alarm' : 'normal',
    activeAlarmCount: alarm ? 1 : 0,
    hasUnacknowledged: alarm,
    doId: false,
  } as unknown as NodeSummary
}

/** A sensor's view model, as its kind's primary-value cell reads it: the air temperature, and
 *  whether a temperature alarm is active. */
function dsSensorVm(airTemp: number, alarm: boolean): unknown {
  return { kind: 'env_sensor', envSensor: { airTemp, conditions: alarm ? [{ id: 'temp_high', active: true }] : [] } }
}

/** Cold Storage A's alarm, as the Alarms page shows it, worded by its kind. */
const DS_ALARM = {
  id: 'ds-alarm-1',
  alarmId: 0,
  nodeId: 'cold-storage-a',
  nodeName: 'Cold Storage A',
  macAddress: '00:00:5E:00:53:0A',
  deviceType: 'envsensor',
  type: 'high_temperature',
  message: 'Air temperature above the 8.0°C threshold',
  timestamp: new Timestamp('2026-11-16T15:34:12Z'),
  acknowledged: false,
  sensorId: 0,
  sensorValue: 12.2,
  threshold: 8,
  location: null,
  duration: 1080,
  active: true,
  severity: 'warning',
  rtnAt: null,
  acknowledgedAt: null,
  acknowledgedBy: null,
  sensorName: 'Air temperature',
  description: null,
  thresholdRtn: null,
  thresholdUnit: '°C',
  causality: 'threshold',
  liveValue: 12.2,
  hasSensorError: false,
  sensorErrors: [],
  tripValue: 12.2,
  tripAt: new Timestamp('2026-11-16T15:34:12Z'),
  occurrenceCount: 1,
  previousRtnAt: null,
} as unknown as KindWordedAlarm

/** Two columns that each fill from the top (no row heights shared across them), one below 1,136 px. */
const COLUMNS = { columns: '2 560px', columnGap: 'var(--mantine-spacing-md)' } as const

/** Shipping Office in the setup fleet: named, its sample interval and service still to do. */
const DS_SETUP_ITEMS: ChecklistItem[] = [
  { kind: 'name', label: 'Name', state: 'done', featureSet: null, propertyName: null, action: null },
  { kind: 'setting', label: 'Sample interval', state: 'missing', featureSet: 'envsns', propertyName: 'sample_interval', action: null },
  { kind: 'in_service', label: 'In service', state: 'missing', featureSet: null, propertyName: null, action: null },
]

/** A settings row as the Settings tab draws it: label, key and tag, then value and Change. */
function DsSettingRow({ label, name, value, todo }: { readonly label: string; readonly name: string; readonly value: string; readonly todo: boolean }): ReactElement {
  return (
    <TodoRow todo={todo}>
      <Group justify="space-between" wrap="wrap" gap="md" py={8}>
        <Group gap={6} align="baseline" wrap="wrap" style={{ minWidth: 0 }}>
          <Text size="sm" fw={500}>
            {label}
          </Text>
          <Text size="xs" c="dimmed" ff="monospace">
            {name}
          </Text>
          {todo && <TodoTag done={false} />}
        </Group>
        <Group gap="md" wrap="nowrap" ml="auto">
          <Text size="sm">{value}</Text>
          <Button size="compact-sm" variant="light" leftSection={<IconPencil size={14} aria-hidden />} aria-label={`Change ${name}`}>
            Change
          </Button>
        </Group>
      </Group>
    </TodoRow>
  )
}

const NAV = { root: classes['navLink'] ?? '', label: classes['navLabel'] ?? '' }
const NAV_COLLAPSED = {
  root: `${classes['navLink'] ?? ''} ${classes['navLinkCollapsed'] ?? ''}`,
  section: classes['navSectionCollapsed'] ?? '',
  body: classes['navBodyCollapsed'] ?? '',
}

/** The rail's entries as the console shell lists them. */
const RAIL_ITEMS = [
  { label: 'Dashboard', icon: IconLayoutDashboard },
  { label: 'Site List', icon: IconList, active: true },
  { label: 'Site Map', icon: IconMap },
  { label: 'Alarms', icon: IconAlertTriangle, alarms: 1 },
  { label: 'Firmware', icon: IconDownload },
  { label: 'Settings', icon: IconSettings },
  { label: 'Connect an Agent', icon: IconPlugConnected },
] as const

const DS_ACCOUNT = {
  username: 'alex.morgan',
  displayName: 'Alex Morgan',
  userRole: 'owner',
  onLogout: () => {},
} as const

/** The dock's theme control: the console's own, at the size the dock gives it. */
const dsTheme = (size: number | 'md' | 'lg') => <ColorSchemeMenu size={size} />

/** The rail as the shell draws it: brand, entries, then the footer dock. */
function RailSample({ collapsed = false }: { readonly collapsed?: boolean }): ReactElement {
  return (
    <Box
      w={collapsed ? 72 : 240}
      bg="var(--ct-color-surface-chassis)"
      style={{ border: '1px solid var(--ct-color-border-chassis)', borderRadius: 'var(--mantine-radius-sm)' }}
    >
      <Box className={classes['brand']} h={72}>
        {collapsed ? <Mark size={36} /> : <Wordmark size="md" as="div" />}
      </Box>
      <Box className={classes['nav']}>
        {RAIL_ITEMS.map(item => {
          const Icon = item.icon
          const alarms = 'alarms' in item ? item.alarms : 0
          return (
            <NavLink
              key={item.label}
              label={collapsed ? undefined : item.label}
              aria-label={collapsed ? item.label : undefined}
              leftSection={<Icon size={22} />}
              rightSection={!collapsed && alarms > 0 ? <AlarmCountBadge count={alarms} /> : undefined}
              active={'active' in item}
              classNames={collapsed ? NAV_COLLAPSED : NAV}
              href="#"
            />
          )
        })}
      </Box>
      <Box className={classes['foot']} pt="xl">
        <RailDock account={DS_ACCOUNT} layout={collapsed ? 'upright' : 'rail'} renderTheme={dsTheme} onToggleCollapse={() => {}} />
      </Box>
    </Box>
  )
}

/** The dashboard's four KPI tiles as the dashboard draws them, one in each tone. */
const KPIS: readonly { readonly vm: KpiVm; readonly icon: Icon; readonly state: string }[] = [
  { vm: { value: '1', label: 'Active Alarms', description: '1 unacknowledged', tone: 'critical' }, icon: IconAlertTriangle, state: 'critical tone' },
  { vm: { value: '10 / 10', label: 'Devices Online', description: '0 offline', tone: 'normal' }, icon: IconDevices, state: 'normal tone' },
  { vm: { value: '6', label: 'Asset Tags Present', description: 'All tags in range', tone: 'normal' }, icon: IconTag, state: 'normal tone' },
  { vm: { value: '0', label: 'Active Rollouts', description: 'None in progress', tone: 'neutral' }, icon: IconDownload, state: 'neutral tone' },
]

const SETTINGS_TABS = [
  { value: 'site', label: 'Site', icon: IconMapPin },
  { value: 'mesh', label: 'Mesh', icon: IconTopologyRing },
  { value: 'apis', label: 'APIs', icon: IconApi },
  { value: 'lan', label: 'LAN', icon: IconRouter },
  { value: 'admin', label: 'Admin', icon: IconShieldCog },
] as const

/** The settings tabs, each with its panel, at full width and in a phone's 375 px, where the row scrolls instead of wrapping. */
function TabsSpecimen(): ReactElement {
  const [tab, setTab] = useState<(typeof SETTINGS_TABS)[number]['value']>('lan')
  const panel = (
    <DataList dividers>
      <DataField label="Address" value="192.168.1.20" mono />
      <DataField label="Gateway" value="192.168.1.1" mono />
    </DataList>
  )
  return (
    <Stack gap="md">
      <State label="full width">
        <PageTabs tabs={SETTINGS_TABS} value={tab} onChange={setTab} gap="xs">
          {panel}
        </PageTabs>
      </State>
      <State label="375 px phone (343 px of content): one row, scrolls sideways, faded at the edge it hides">
        <Box w={343} style={{ border: '1px dashed var(--mantine-color-gray-4)' }} p={4}>
          <PageTabs tabs={SETTINGS_TABS} value={tab} onChange={setTab} gap="xs">
            {panel}
          </PageTabs>
        </Box>
      </State>
    </Stack>
  )
}

/** Sends nothing: the page is drawn from static values. */
function sendsNothing(): Promise<never> {
  return Promise.reject(new Error('The design system page sends nothing to a gateway'))
}

/**
 * The mesh configuration the specimens read, in place of the app's, which asks the gateway (and
 * would send a signed-out visitor to sign in): one with no radios, so a mesh badge draws nothing.
 */
const NO_GATEWAY_MESHES: MeshConfigApi = {
  getMeshes: () => Promise.resolve({ meshes: [] }),
  putMesh: sendsNothing,
  putTuning: sendsNothing,
  getJoinString: sendsNothing,
}

export function DesignSystemPage(): ReactElement {
  return (
    <MeshConfigApiProvider api={NO_GATEWAY_MESHES}>
      <Specimens />
    </MeshConfigApiProvider>
  )
}

function Specimens(): ReactElement {
  const [sheet, setSheet] = useState(false)
  return (
    <Box p="xl" maw={1360} mx="auto" data-page={DESIGN_SYSTEM_MARKER}>
      <Stack gap="xl">
        <Stack gap={4}>
          <Title order={1}>Design system</Title>
          <Text c="dimmed">
            The open console's tokens and shared components, each in its states. Development only.
          </Text>
        </Stack>

        <Section id="colour" title="Colour">
          <Text size="sm">
            Palettes at shades 0 to 9, each swatch with its contrast against white text and against the page's text; ✓ marks 4.5:1 or more. Under each palette, the colours the console actually draws in the light scheme: a colour's text, its text on its own tint (light badges and buttons) and its fill under the text the console puts on it (white, or black on the light fills). Each is the lightest shade that passes 4.5:1 wherever the console uses it, a palette shade where one passes and otherwise shade 9 a little darker, never shade 6 for text. The first palette is the accent, the shared theme's brand-blue; dark holds the dark scheme's surfaces.
          </Text>
          {PALETTES.map((p) => (
            <Stack key={p} gap={6}>
              <Group gap="xs" wrap="wrap" align="flex-start" data-ds-palette={p}>
                {Array.from({ length: 10 }, (_, i) => (
                  <Swatch key={i} name={`${p} ${i}`} value={`var(--mantine-color-${p}-${i})`} />
                ))}
              </Group>
              {p !== 'dark' && <RoleRow palette={p} />}
            </Stack>
          ))}
          <Text fw={600} mt="sm">
            Surfaces
          </Text>
          <Group gap="xs" align="flex-start" data-ds-surfaces="">
            {SURFACES.map(([n, token, v]) => (
              <Swatch key={n} name={n} note={token} value={v} width={196} />
            ))}
          </Group>
          <Text fw={600} mt="sm">
            Text on surfaces
          </Text>
          <SimpleGrid cols={{ base: 1, sm: 2, lg: 3 }} spacing="xs" data-ds-text-pairs="">
            <TextPair label="Body text on the page" color="var(--mantine-color-text)" background="var(--mantine-color-body)" />
            <TextPair label="Dimmed text on the page" color="var(--mantine-color-dimmed)" background="var(--mantine-color-body)" />
            <TextPair label="Dimmed text on the app background" color="var(--mantine-color-dimmed)" background="var(--ct-color-surface-app, var(--mantine-color-gray-1))" />
            <TextPair label="Dimmed text on a grey detail panel" color="var(--mantine-color-dimmed)" background="var(--mantine-color-gray-3)" hex />
            <TextPair label="Primary text on the page" color="var(--mantine-primary-color-filled)" background="var(--mantine-color-body)" />
            <TextPair label="White on the primary filled" color="#fff" background="var(--mantine-primary-color-filled)" />
            <TextPair label="Primary light text on its light background" color="var(--mantine-primary-color-light-color)" background="var(--mantine-primary-color-light)" />
          </SimpleGrid>
        </Section>

        <Section id="type" title="Type">
          <Stack gap="xs" data-ds-type="">
            {([1, 2, 3, 4] as const).map((o) => (
              <Measured key={o} read={fontOf}>
                <Title order={o}>Heading {o}</Title>
              </Measured>
            ))}
            {(['xl', 'lg', 'md', 'sm', 'xs'] as const).map((sz) => (
              <Measured key={sz} read={fontOf}>
                <Text size={sz}>Body {sz}: the quick brown fox reports 12.5 °C</Text>
              </Measured>
            ))}
            <Measured read={fontOf}>
              <Text size="sm" c="dimmed">
                Dimmed sm: helper and description text
              </Text>
            </Measured>
            <Measured read={fontOf}>
              <Text ff="monospace" size="sm">
                Mono: node-env-cold-a · dc:a6:32:00:00:01
              </Text>
            </Measured>
          </Stack>
        </Section>

        <Section id="space" title="Spacing, radius and borders">
          <Group align="flex-end" gap="lg" data-ds-spacing="">
            {(['xs', 'sm', 'md', 'lg', 'xl'] as const).map((s) => (
              <Stack key={s} gap={4} align="center">
                <Measured read={(_, el) => `${Math.round(el.getBoundingClientRect().width)} px`}>
                  <Box w={`var(--mantine-spacing-${s})`} h={`var(--mantine-spacing-${s})`} bg={`${PRIMARY}.2`} />
                </Measured>
                <Text size="xs">spacing {s}</Text>
              </Stack>
            ))}
          </Group>
          <Group gap="lg" data-ds-radius="">
            {(['xs', 'sm', 'md', 'lg', 'xl'] as const).map((r) => (
              <Stack key={r} gap={4} align="center">
                <Measured read={(cs) => `${Math.round(parseFloat(cs.borderTopLeftRadius))} px`}>
                  <Box w={56} h={40} bg="gray.2" style={{ borderRadius: `var(--mantine-radius-${r})`, border: '1px solid var(--mantine-color-gray-4)' }} />
                </Measured>
                <Text size="xs">radius {r}</Text>
              </Stack>
            ))}
            <Stack gap={4} align="center">
              <Card withBorder w={120} h={40} p={0} />
              <Text size="xs">card border</Text>
            </Stack>
            <Stack gap={4} align="center">
              <TextInput aria-label="Input border" w={140} placeholder="input border" />
              <Text size="xs">input border</Text>
            </Stack>
          </Group>
        </Section>

        <Section id="components" title="Components">
          <Box style={COLUMNS}>
            <Specimen name="Button" path="@mantine/core (theme)">
              <Stack gap="sm">
                <State label="variants: filled primary · light · outline · subtle">
                  <Group gap="xs">
                    <Button>Filled primary</Button>
                    <Button variant="light">Light</Button>
                    <Button variant="outline">Outline</Button>
                    <Button variant="subtle">Subtle</Button>
                  </Group>
                </State>
                <State label="states: disabled · loading · danger (light, red)">
                  <Group gap="xs">
                    <Button disabled>Disabled</Button>
                    <Button loading aria-label="Saving">
                      Save
                    </Button>
                    <Button color="red" variant="light">
                      Delete
                    </Button>
                  </Group>
                </State>
                <State label="keyboard focus">
                  <FocusedButton />
                </State>
              </Stack>
            </Specimen>

            <Specimen name="Badge" path="@mantine/core (theme)">
              <Stack gap="xs">
                <Text size="xs" c="dimmed">
                  A badge with no variant is the theme's adaptive one: filled in the light scheme, light in the dark.
                </Text>
                {(['light', 'outline'] as const).map((v) => (
                  <Group key={v} gap={6}>
                    <Text size="xs" c="dimmed" w={48}>
                      {v}
                    </Text>
                    {BADGE_COLORS.map((c) => (
                      <Badge key={c} color={c} variant={v}>
                        {c === PRIMARY ? 'primary' : c}
                      </Badge>
                    ))}
                  </Group>
                ))}
                <Group gap={6}>
                  <Text size="xs" c="dimmed" w={48}>
                    filled
                  </Text>
                  {BADGE_COLORS.map((c) => (
                    <Badge key={c} color={c}>
                      {c === PRIMARY ? 'primary' : c}
                    </Badge>
                  ))}
                </Group>
              </Stack>
            </Specimen>

            <Specimen name="LampBadge" path="web-platform shared/ui/lamp-badge">
              <Group gap="md">
                {(['R', 'Y', 'G', 'Off'] as const).map((s) => (
                  <State key={s} label={s}>
                    <LampBadge status={s} />
                  </State>
                ))}
              </Group>
            </Specimen>

            <Specimen name="Alarm badges" path="web-platform entities/alarm">
              <Stack gap="xs">
                <State label="state: active · acknowledged · returned to normal">
                  <Group gap="xs">
                    <AlarmStateBadge active acknowledged={false} />
                    <AlarmStateBadge active acknowledged />
                    <AlarmStateBadge active={false} acknowledged={false} />
                  </Group>
                </State>
                <State label="type">
                  <Group gap="xs">
                    <AlarmTypeBadge type="high_temperature" />
                    <AlarmTypeBadge type="humidity" />
                    <AlarmTypeBadge type="offline" />
                    <AlarmTypeBadge type="app_alarm" />
                  </Group>
                </State>
                <State label="cause: threshold · rate of change">
                  <Group gap="xs">
                    <AlarmCausalityIcon causality="threshold" />
                    <AlarmCausalityIcon causality="rate" />
                  </Group>
                </State>
              </Stack>
            </Specimen>

            <Specimen name="SnapSheet · CompactMobileHeader" path="@iot/ui widgets/snap-sheet · layouts/compact-mobile-header">
              <Stack gap="sm">
                <State label="SnapSheet">
                  <Text size="sm">
                    A sheet that rises over the whole window on a phone, with a drag handle, a title, its content and a footer, over a dimmed page. It
                    cannot be drawn inside this page; the Alarm detail screen at 375 shows it open.
                  </Text>
                  <Button variant="light" w="fit-content" onClick={() => setSheet(true)}>
                    Open the phone sheet
                  </Button>
                  <SnapSheet open={sheet} onClose={() => setSheet(false)} title="Alarm Details" footer={<Button fullWidth>Acknowledge</Button>}>
                    <Text size="sm">A sheet for a phone: drag handle, title, content, footer.</Text>
                  </SnapSheet>
                </State>
                <State label="CompactMobileHeader, 375 px phone (343 px of content)">
                  <Box w={343} style={{ border: '1px dashed var(--mantine-color-gray-4)' }}>
                    <CompactMobileHeader icon={IconCpu} title="Devices" description="10 devices" />
                  </Box>
                </State>
              </Stack>
            </Specimen>

            <Specimen name="ToneBadge" path="demo widgets/dashboard-tiles/ToneBadge">
              <Group gap="xs">
                <ToneBadge tone="normal" label="Running" />
                <ToneBadge tone="warning" label="Degraded" />
                <ToneBadge tone="critical" label="Stopped" />
                <ToneBadge tone="neutral" label="Not set" />
              </Group>
            </Specimen>

            <Specimen name="Alert" path="@mantine/core (theme)">
              <Stack gap="xs">
                <Alert color="red" title="The setup code is not right" icon={<IconAlertTriangle size={18} />}>
                  Check the code and try again.
                </Alert>
                <Alert color="blue" title="Values update every 5 s" icon={<IconInfoCircle size={18} />} />
                <State label="light, as an error inside a form or card">
                  <Alert variant="light" color="red" title="That code did not match" icon={<IconAlertTriangle size={18} />}>
                    Enter the code again.
                  </Alert>
                </State>
              </Stack>
            </Specimen>

            <Specimen name="SignalBars · BatteryIndicator" path="web-platform shared/ui">
              <Stack gap="xs">
                <State label="signal by strength">
                  <Group gap="md">
                    {[0, 20, 40, 60, 80, 100].map((v) => (
                      <SignalBars key={v} strength={v} showLabel labelType="value" />
                    ))}
                  </Group>
                </State>
                <State label="battery by charge">
                  <Group gap="md">
                    {[90, 55, 30, 10].map((v) => (
                      <BatteryIndicator key={v} soc={v} showLabel />
                    ))}
                  </Group>
                </State>
                <State label="no reading">
                  <Group gap="md">
                    <SignalBars strength={null} showLabel />
                    <BatteryIndicator soc={null} showLabel />
                  </Group>
                </State>
              </Stack>
            </Specimen>

            <Specimen name="OnlineIndicator" path="web-platform shared/ui/online-indicator">

              <Group gap="lg">
                <State label="online">
                  <OnlineIndicator online />
                </State>
                <State label="offline">
                  <OnlineIndicator online={false} />
                </State>
                <State label="dot only (tables)">
                  <OnlineIndicator online showLabel={false} />
                </State>
              </Group>
            </Specimen>

            <Specimen name="PageHeading · PageHeader" path="web-platform shared/ui/page-heading · @iot/ui atoms/page-header">
              <Stack gap="md">
                <State label="PageHeading: a screen's title">
                  <PageHeading title="Alarms" />
                </State>
                <State label="PageHeading: with a way back, a status and an action">
                  <PageHeading title="Cold Storage A" back={{ label: 'Devices', to: '/devices' }} adornment={<Badge color="green">Online</Badge>} actions={<Button size="xs">Identify</Button>} />
                </State>
                <State label="PageHeader (its own padding): title, description and view tabs">
                  <PageHeader title="Devices" description="10 devices" tabs={[{ value: 'list', label: 'Site List' }, { value: 'map', label: 'Site Map' }]} activeTab="list" onTabChange={() => {}} tabsControl="ds-page-header-view" />
                  <Text id="ds-page-header-view" size="sm" c="dimmed" px="md" pt="xs">
                    The region the tabs switch (tabsControl names it).
                  </Text>
                </State>
              </Stack>
            </Specimen>

            <Specimen name="Rail" path="demo app.layout (Mantine NavLink) · web-platform shared/ui/alarm-count-badge · rail-dock">
              <Group align="stretch" gap="lg" wrap="nowrap">
                <State label="open · Site List active · one alarm">
                  <RailSample />
                </State>
                <State label="collapsed: icons only, each label in its tooltip; the dock stands upright">
                  <RailSample collapsed />
                </State>
              </Group>
            </Specimen>

            <Specimen name="ProfileMenu · RailDock" path="web-platform shared/ui/profile-menu · rail-dock">
              <Stack gap="xs">
                <Group align="flex-end" gap="lg" wrap="nowrap">
                  <State label="menu open: who is signed in, then Sign out">
                    <Box w={240} pt={112} p="md" bg="var(--ct-color-surface-chassis)">
                      <RailDock account={{ ...DS_ACCOUNT, shownOpen: true }} renderTheme={dsTheme} onToggleCollapse={() => {}} />
                    </Box>
                  </State>
                  <State label="phone drawer: 44 px controls, no collapse">
                    <Box w={260} p="md" bg="var(--ct-color-surface-chassis)">
                      <RailDock account={{ ...DS_ACCOUNT, displayName: 'Riley Park', username: 'riley.park', userRole: 'viewer' }} layout="drawer" renderTheme={dsTheme} />
                    </Box>
                  </State>
                </Group>
                <State label="with the console's own item: Change password, before Sign out">
                  <Box w={240} pt={154} p="md" bg="var(--ct-color-surface-chassis)">
                    <RailDock
                      account={{ ...DS_ACCOUNT, shownOpen: true, items: <ChangePasswordItem onClick={() => {}} /> }}
                      renderTheme={dsTheme}
                      onToggleCollapse={() => {}}
                    />
                  </Box>
                </State>
                <Text size="xs" c="dimmed">
                  The button names the person and their role; its menu opens above the dock, or beside the rail when it is collapsed.
                </Text>
              </Stack>
            </Specimen>

            <Specimen name="Tabs" path="web-platform shared/ui/page-tabs">
              <TabsSpecimen />
            </Specimen>

            <Specimen name="Restriction notice · disabled reason" path="web-platform shared/ui/restriction-notice · disabled-reason">
              <Stack gap="sm">
                <RestrictionNoticeView need="owner" held="operator">
                  The device terminal sends commands straight to a node.
                </RestrictionNoticeView>
                <Fieldset variant="unstyled" disabled p={0} m={0}>
                  <DisabledReasonView need="owner" mb="sm" />
                  <Group gap="xs" align="flex-end">
                    <TextInput label="Site name" defaultValue="North warehouse" />
                    <Button>Save location</Button>
                  </Group>
                </Fieldset>
                <Stack gap={4}>
                  <Switch label="Run a mesh on this radio" disabled aria-describedby="ds-why-switch" />
                  <DisabledReasonView need="owner" subject="this" id="ds-why-switch" />
                </Stack>
              </Stack>
            </Specimen>

            <Specimen name="SetupChip · SetupStrip · TodoRow" path="demo shared/ui/setup-status">
              <Stack gap="sm">
                <State label="chip: a node not in service yet">
                  <Group gap="xs">
                    <SetupChip />
                  </Group>
                </State>
                <State label="strip: the top of an unfinished node's Overview">
                  <SetupStrip items={DS_SETUP_ITEMS} to="/devices/node-env-office/settings" />
                </State>
                <State label="rows: to do · done">
                  <Card withBorder padding="md">
                    <DsSettingRow label="Sample interval" name="sample_interval" value="10 s · node’s own" todo />
                    <DsSettingRow label="Heater" name="heater_en" value="Off" todo={false} />
                  </Card>
                </State>
              </Stack>
            </Specimen>

            <Specimen name="StatCard" path="@iot/ui atoms/stat-card, as the dashboard's KpiStat draws it">
              <SimpleGrid cols={2} spacing="xs">
                {KPIS.map((k) => (
                  <State key={k.vm.label} label={k.state}>
                    <KpiStat vm={k.vm} icon={k.icon} />
                  </State>
                ))}
                <State label="loading">
                  <KpiStat vm={{ value: '—', label: 'Active Alarms', description: null, tone: 'neutral' }} icon={IconAlertTriangle} loading />
                </State>
              </SimpleGrid>
            </Specimen>

            <Specimen name="DataField · DataList · MetricRow · SectionLabel · Explainer" path="@iot/ui atoms">
              <Stack gap="sm">
                <State label="DataList of DataFields (mono for identifiers)">
                  <DataList dividers>
                    <DataField label="Version" value="1.4.2" />
                    <DataField label="Link MAC" value="dc:a6:32:00:00:01" mono />
                  </DataList>
                </State>
                <State label="MetricRow">
                  <MetricRow label="Uptime">
                    <Text size="sm">3d 4h</Text>
                  </MetricRow>
                </State>
                <State label="SectionLabel, then a figure with its Explainer">
                  <SectionLabel>Mesh</SectionLabel>
                  <Group gap="xs" justify="space-between">
                    <Group gap={4}>
                      <Text size="sm">Poll success</Text>
                      <Explainer content={{ title: 'Poll success', body: 'The share of polls a node answered in the last cycle.', causes: ['Radio noise', 'A node rebooting'] }} />
                    </Group>
                    <Text size="sm">98 %</Text>
                  </Group>
                </State>
              </Stack>
            </Specimen>

            <Specimen name="DataTable" path="@iot/ui widgets/data-table">
              <Stack gap="sm">
                <DataTable<Row>
                  data={ROWS}
                  columns={[
                    { accessorKey: 'time', header: 'Time' },
                    { accessorKey: 'device', header: 'Device Name' },
                    { accessorKey: 'message', header: 'Message' },
                  ]}
                  getRowId={(r) => r.id}
                  pagination={{ page: 1, pageSize: 25, totalItems: 2, totalPages: 1 }}
                  onPageChange={() => {}}
                  onPageSizeChange={() => {}}
                  variant="card"
                  filterConfig={alarmFilterConfig}
                  filters={{ status: 'active' }}
                  onFiltersChange={() => {}}
                  onClearFilters={() => {}}
                  activeRowId="1"
                />
                <Text size="xs" c="dimmed">
                  The toolbar: a search button, then each filter at its own width. The first row's detail is open beside
                  the table, so it carries the selected-row tint.
                </Text>
                <State label="loading">
                  <DataTableLoading rowCount={2} columnCount={3} />
                </State>
                <State label="error">
                  <DataTableError error={new Error('The gateway did not answer.')} onRetry={() => {}} />
                </State>
                <State label="empty (no rows yet)">
                  <DataTableEmpty message="Alarms appear here when a device crosses a threshold." type="no-data" />
                </State>
                <State label="empty (filtered)">
                  <DataTableEmpty message="No alarms match these filters." type="no-results" />
                </State>
              </Stack>
            </Specimen>

            <Specimen name="Phone cards" path="web-platform widgets/asset-list DeviceCard · entities/alarm AlarmMobileCard">
              <Stack gap="xs" maw={343}>
                <State label="device, normal">
                  <DeviceCard device={dsDevice('Maintenance Bay', false)} kindViewModel={dsSensorVm(27.4, false)} onOpen={() => {}} />
                </State>
                <State label="device, in alarm">
                  <DeviceCard device={dsDevice('Cold Storage A', true)} kindViewModel={dsSensorVm(12.2, true)} onOpen={() => {}} />
                </State>
                <State label="alarm (framed as the list frames it; its figures sit two across at a phone's width)">
                  <Card shadow="sm" withBorder padding={0}>
                    <AlarmMobileCard alarm={DS_ALARM} />
                  </Card>
                </State>
              </Stack>
            </Specimen>

            <Specimen name="AlarmDetailContent" path="web-platform entities/alarm">
              <Box maw={384}>
                <AlarmDetailContent
                  alarm={DS_ALARM}
                  acknowledgeSlot={<AlarmAcknowledgeButton alarm={DS_ALARM} onAcknowledge={() => {}} isPending={false} />}
                />
              </Box>
            </Specimen>

            <Specimen name="Form controls" path="@mantine/core (theme)">
              <Stack gap="sm" maw={360}>
                <TextInput label="Site name" defaultValue="Cold chain warehouse" />
                <Select label="Temperature unit" data={['°C', '°F']} defaultValue="°C" allowDeselect={false} />
                <NumberInput label="High threshold" defaultValue={8} suffix=" °C" decimalScale={1} />
                <SegmentedControl data={['Day', 'Week', 'Month']} defaultValue="Day" aria-label="Range" />
                <Switch label="Send alarm emails" defaultChecked />
                <Textarea label="Site notes" defaultValue="Loading dock doors close at 6 PM." autosize minRows={2} />
              </Stack>
            </Specimen>

            <Specimen name="QueryCard" path="@iot/ui widgets/query-card">
              <SimpleGrid cols={2} spacing="xs">
                <QueryCard title="Loading" query={{ status: 'pending', data: undefined, error: null, isFetching: true }}>
                  {() => null}
                </QueryCard>
                <QueryCard title="Error" query={{ status: 'error', data: undefined, error: new Error('The gateway did not answer.'), isFetching: false }}>
                  {() => null}
                </QueryCard>
                <QueryCard title="Empty" query={{ status: 'success', data: [] as number[], error: null, isFetching: false }} isEmpty={(d) => d.length === 0} empty={{ message: 'Nothing here yet.' }}>
                  {() => null}
                </QueryCard>
                <QueryCard title="Data" query={{ status: 'success', data: [1], error: null, isFetching: false }}>
                  {(d) => <Text size="sm">{d.length} item</Text>}
                </QueryCard>
              </SimpleGrid>
            </Specimen>

            <Specimen name="BaseCard · InfoCard · EntityCard" path="@iot/ui atoms">
              <SimpleGrid cols={2} spacing="xs">
                <BaseCard>
                  <Text size="sm">BaseCard: the plain surface every card is built on</Text>
                </BaseCard>
                <InfoCard title="Gateway" subtitle="Online" icon={IconServer}>
                  <Text size="sm">InfoCard body</Text>
                </InfoCard>
                <InfoCard title="Loading" icon={IconServer} loading />
                <EntityCard statusColor="green">
                  <Text size="sm">EntityCard: its border shows the entity's status (green, normal)</Text>
                </EntityCard>
                <EntityCard statusColor="red" selected>
                  <Text size="sm">EntityCard selected: the selection border replaces the status colour</Text>
                </EntityCard>
                <EntityCard compact onClick={() => {}}>
                  <Text size="sm">EntityCard compact, clickable</Text>
                </EntityCard>
              </SimpleGrid>
            </Specimen>

            <Specimen name="PrimaryValueCell · DimmedDash · DeviceNameLink" path="web-platform shared/ui">
              <Group gap="lg" align="flex-start">
                <State label="value">
                  <PrimaryValueCell label="Temperature" icon={IconTemperature} value="3.6 °C" size="sm" />
                </State>
                <State label="value in alarm">
                  <PrimaryValueCell label="Temperature" icon={IconTemperature} value="12.5 °C" size="sm" tone="red" />
                </State>
                <State label="no reading">
                  <DimmedDash size="sm" label="No reading" />
                </State>
                <State label="device link">
                  <DeviceNameLink deviceId="node-env-cold-a" name="Cold Storage A" />
                </State>
              </Group>
            </Specimen>

            <Specimen name="ClaimGatewayForm" path="web-platform features/claim-gateway">
              <SimpleGrid cols={2} spacing="md">
                <State label="claim">
                  <ClaimGatewayForm onClaim={async () => {}} />
                </State>
                <State label="recovery">
                  <ClaimGatewayForm recovery onClaim={async () => {}} onCancel={() => {}} />
                </State>
              </SimpleGrid>
            </Specimen>

            <Specimen name="Device status · Identify" path="web-platform widgets/asset-list · features/identify-node">
              <Stack gap="xs">
                <State label="status pill (the Site List's Status column)">
                  <Group gap="xs">
                    <NodeStatusBadge status="normal" />
                    <NodeStatusBadge status="alarm" />
                    <NodeStatusBadge status="offline" />
                  </Group>
                </State>
                <State label="status on a phone card">
                  <Group gap="lg">
                    <StatusIndicator device={{ nodeStatus: 'normal', hasUnacknowledged: false }} />
                    <StatusIndicator device={{ nodeStatus: 'alarm', hasUnacknowledged: true }} />
                  </Group>
                </State>
                <State label="Identify in a row: ready · identifying · offline">
                  <Group gap="xs">
                    <IdentifyToggleView variant="compact" active={false} offline={false} syncing={false} allowed onToggle={() => {}} />
                    <IdentifyToggleView variant="compact" active offline={false} syncing={false} allowed onToggle={() => {}} />
                    <IdentifyToggleView variant="compact" active={false} offline syncing={false} allowed onToggle={() => {}} />
                  </Group>
                </State>
                <State label="Identify on a card or device page (44 px)">
                  <IdentifyToggleView variant="default" active={false} offline={false} syncing={false} allowed onToggle={() => {}} />
                </State>
              </Stack>
            </Specimen>

            <Specimen name="SecretOnce" path="web-platform shared/ui/secret-once">
              <Stack gap="sm">
                <State label="one-time code, with the shown-once line">
                  <SecretOnce variant="code" label="code" value="K7QM-2XPA-9TRD" note="It works once and stops working in 7 days. It is shown only now." />
                </State>
                <State label="a line to paste: wraps, never scrolls sideways">
                  <SecretOnce variant="line" label="the line" value={DS_LINE} />
                </State>
                <State label="a labelled value">
                  <SecretOnce variant="field" title="MCP URL" label="MCP URL" value="http://192.168.1.20:8787/mcp" />
                </State>
              </Stack>
            </Specimen>

            <Specimen name="KeyStatus · RowActions" path="web-platform shared/ui/key-status · row-actions">
              <Stack gap="xs">
                <State label="agent key states, as the Users page words them">
                  <Stack gap={6}>
                    <Text size="sm"><KeyStatus agentKey={dsKey({})} personRole="owner" now={DS_NOW} /></Text>
                    <Text size="sm"><KeyStatus agentKey={dsKey({ expiresAt: new Date(DS_NOW + 14 * DS_DAY + 3600_000).toISOString() })} personRole="operator" now={DS_NOW} /></Text>
                    <Text size="sm"><KeyStatus agentKey={dsKey({ cap: 'viewer', actingRole: 'viewer' })} personRole="viewer" now={DS_NOW} /></Text>
                    <Text size="sm"><KeyStatus agentKey={null} personRole="operator" now={DS_NOW} /></Text>
                    <Text size="sm"><KeyStatus agentKey={null} invited personRole="viewer" now={DS_NOW} /></Text>
                    <Text size="sm"><KeyStatus agentKey={dsKey({ state: 'unused', cap: 'viewer', actingRole: 'viewer' })} personRole="viewer" now={DS_NOW} /></Text>
                  </Stack>
                </State>
                <State label="row actions (the dots at a row's end or a card's corner)">
                  <Group gap="xs">
                    <RowActions
                      name="Alex Morgan"
                      actions={[
                        { label: 'Change role', onClick: () => {} },
                        { label: 'Reset password', onClick: () => {} },
                        { label: 'Remove', onClick: () => {}, danger: true },
                      ]}
                    />
                  </Group>
                </State>
              </Stack>
            </Specimen>

          </Box>
          <Box>
            <Specimen name="Layouts" path="@iot/ui layouts">
              <Stack gap="sm">
                <State label="settings-layout">
                  <Box style={{ border: '1px dashed var(--mantine-color-gray-4)' }}>
                    <SettingsLayout title="Settings">
                      <SettingsLayout.Group label="Site">
                        <SettingsLayout.Section id="ds-location" label="Location" icon={IconServer}>
                          <Text size="sm">Location card</Text>
                        </SettingsLayout.Section>
                        <SettingsLayout.Section id="ds-notes" label="Site Notes" icon={IconServer}>
                          <Text size="sm">Site notes card</Text>
                        </SettingsLayout.Section>
                      </SettingsLayout.Group>
                    </SettingsLayout>
                  </Box>
                </State>
                <State label="login-shell">
                  {/* The shell fills the window (min-height 100vh, set inline); in this frame it
                      takes its content's height instead. */}
                  <style>{'[data-ds-login-frame] > div, [data-ds-login-frame] .mantine-Center-root { min-height: 0 !important; }'}</style>
                  <Box data-ds-login-frame="" style={{ overflow: 'hidden', border: '1px dashed var(--mantine-color-gray-4)' }}>
                    <LoginShell wordmark={<Wordmark size="md" as="div" />} tagline="IoT Operations Platform">
                      <Text size="sm">The sign-in form sits here.</Text>
                    </LoginShell>
                  </Box>
                </State>
                <State label="full-bleed-layout">
                  <Box h={80} style={{ display: 'flex', flexDirection: 'column', border: '1px dashed var(--mantine-color-gray-4)' }}>
                    <FullBleedLayout>
                      <Box h="100%" bg="gray.1" p="xs">
                        <Text size="sm">Full-bleed content (the site map)</Text>
                      </Box>
                    </FullBleedLayout>
                  </Box>
                </State>
                <Text size="xs" c="dimmed">
                  page-layout and tabbed-section-layout wrap a route's outlet and are shown on the screens that use them. The alarm table and the site
                  map read the gateway, so they are shown on the Alarms and Site Map screens; their parts are above (DataTable, the alarm badges).
                </Text>
              </Stack>
            </Specimen>
          </Box>
        </Section>
      </Stack>
    </Box>
  )
}

export default DesignSystemPage
