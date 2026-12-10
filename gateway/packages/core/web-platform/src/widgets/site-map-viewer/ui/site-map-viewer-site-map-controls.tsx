// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * MapControls Component
 *
 * The map's two buttons, placed as Google Maps places them: a round layers
 * button in the top-right corner, and My location in the bottom-right.
 *
 * The layers button opens the layers drawer: from the bottom of the screen at
 * half its height on a phone (the map dimmed behind it), from the right on a
 * wider screen (the map left as it is). Its home view is a grid of labelled
 * tiles, so every control says what it does in words rather than leaning on a
 * tooltip:
 *
 *   - Map type: street or satellite.
 *   - Map details: each mesh's links (Wi-SUN, Thread, either or both on a
 *     gateway running two), asset tags, dot mode. A toggle applies at once,
 *     so the map shows the result.
 *   - Tools: filter devices and the overlay image open in the drawer itself,
 *     with a back arrow to the grid; centering on the gateway and fitting the
 *     fleet close the drawer and move the map.
 *
 * The X, a click away from the drawer, and Escape all close it, keeping
 * whatever was set.
 */

import { useState } from 'react'
import {
  ActionIcon,
  Button,
  Drawer,
  Group,
  SimpleGrid,
  Stack,
  Text,
  Tooltip,
  UnstyledButton,
} from '@mantine/core'
import { useMediaQuery } from '@mantine/hooks'
import {
  IconArrowLeft,
  IconArrowsMaximize,
  IconCircles,
  IconCurrentLocation,
  IconFilter,
  IconHome,
  IconMap,
  IconPhoto,
  IconRadar,
  IconSatellite,
  IconStack2,
} from '@tabler/icons-react'

import { IconDeviceHub } from '../../../shared/ui/material-icons'

import { useRoleMayDo } from '../../../shared/lib/roles'
import { useSiteMapStore } from '../api/site-map.store'
import { useMeshLabels } from '../../../entities/mesh'
import { isMeshDrawn } from '../model/site-map.mesh-layers.rules'
import { hasActiveMapFilters } from '../model/site-map.types'
import { FilterPanelContent } from './site-map-viewer-site-map-filter-panel'
import { OverlayPanelContent } from './site-map-viewer-site-map-overlay-panel'
import { useMapTileLayers } from './site-map-viewer-site-map-tile-layers'

import styles from './site-map-viewer-site-map-controls.module.css'

interface MapControlsProps {
  hidden?: boolean
  /**
   * Frame the whole fleet. Supplied by the page, which is the only layer that
   * knows where the devices are; omitted by embedded previews, and the tile
   * disappears rather than sitting there doing nothing.
   */
  onFitToFleet?: () => void
}

/** A Tabler icon, or the material-style hub icon drawn to the same props. */
type TileIcon = React.ComponentType<{
  size?: number | string
  stroke?: number | string
  'aria-hidden'?: boolean | 'true' | 'false'
}>

interface LayerTileProps {
  readonly icon: TileIcon
  readonly label: string
  /** A toggle's state; omitted for a tool, which acts rather than toggles. */
  readonly active?: boolean
  /** A tool whose effect is in force (filters hiding devices): drawn as on. */
  readonly highlighted?: boolean
  readonly disabled?: boolean
  readonly onClick: () => void
}

/** An icon in a rounded square with its name beneath, as Google Maps draws one. */
function LayerTile({
  icon: Icon,
  label,
  active,
  highlighted,
  disabled,
  onClick,
}: LayerTileProps): React.ReactElement {
  return (
    <UnstyledButton
      className={styles.tile}
      onClick={onClick}
      disabled={disabled}
      aria-pressed={active}
      data-active={active || highlighted || undefined}
    >
      <span className={styles.tileIcon}>
        <Icon size={24} stroke={1.75} aria-hidden="true" />
      </span>
      <Text component="span" size="xs" className={styles.tileLabel}>
        {label}
      </Text>
    </UnstyledButton>
  )
}

function LayerSection({
  title,
  children,
}: {
  readonly title: string
  readonly children: React.ReactNode
}): React.ReactElement {
  return (
    <Stack gap="xs" component="section" aria-label={title}>
      <Text size="sm" fw={600}>
        {title}
      </Text>
      <SimpleGrid cols={3} spacing="xs" verticalSpacing="sm">
        {children}
      </SimpleGrid>
    </Stack>
  )
}

/** What the drawer shows: the tile grid, or one tool opened inside it. */
type DrawerView = 'layers' | 'filter' | 'overlay'

const VIEW_TITLES: Record<DrawerView, string> = {
  layers: 'Map layers',
  filter: 'Filter devices',
  overlay: 'Overlay image',
}

function LayersGrid({
  onFitToFleet,
  onOpenView,
  onClose,
}: {
  readonly onFitToFleet: (() => void) | undefined
  readonly onOpenView: (view: DrawerView) => void
  readonly onClose: () => void
}): React.ReactElement {
  const mapType = useSiteMapStore(s => s.mapType)
  const setMapType = useSiteMapStore(s => s.setMapType)
  // A choice between base maps only when the product supplies imagery.
  const tileLayers = useMapTileLayers()
  const dotModeEnabled = useSiteMapStore(s => s.dotModeEnabled)
  const toggleDotMode = useSiteMapStore(s => s.toggleDotMode)
  const meshOverlayVisible = useSiteMapStore(s => s.meshOverlayVisible)
  const hiddenMeshes = useSiteMapStore(s => s.hiddenMeshes)
  const toggleMeshLayer = useSiteMapStore(s => s.toggleMeshLayer)
  const assetTagsVisible = useSiteMapStore(s => s.assetTagsVisible)
  const toggleAssetTags = useSiteMapStore(s => s.toggleAssetTags)
  const centerOnGateway = useSiteMapStore(s => s.centerOnGateway)
  const hasGateway = useSiteMapStore(s => s.gateway !== null)
  const filtersActive = useSiteMapStore(s => hasActiveMapFilters(s.filters))
  // The overlay tool only adds, places and deletes the image (the map draws a
  // saved one regardless), so a role that can do none of those doesn't get it.
  const mayAddOverlay = useRoleMayDo('POST /api/v1/overlays')
  const mayMoveOverlay = useRoleMayDo('PATCH /api/v1/overlays')
  const mayDeleteOverlay = useRoleMayDo('DELETE /api/v1/overlays')
  const mayEditOverlay = mayAddOverlay || mayMoveOverlay || mayDeleteOverlay

  // Two meshes: a tile each. One: a single tile, which names no radio.
  const meshLabels = useMeshLabels()
  const radios = meshLabels ? [...meshLabels.keys()] : null
  const meshTiles: { radio: string | null; label: string }[] = meshLabels
    ? [...meshLabels].map(([radio, label]) => ({
        radio,
        label: `${label} links`,
      }))
    : [{ radio: null, label: 'Mesh links' }]
  const meshState = { meshOverlayVisible, hiddenMeshes }

  /** A tool that moves the map closes the drawer first, so the move is seen. */
  const moveMap = (act: () => void) => () => {
    onClose()
    act()
  }

  return (
    <Stack gap="lg">
      {tileLayers?.satellite && (
        <LayerSection title="Map type">
          <LayerTile
            icon={IconMap}
            label="Street"
            active={mapType === 'street'}
            onClick={() => setMapType('street')}
          />
          <LayerTile
            icon={IconSatellite}
            label="Satellite"
            active={mapType === 'satellite'}
            onClick={() => setMapType('satellite')}
          />
        </LayerSection>
      )}

      <LayerSection title="Map details">
        {meshTiles.map(tile => (
          <LayerTile
            key={tile.radio ?? 'only'}
            icon={IconDeviceHub}
            label={tile.label}
            active={isMeshDrawn(meshState, tile.radio)}
            onClick={() => toggleMeshLayer(tile.radio, radios)}
          />
        ))}
        <LayerTile
          icon={IconRadar}
          label="Asset tags"
          active={assetTagsVisible}
          onClick={toggleAssetTags}
        />
        <LayerTile
          icon={IconCircles}
          label="Dot mode"
          active={dotModeEnabled}
          onClick={toggleDotMode}
        />
      </LayerSection>

      <LayerSection title="Tools">
        <LayerTile
          icon={IconFilter}
          label="Filter devices"
          highlighted={filtersActive}
          onClick={() => onOpenView('filter')}
        />
        {mayEditOverlay && (
          <LayerTile
            icon={IconPhoto}
            label="Overlay image"
            onClick={() => onOpenView('overlay')}
          />
        )}
        {/* No gateway at a site whose location was never set: nothing to
            center on. */}
        {hasGateway && (
          <LayerTile
            icon={IconHome}
            label="Center on gateway"
            onClick={moveMap(centerOnGateway)}
          />
        )}
        {onFitToFleet && (
          <LayerTile
            icon={IconArrowsMaximize}
            label="Fit to fleet"
            onClick={moveMap(onFitToFleet)}
          />
        )}
      </LayerSection>
    </Stack>
  )
}

/** The filters, with a way back to every device at the top. */
function FilterView(): React.ReactElement {
  const filtersActive = useSiteMapStore(s => hasActiveMapFilters(s.filters))
  const resetFilters = useSiteMapStore(s => s.resetFilters)
  return (
    <Stack gap="md">
      <Group justify="space-between" wrap="nowrap">
        <Text size="sm" c="dimmed">
          {filtersActive
            ? 'Some devices are hidden from the map.'
            : 'Every device is on the map.'}
        </Text>
        <Button
          variant="light"
          size="xs"
          onClick={resetFilters}
          disabled={!filtersActive}
        >
          Reset
        </Button>
      </Group>
      <FilterPanelContent />
    </Stack>
  )
}

function DrawerTitle({
  view,
  onBack,
}: {
  readonly view: DrawerView
  readonly onBack: () => void
}): React.ReactElement {
  return (
    <Group gap="xs" wrap="nowrap">
      {view !== 'layers' && (
        <ActionIcon
          variant="subtle"
          color="gray"
          onClick={onBack}
          aria-label="Back to map layers"
        >
          <IconArrowLeft size={20} />
        </ActionIcon>
      )}
      <span>{VIEW_TITLES[view]}</span>
    </Group>
  )
}

export function MapControls({
  hidden,
  onFitToFleet,
}: MapControlsProps): React.ReactElement | null {
  const [open, setOpen] = useState(false)
  const [view, setView] = useState<DrawerView>('layers')
  const isMobile = useMediaQuery('(max-width: 48em)')

  if (hidden) return null

  const close = () => setOpen(false)

  return (
    <>
      <ActionIcon
        className={styles.fab}
        data-map-control
        variant="default"
        size={48}
        radius="xl"
        onClick={() => {
          setView('layers')
          setOpen(true)
        }}
        aria-label="Map layers"
        aria-haspopup="dialog"
        aria-expanded={open}
      >
        <IconStack2 size={22} />
      </ActionIcon>

      <MyLocationButton />

      <Drawer
        opened={open}
        onClose={close}
        position={isMobile ? 'bottom' : 'right'}
        size={isMobile ? '50%' : 380}
        title={<DrawerTitle view={view} onBack={() => setView('layers')} />}
        // The phone's sheet dims the map above it, as Google Maps does; the
        // desktop drawer leaves the map as it is. The overlay stays either
        // way, transparent on desktop, so a click away still closes it.
        overlayProps={{ backgroundOpacity: isMobile ? 0.4 : 0 }}
        // Leaflet's panes stack at 400 and up without a containing context,
        // so the drawer and its overlay must sit above them.
        zIndex={1100}
        radius={isMobile ? 'lg' : 0}
        classNames={{ title: styles.drawerTitle, body: styles.drawerBody }}
      >
        {view === 'layers' && (
          <LayersGrid
            onFitToFleet={onFitToFleet}
            onOpenView={setView}
            onClose={close}
          />
        )}
        {view === 'filter' && <FilterView />}
        {/* Placing the image or deleting it ends the visit to the panel:
            placing needs the map uncovered. */}
        {view === 'overlay' && <OverlayPanelContent onClose={close} />}
      </Drawer>
    </>
  )
}

/**
 * Centre the map on the operator, from the bottom-right corner as Google Maps
 * has it. Enabled only while a GPS fix exists (the always-on watch feeds it):
 * greyed covers every no-fix reason at once.
 */
function MyLocationButton(): React.ReactElement {
  const userLocation = useSiteMapStore(s => s.userLocation)
  const centerOnNode = useSiteMapStore(s => s.centerOnNode)
  const label = userLocation ? 'My location' : 'Your location is unavailable'
  return (
    <Tooltip label={label} position="left">
      <ActionIcon
        className={styles.locate}
        data-map-control
        variant="default"
        size={48}
        radius="xl"
        disabled={!userLocation}
        onClick={() =>
          userLocation && centerOnNode(userLocation.lat, userLocation.lng)
        }
        aria-label="My location"
      >
        <IconCurrentLocation size={22} />
      </ActionIcon>
    </Tooltip>
  )
}
