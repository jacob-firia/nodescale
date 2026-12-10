// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import type { ReactElement } from 'react'
import { Stack } from '@mantine/core'
import {
  IconMapPin,
  IconNotes,
  IconRouter,
  IconRuler2,
  IconTopologyRing,
} from '@tabler/icons-react'
import { useParams } from 'react-router-dom'
import { SettingsLayout } from '@iot/ui/layouts'
import { MeshSettings } from '../../widgets/mesh-settings'
import { PageHeading } from '../../shared/ui/page-heading'
import { usePageTitle } from '../../shared/hooks'
import {
  LocationSection,
  NetworkingSection,
  SiteNotesSection,
  UnitsSection,
} from '../../widgets/site-settings'
import { getSettingsSections } from '../../shared/ui/settings-section-slots'
import { useCurrentUser } from '../session/session'
import classes from './settings.page.module.css'

/**
 * Settings, as one page with a side list of its sections, so every section is
 * one click from any other: Site (location, notes, units), Mesh (each radio's
 * network) and System (the host's network and clock). A composed pack's
 * sections (`WebPack.settingsSections`) follow the page's own in the group
 * each names (`Site`, `Mesh` or `System`), and a section that names no group
 * follows the groups; one naming a group this page does not have is not
 * drawn.
 *
 * `/settings/<section id>` opens the page at that section (`/settings/mesh`
 * at the mesh); an id the page does not have opens it at the top.
 */
export function SettingsPage(): ReactElement {
  const { section } = useParams()
  const isAdmin = useCurrentUser().data?.isAdmin === true
  usePageTitle('Settings')

  return (
    <Stack gap={0} className={classes.page}>
      <PageHeading title="Settings" />
      <SettingsLayout
        title="Settings"
        initialSection={section}
        inset={false}
        cardPadding="lg"
      >
        <SettingsLayout.Group label="Site">
          <SettingsLayout.Section
            id="location"
            label="Location"
            icon={IconMapPin}
          >
            <LocationSection />
          </SettingsLayout.Section>
          <SettingsLayout.Section
            id="site-notes"
            label="Site Notes"
            icon={IconNotes}
            bare
          >
            <SiteNotesSection />
          </SettingsLayout.Section>
          <SettingsLayout.Section
            id="units"
            label="Measurement Units"
            navLabel="Units"
            icon={IconRuler2}
          >
            <UnitsSection />
          </SettingsLayout.Section>
          {packSections('Site')}
        </SettingsLayout.Group>

        <SettingsLayout.Group label="Mesh">
          {/* The mesh widget draws its own titled cards, one per radio and
              one for the statistics, so its section adds no card around them. */}
          <SettingsLayout.Section
            id="mesh"
            label="Mesh Network"
            icon={IconTopologyRing}
            bare
          >
            <MeshSettings isAdmin={isAdmin} />
          </SettingsLayout.Section>
          {packSections('Mesh')}
        </SettingsLayout.Group>

        <SettingsLayout.Group label="System">
          {/* The host's network draws its own titled cards (host,
              interfaces, time synchronization). */}
          <SettingsLayout.Section
            id="networking"
            label="Networking"
            icon={IconRouter}
            bare
          >
            <NetworkingSection />
          </SettingsLayout.Section>
          {packSections('System')}
        </SettingsLayout.Group>

        {packSections(undefined)}
      </SettingsLayout>
    </Stack>
  )
}

/**
 * The sections packs add to one group, or with no group, after the page's
 * own: elements in the layout's own children, where it finds its side list.
 */
function packSections(group: string | undefined): ReactElement[] {
  return getSettingsSections(group).map(
    ({ id, label, icon, component: Section }) => (
      <SettingsLayout.Section key={id} id={id} label={label} icon={icon}>
        <Section />
      </SettingsLayout.Section>
    )
  )
}
