// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * The site map's Leaflet bindings, against real Leaflet in a real browser:
 * each component puts its layer on the map, keeps it in step with its props,
 * takes it off on unmount, and calls the handlers of the latest render.
 */
import { describe, expect, test, vi } from 'vitest'
import { render } from 'vitest-browser-react'
import L from 'leaflet'
import { createRef, type ReactNode } from 'react'

import {
  LeafletMap,
  Marker,
  Polyline,
  TileLayer,
  Tooltip,
  useMap,
  useMapEvents,
} from './site-map-viewer-leaflet'

const ICON = L.divIcon({ className: 'test-marker', iconSize: [10, 10] })
const OTHER_ICON = L.divIcon({ className: 'other-marker', iconSize: [10, 10] })

/** Hands the map out of the tree, for the test to inspect. */
function MapProbe({ onMap }: { onMap: (map: L.Map) => void }): null {
  onMap(useMap())
  return null
}

function Frame({
  children,
  onMap,
}: {
  children?: ReactNode
  onMap: (map: L.Map) => void
}) {
  return (
    <LeafletMap
      center={[40, -40]}
      zoom={15}
      options={{ zoomControl: false }}
      style={{ width: 400, height: 300 }}
    >
      <MapProbe onMap={onMap} />
      {children}
    </LeafletMap>
  )
}

describe('LeafletMap', () => {
  test('makes the map with the first view and draws its children inside it', async () => {
    let map: L.Map | undefined
    const screen = await render(<Frame onMap={m => (map = m)} />)
    expect(map).toBeDefined()
    expect(map!.getZoom()).toBe(15)
    expect(map!.getCenter().lat).toBeCloseTo(40)
    expect(map!.options.zoomControl).toBe(false)
    expect(
      screen.container.querySelector('.leaflet-container')
    ).not.toBeNull()
  })
})

describe('Marker', () => {
  test('is on the map while mounted, follows its props, and leaves on unmount', async () => {
    let map: L.Map | undefined
    const ref = createRef<L.Marker>()
    const view = (props: {
      show: boolean
      lat: number
      icon: L.DivIcon
      draggable: boolean
    }) => (
      <Frame onMap={m => (map = m)}>
        {props.show && (
          <Marker
            ref={ref}
            position={[props.lat, -40]}
            icon={props.icon}
            draggable={props.draggable}
          />
        )}
      </Frame>
    )
    const screen = await render(
      view({ show: true, lat: 40, icon: ICON, draggable: false })
    )
    const marker = ref.current!
    expect(map!.hasLayer(marker)).toBe(true)
    expect(marker.getElement()?.classList.contains('test-marker')).toBe(true)
    expect(marker.dragging?.enabled()).toBe(false)

    await screen.rerender(
      view({ show: true, lat: 40.001, icon: OTHER_ICON, draggable: true })
    )
    expect(ref.current).toBe(marker)
    expect(marker.getLatLng().lat).toBeCloseTo(40.001, 6)
    expect(marker.getElement()?.classList.contains('other-marker')).toBe(true)
    expect(marker.dragging?.enabled()).toBe(true)

    await screen.rerender(
      view({ show: false, lat: 40.001, icon: OTHER_ICON, draggable: true })
    )
    expect(map!.hasLayer(marker)).toBe(false)
  })

  test("calls the latest render's handler", async () => {
    const ref = createRef<L.Marker>()
    const first = vi.fn()
    const second = vi.fn()
    const view = (onClick: () => void) => (
      <Frame onMap={() => {}}>
        <Marker
          ref={ref}
          position={[40, -40]}
          icon={ICON}
          eventHandlers={{ click: onClick }}
        />
      </Frame>
    )
    const screen = await render(view(first))
    await screen.rerender(view(second))
    ref.current!.fire('click')
    expect(first).not.toHaveBeenCalled()
    expect(second).toHaveBeenCalledTimes(1)
  })

  test('shows its tooltip with the React children drawn in it', async () => {
    const ref = createRef<L.Marker>()
    await render(
      <Frame onMap={() => {}}>
        <Marker ref={ref} position={[40, -40]} icon={ICON}>
          <Tooltip direction="top" offset={[0, -8]}>
            <span>N-1 — Normal</span>
          </Tooltip>
        </Marker>
      </Frame>
    )
    const marker = ref.current!
    marker.openTooltip()
    const tooltip = marker.getTooltip()!
    expect(tooltip.options.direction).toBe('top')
    expect(tooltip.getElement()?.textContent).toBe('N-1 — Normal')
  })
})

describe('Polyline', () => {
  test('restyles and moves in place', async () => {
    let map: L.Map | undefined
    const view = (color: string, lat: number) => (
      <Frame onMap={m => (map = m)}>
        <Polyline
          positions={[
            [40, -40],
            [lat, -40.001],
          ]}
          pathOptions={{ color, weight: 3 }}
          interactive={false}
        />
      </Frame>
    )
    const screen = await render(view('#ff0000', 40.001))
    const lines = () => {
      const found: L.Polyline[] = []
      map!.eachLayer(layer => {
        if (layer instanceof L.Polyline) found.push(layer)
      })
      return found
    }
    const [line] = lines()
    expect(line!.options.color).toBe('#ff0000')
    expect(line!.options.interactive).toBe(false)

    await screen.rerender(view('#00ff00', 40.002))
    expect(lines()).toEqual([line])
    expect(line!.options.color).toBe('#00ff00')
    expect((line!.getLatLngs()[1] as L.LatLng).lat).toBeCloseTo(40.002, 6)
  })
})

describe('TileLayer', () => {
  test('asks for tiles under its referrer policy and credits its source', async () => {
    let map: L.Map | undefined
    await render(
      <Frame onMap={m => (map = m)}>
        <TileLayer
          url="data:image/gif;base64,R0lGODlhAQABAAAAACw="
          attribution="Test tiles"
          referrerPolicy="strict-origin-when-cross-origin"
        />
      </Frame>
    )
    const layers: L.TileLayer[] = []
    map!.eachLayer(layer => {
      if (layer instanceof L.TileLayer) layers.push(layer)
    })
    expect(layers).toHaveLength(1)
    expect(layers[0]!.options.referrerPolicy).toBe(
      'strict-origin-when-cross-origin'
    )
    expect(
      map!.getContainer().querySelector('.leaflet-control-attribution')
        ?.textContent
    ).toContain('Test tiles')
  })
})

describe('useMapEvents', () => {
  test("hears a view change with the latest render's handler", async () => {
    let map: L.Map | undefined
    const first = vi.fn()
    const second = vi.fn()
    function Listener({ onMove }: { onMove: () => void }): null {
      useMapEvents({ moveend: onMove })
      return null
    }
    const screen = await render(
      <Frame onMap={m => (map = m)}>
        <Listener onMove={first} />
      </Frame>
    )
    await screen.rerender(
      <Frame onMap={m => (map = m)}>
        <Listener onMove={second} />
      </Frame>
    )
    map!.setView([40.01, -40], 15, { animate: false })
    expect(first).not.toHaveBeenCalled()
    expect(second).toHaveBeenCalledTimes(1)
  })
})
