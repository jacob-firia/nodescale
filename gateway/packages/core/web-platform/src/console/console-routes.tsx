// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import type { ComponentType, ReactElement, ReactNode } from 'react'
import { Center, Stack, Text, ThemeIcon, Title } from '@mantine/core'
import { IconError404, type Icon } from '@tabler/icons-react'
import { useRouteError, type RouteObject } from 'react-router-dom'

import { SettingsBootstrap } from '../entities/settings'
import { usePageTitle } from '../shared/hooks/use-page-title'
import { setDevicePaths } from '../shared/lib/device-path'
import { PageHeading } from '../shared/ui/page-heading'
import { ConnectAgentPage } from './agents/connect-agent.page'
import { AlarmsPage } from './alarms/alarms.page'
import type { ConsoleConfig } from './console-config'
import { DashboardPage } from './dashboard/dashboard.page'
import { DeviceDetailPage, DeviceTabContent } from './device/device-detail.page'
import { consoleDevicePaths } from './device/device-paths'
import { DevicesPage } from './devices/devices.page'
import { SettingsPage } from './settings/settings.page'
import { RequireSession } from './session/require-session'
import { ConsoleLayout } from './shell/console-layout'
import { LoginPage } from './sign-in/login-page'

interface StatusPageProps {
  readonly title: string
  readonly icon: Icon
  readonly heading: string
  readonly children: ReactNode
}

/** A page whose whole content is one centred statement of its state. */
function StatusPage({
  title,
  icon: StatusIcon,
  heading,
  children,
}: StatusPageProps): ReactElement {
  usePageTitle(title)
  return (
    <Stack gap="md">
      <PageHeading title={title} />
      <Center style={{ flex: 1, minHeight: '60vh' }} p="xl">
        <Stack align="center" gap="md" ta="center" maw={440}>
          <ThemeIcon color="gray" variant="light" size={64} radius="xl">
            <StatusIcon size={32} aria-hidden="true" />
          </ThemeIcon>
          <Title order={3} fw={600}>
            {heading}
          </Title>
          <Text size="sm" c="dimmed">
            {children}
          </Text>
        </Stack>
      </Center>
    </Stack>
  )
}

function NotFoundPage(): ReactElement {
  return (
    <StatusPage title="Not found" icon={IconError404} heading="Page not found">
      This page does not exist.
    </StatusPage>
  )
}

/** The error boundary of every console route. */
function RouteError(): ReactElement {
  const error = useRouteError()
  const message = error instanceof Error ? error.message : 'Unexpected error'
  return (
    <Stack gap="md" p="xl">
      <Title order={2}>Something went wrong</Title>
      <Text c="dimmed">{message}</Text>
    </Stack>
  )
}

type FirmwareScreens = typeof import('../widgets/firmware-updates')

/** A firmware route's screen, its module fetched the first time one is visited. */
function firmware(
  pick: (m: FirmwareScreens) => ComponentType
): () => Promise<{ Component: ComponentType }> {
  return async () => {
    const Screen = pick(await import('../widgets/firmware-updates'))
    return { Component: () => <TitledFirmware screen={Screen} /> }
  }
}

/**
 * The platform's firmware screens, titled here: the firmware page sets no tab
 * title of its own, as the other consoles that mount it title it themselves.
 */
function TitledFirmware({
  screen: Screen,
}: {
  readonly screen: ComponentType
}): ReactElement {
  usePageTitle('Firmware')
  return <Screen />
}

/** The console's own pages, inside the signed-in shell. */
const CONSOLE_PAGES: readonly RouteObject[] = [
  { index: true, element: <DashboardPage /> },
  { path: 'devices', element: <DevicesPage /> },
  // The Devices page's Site Map tab (a static segment outranks `:id`).
  { path: 'devices/map', element: <DevicesPage /> },
  {
    path: 'devices/:id',
    element: <DeviceDetailPage />,
    // The page's tabs, each its own address; the bare page is its overview.
    children: [
      { index: true, element: <DeviceTabContent /> },
      { path: ':tab', element: <DeviceTabContent /> },
    ],
  },
  // Firmware: the platform's screens (firmwarePaths), under the
  // FirmwareApiProvider the app mounts; loaded when first visited. One
  // route for the page's tabs, so a tab change keeps the page (and its
  // Update draft); the static segments below outrank `:tab`.
  { path: 'firmware/:tab?', lazy: firmware(m => m.FirmwarePage) },
  { path: 'firmware/broadcast', lazy: firmware(m => m.BroadcastDetail) },
  {
    path: 'firmware/rollouts/:rolloutId',
    lazy: firmware(m => m.RolloutDetailRoute),
  },
  { path: 'alarms', element: <AlarmsPage /> },
  { path: 'settings', element: <SettingsPage /> },
  { path: 'settings/:section', element: <SettingsPage /> },
  { path: 'agents', element: <ConnectAgentPage /> },
  // Owners only, so loaded when first visited rather than with every page.
  {
    path: 'users',
    lazy: async () => ({ Component: (await import('./users/users.page')).UsersPage }),
  },
]

/** The pages an app adds to its console. */
export interface ConsolePages {
  /** The app's own pages, inside the signed-in shell, after the console's. */
  readonly pages?: readonly RouteObject[]
  /** Pages that need no session, beside the sign-in screens. */
  readonly publicRoutes?: readonly RouteObject[]
  /** The composed packs' pages (`WebPack.routes`), after the app's own. */
  readonly moduleRoutes?: readonly RouteObject[]
}

/**
 * The console's route table: sign-in, and the welcome page for a person with
 * a one-time code, open to anyone; then the signed-in shell, with the
 * console's pages (the dashboard, the Site List and Site Map, the device
 * page, firmware, alarms, settings, Connect an Agent and Users), the app's
 * pages, the packs' pages and a not-found page. The shell loads the site's
 * timezone and units into the platform's stores before any page formats a
 * time or a reading.
 *
 * The platform's shared links to a device (a device's name in the alarm
 * list, an alarm's "view device") lead to the console's device page.
 */
export function buildConsoleRoutes(
  config: ConsoleConfig,
  { pages = [], publicRoutes = [], moduleRoutes = [] }: ConsolePages = {}
): RouteObject[] {
  setDevicePaths(consoleDevicePaths)
  const signIn = { brand: config.brand, tagline: config.tagline }
  return [
    { path: '/login', element: <LoginPage {...signIn} />, errorElement: <RouteError /> },
    // Loaded when first visited: most people never see it, so it is not in every page's bundle.
    {
      path: '/welcome',
      lazy: async () => {
        const { WelcomePage } = await import('./sign-in/welcome-page')
        return { Component: () => <WelcomePage {...signIn} /> }
      },
      errorElement: <RouteError />,
    },
    ...publicRoutes.map(route => ({ errorElement: <RouteError />, ...route })),
    {
      path: '/',
      element: (
        <RequireSession>
          <SettingsBootstrap>
            <ConsoleLayout brand={config.brand} nav={config.nav} />
          </SettingsBootstrap>
        </RequireSession>
      ),
      errorElement: <RouteError />,
      children: [
        ...CONSOLE_PAGES,
        ...pages,
        ...moduleRoutes,
        { path: '*', element: <NotFoundPage /> },
      ],
    },
  ]
}
