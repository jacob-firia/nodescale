// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import { useState, type ReactElement } from 'react'
import {
  AppShell,
  Burger,
  CloseButton,
  Drawer,
  FocusTrap,
  Group,
  NavLink,
  ScrollArea,
  Title,
  Tooltip,
} from '@mantine/core'
import { useDisclosure, useMediaQuery } from '@mantine/hooks'
import { IconApps } from '@tabler/icons-react'
import { Link, Outlet, useLocation } from 'react-router-dom'
import { BrandWordmark } from '@iot/ui/atoms/brand-wordmark'
import { SnapSheet } from '@iot/ui/widgets/snap-sheet'

import { selectRole, useAuthStore } from '../../app/stores/auth-store'
import { useAsideStore } from '../../app/stores/aside-store'
import { useSidebarStore } from '../../app/stores/sidebar-store'
import { roleMayDo } from '../../shared/lib/roles'
import { PageHeadingSlotProvider } from '../../shared/ui/page-heading'
import { useModuleNavSections } from '../../shared/ui/use-module-nav'
import type { ConsoleBrand, ConsoleNavItem } from '../console-config'
import { useCurrentUser } from '../session/session'
import classes from './console-layout.module.css'
import { activeItem } from './active-nav-item'
import { CONNECTION_STATUS, RailFoot } from './rail-foot'

/**
 * The rail: the app's own entries, then the module pages packs add
 * (`WebPack.navSections`) while each one's `visibleWhen` holds. The rail has
 * no headings, so a module section's items follow on with no label.
 */
function useRailItems(nav: readonly ConsoleNavItem[]): readonly ConsoleNavItem[] {
  const user = useCurrentUser()
  const sections = useModuleNavSections({
    ownPaths: nav.map(item => item.to),
    isAdmin: user.data?.isAdmin === true,
  })
  return [
    ...nav,
    ...sections.flatMap(section =>
      section.items.map(item => ({
        to: item.path,
        label: item.label,
        icon: item.icon ?? IconApps,
        badge: item.badge,
      }))
    ),
  ]
}

/** A class from the module, as the strict index-signature typing wants it. */
function css(name: string): string {
  return classes[name] ?? ''
}

const NAV_LINK_CLASSES = { root: css('navLink'), label: css('navLabel') }
const NAV_LINK_COLLAPSED_CLASSES = {
  root: `${css('navLink')} ${css('navLinkCollapsed')}`,
  section: css('navSectionCollapsed'),
  body: css('navBodyCollapsed'),
}

/**
 * The console's shell: a rail the full height of the window
 * (brand, navigation, then account, theme and collapse at its foot) and a
 * header band at the top of each page, level with the brand, that each page's
 * `PageHeading` portals its title into, with the gateway's connection dot at
 * its right-hand end, and a side panel a page can open through the platform's
 * aside store. Below `sm` a slim header carries the logo and the burger, the
 * band is a white title row under it, and the rail opens over the page.
 *
 * The side panel takes the window's width into account:
 * from `md` up it sits beside the page; between `sm` and `md` the page is too
 * narrow to share, so the panel opens as a drawer over it from the right; below
 * `sm` it is a sheet from the bottom with a drag handle, as tall as its content
 * up to the window, so every field and the panel's action are on it.
 */
export function ConsoleLayout({
  brand,
  nav,
}: {
  readonly brand: ConsoleBrand
  /** The app's own rail entries, in order. */
  readonly nav: readonly ConsoleNavItem[]
}): ReactElement {
  const [opened, { toggle, close }] = useDisclosure()
  const { desktopExpanded, toggleDesktop } = useSidebarStore()
  const location = useLocation()
  const role = useAuthStore(selectRole)
  const aside = useAsideStore()
  const [bandSlot, setBandSlot] = useState<HTMLDivElement | null>(null)
  const narrow = useMediaQuery('(max-width: 47.99em)')
  // Between `sm` and `md` the side panel is a drawer over the page.
  const tablet = useMediaQuery('(min-width: 48em) and (max-width: 61.99em)')
  const railItems = useRailItems(nav)
  const visibleItems = railItems.filter(
    item => !item.operation || roleMayDo(role, item.operation)
  )
  const active = activeItem(location.pathname, visibleItems)
  const Mark = brand.mark
  // Collapsed applies to the desktop rail; the mobile rail always has labels.
  const collapsed = !desktopExpanded && !opened

  return (
    <AppShell
      className={css('shell')}
      header={{ height: { base: 52, sm: 0 } }}
      navbar={{
        width: desktopExpanded ? 240 : 72,
        breakpoint: 'sm',
        collapsed: { mobile: !opened },
      }}
      aside={{
        width: aside.width,
        breakpoint: 'md',
        // Below `md` the panel is the drawer or the sheet instead (see below).
        collapsed: { desktop: !aside.open, mobile: true },
      }}
      padding={0}
    >
      <AppShell.Header hiddenFrom="sm">
        <Group h="100%" px="md" gap="sm" wrap="nowrap">
          <Link to="/" className={css('brandLink')}>
            <BrandWordmark brand={brand} size="sm" as="div" />
          </Link>
          <div className={css('headerSpacer')} />
          <Burger
            opened={opened}
            onClick={toggle}
            size="sm"
            aria-label={opened ? 'Close navigation' : 'Open navigation'}
          />
        </Group>
      </AppShell.Header>

      <AppShell.Navbar>
        <AppShell.Section className={css('brand')} visibleFrom="sm">
          <Link to="/" className={css('brandLink')}>
            {collapsed ? (
              <Mark size={36} />
            ) : (
              <BrandWordmark brand={brand} size="md" as="div" />
            )}
          </Link>
        </AppShell.Section>

        <AppShell.Section grow component={ScrollArea} className={css('nav')}>
          <nav aria-label="Main navigation">
            {visibleItems.map(item => {
              const Icon = item.icon
              const Badge = item.badge
              const link = (
                <NavLink
                  key={item.to}
                  component={Link}
                  to={item.to}
                  label={item.label}
                  aria-label={collapsed ? item.label : undefined}
                  leftSection={<Icon size={22} />}
                  rightSection={Badge && !collapsed ? <Badge /> : undefined}
                  active={item.to === active}
                  onClick={close}
                  classNames={
                    collapsed ? NAV_LINK_COLLAPSED_CLASSES : NAV_LINK_CLASSES
                  }
                />
              )
              return collapsed ? (
                <Tooltip
                  key={item.to}
                  label={item.label}
                  position="right"
                  withArrow
                >
                  {link}
                </Tooltip>
              ) : (
                link
              )
            })}
          </nav>
        </AppShell.Section>

        <AppShell.Section className={css('foot')}>
          <RailFoot
            layout={narrow ? 'drawer' : collapsed ? 'upright' : 'rail'}
            onToggleCollapse={toggleDesktop}
          />
        </AppShell.Section>
      </AppShell.Navbar>

      {/* A page's side panel (the site map's selected device), opened and
          filled through the platform's aside store. */}
      <AppShell.Aside>
        <Group
          justify="space-between"
          wrap="nowrap"
          px="md"
          className={css('asideHead')}
        >
          <Title order={3} fz="lg" style={{ overflowWrap: 'anywhere' }}>
            {aside.title}
          </Title>
          <CloseButton onClick={aside.closeAside} aria-label="Close panel" />
        </Group>
        <AppShell.Section grow component={ScrollArea} p="md">
          {aside.content}
        </AppShell.Section>
      </AppShell.Aside>

      {/* Between `sm` and `md`: the panel as a drawer over the page, which
          keeps its whole width underneath rather than a sliver beside it. */}
      <Drawer
        opened={tablet && aside.open}
        onClose={aside.closeAside}
        position="right"
        size={aside.width}
        title={aside.title}
        closeButtonProps={{ 'aria-label': 'Close panel' }}
        overlayProps={{ backgroundOpacity: 0.4 }}
        // Above Leaflet's panes, which stack at 400 and up.
        zIndex={1100}
        classNames={{ title: css('sheetTitle') }}
      >
        {/* First focus lands at the drawer's start, not on its close button:
            opened with a tap, the X would otherwise wear a focus ring. Tab
            still reaches the X first. */}
        <FocusTrap.InitialFocus />
        {aside.content}
      </Drawer>

      {/* Below `sm`: the panel as a sheet from the bottom, the list dimmed
          above it, closed by its X, a drag down or a tap on the list. */}
      {narrow && aside.open && (
        <SnapSheet
          open
          onClose={aside.closeAside}
          detent={aside.detent}
          title={aside.title}
          header={
            <Group
              justify="space-between"
              wrap="nowrap"
              px="md"
              className={css('asideHead')}
            >
              <Title order={3} fz="lg" style={{ overflowWrap: 'anywhere' }}>
                {aside.title}
              </Title>
              <CloseButton
                onClick={aside.closeAside}
                aria-label="Close panel"
              />
            </Group>
          }
        >
          {aside.content}
        </SnapSheet>
      )}

      <AppShell.Main>
        <div ref={setBandSlot} className={css('band')} data-page-band />
        <PageHeadingSlotProvider slot={bandSlot} status={CONNECTION_STATUS}>
          <div className={css('content')}>
            <Outlet />
          </div>
        </PageHeadingSlotProvider>
      </AppShell.Main>
    </AppShell>
  )
}
