// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * The site map's Leaflet bindings: the map, its layers and their overlays, as
 * React components over plain Leaflet.
 *
 * The framework depends on Leaflet alone, under its BSD licence; the common
 * React binding for Leaflet carries a licence that is not OSI-approved, so the
 * few pieces the site map uses are written here instead.
 *
 * Each component makes one Leaflet object when it mounts, adds it to the map
 * (an overlay binds itself to the layer it sits in), keeps it in step with
 * the props Leaflet can change in place, and removes it when it unmounts.
 * Options Leaflet reads only when it makes the object (a tile layer's
 * attribution, a map's zoom controls) are read once: give the component a new
 * key to change one. Props carry Leaflet's own option names.
 */

import L from 'leaflet'
import {
  createContext,
  useContext,
  useEffect,
  useImperativeHandle,
  useLayoutEffect,
  useRef,
  useState,
  type CSSProperties,
  type ReactNode,
  type ReactPortal,
  type Ref,
} from 'react'
import { createPortal } from 'react-dom'

const MapContext = createContext<L.Map | null>(null)
/** The layer an overlay (a tooltip or a popup) binds itself to. */
const LayerContext = createContext<L.Layer | null>(null)

/** The map this component is drawn in. Only inside a `LeafletMap`. */
export function useMap(): L.Map {
  const map = useContext(MapContext)
  if (!map) throw new Error('useMap() is only usable inside a <LeafletMap>')
  return map
}

/** The options object without its undefined keys, which Leaflet would take as values. */
function defined<T extends object>(options: T): Partial<T> {
  return Object.fromEntries(
    Object.entries(options).filter(([, value]) => value !== undefined)
  ) as Partial<T>
}

/** Same plain data: coordinates, bounds, path styles. */
function sameData(a: unknown, b: unknown): boolean {
  return a === b || JSON.stringify(a) === JSON.stringify(b)
}

/**
 * Applies a prop to the Leaflet object when it changes. The object was made
 * with the first value, so the first render applies nothing.
 */
function useSync<V>(
  value: V,
  apply: (value: V) => void,
  same: (a: V, b: V) => boolean = Object.is
): void {
  const last = useRef(value)
  useEffect(() => {
    if (same(last.current, value)) return
    last.current = value
    apply(value)
  })
}

/**
 * Listens on a Leaflet object for as long as the component is mounted.
 *
 * The listeners are registered once per set of event names and call the
 * latest handlers through a ref. Taking them off and putting them back at each
 * render would drop an event fired in between, such as the view change a
 * page's first fit makes in the same commit.
 */
function useEvents(
  target: L.Evented,
  handlers: L.LeafletEventHandlerFnMap | undefined
): void {
  const latest = useRef(handlers)
  latest.current = handlers
  const names = Object.entries(handlers ?? {})
    .filter(([, handler]) => handler !== undefined)
    .map(([name]) => name)
    .sort()
    .join(' ')
  useEffect(() => {
    if (!names) return
    const listeners = names.split(' ').map(
      name =>
        [
          name,
          (event: L.LeafletEvent) =>
            (
              latest.current as
                | Record<string, L.LeafletEventHandlerFn | undefined>
                | undefined
            )?.[name]?.(event),
        ] as const
    )
    for (const [name, listener] of listeners) target.on(name, listener)
    return () => {
      for (const [name, listener] of listeners) target.off(name, listener)
    }
  }, [target, names])
}

/** Listens on the map; returns it. */
export function useMapEvents(handlers: L.LeafletEventHandlerFnMap): L.Map {
  const map = useMap()
  useEvents(map, handlers)
  return map
}

/** Makes the layer once, and keeps it on the map while mounted. */
function useLayer<T extends L.Layer>(make: () => T): T {
  const map = useMap()
  const [layer] = useState(make)
  useEffect(() => {
    map.addLayer(layer)
    return () => {
      map.removeLayer(layer)
    }
  }, [map, layer])
  return layer
}

// ---------------------------------------------------------------------------
// The map
// ---------------------------------------------------------------------------

interface LeafletMapProps {
  readonly center: L.LatLngExpression
  readonly zoom: number
  /** Read when the map is made. */
  readonly options?: L.MapOptions
  readonly className?: string
  readonly style?: CSSProperties
  readonly children?: ReactNode
}

/**
 * A Leaflet map in a div of its own. Its children are drawn once the map
 * exists, so each of them can call `useMap`.
 *
 * `center` and `zoom` set the first view only: the view moves after that
 * through the map itself, as the site map's events handler moves it.
 */
export function LeafletMap({
  center,
  zoom,
  options,
  className,
  style,
  children,
}: LeafletMapProps): React.ReactElement {
  const container = useRef<HTMLDivElement>(null)
  const initial = useRef({ center, zoom, options })
  const [map, setMap] = useState<L.Map | null>(null)

  // Made before paint, so the first frame has the map in it, and removed on
  // unmount (and between React's two mounts in development).
  useLayoutEffect(() => {
    const element = container.current
    if (!element) return
    const { center, zoom, options } = initial.current
    const made = L.map(element, options).setView(center, zoom)
    setMap(made)
    return () => {
      made.remove()
      setMap(null)
    }
  }, [])

  return (
    <div ref={container} className={className} style={style}>
      {map && <MapContext.Provider value={map}>{children}</MapContext.Provider>}
    </div>
  )
}

// ---------------------------------------------------------------------------
// Layers
// ---------------------------------------------------------------------------

interface TileLayerProps {
  readonly url: string
  readonly attribution?: string
  readonly maxZoom?: number
  readonly maxNativeZoom?: number
  readonly referrerPolicy?: L.TileLayerOptions['referrerPolicy']
}

export function TileLayer({ url, ...options }: TileLayerProps): null {
  const layer = useLayer(() => L.tileLayer(url, defined(options)))
  useSync(url, next => layer.setUrl(next))
  return null
}

interface MarkerProps {
  readonly position: L.LatLngExpression
  readonly icon: L.Icon | L.DivIcon
  readonly draggable?: boolean
  readonly opacity?: number
  readonly zIndexOffset?: number
  /** Read when the marker is made. */
  readonly pane?: string
  readonly eventHandlers?: L.LeafletEventHandlerFnMap
  readonly ref?: Ref<L.Marker>
  /** A `Tooltip` or a `Popup`. */
  readonly children?: ReactNode
}

export function Marker({
  position,
  icon,
  draggable = false,
  opacity,
  zIndexOffset,
  pane,
  eventHandlers,
  ref,
  children,
}: MarkerProps): React.ReactElement {
  const marker = useLayer(() =>
    L.marker(
      position,
      defined({ icon, draggable, opacity, zIndexOffset, pane })
    )
  )
  useImperativeHandle(ref, () => marker, [marker])
  useSync(position, next => marker.setLatLng(next), sameData)
  useSync(icon, next => marker.setIcon(next))
  useSync(opacity, next => marker.setOpacity(next ?? 1))
  useSync(zIndexOffset, next => marker.setZIndexOffset(next ?? 0))
  useSync(draggable, next => {
    // Kept in the options too, which Leaflet reads if it adds the marker again.
    marker.options.draggable = next
    if (next) marker.dragging?.enable()
    else marker.dragging?.disable()
  })
  useEvents(marker, eventHandlers)
  return (
    <LayerContext.Provider value={marker}>{children}</LayerContext.Provider>
  )
}

interface PathProps {
  readonly pathOptions?: L.PathOptions
  /** Read when the path is made. */
  readonly interactive?: boolean
  /** Read when the path is made. */
  readonly pane?: string
  /** A `Tooltip` or a `Popup`. */
  readonly children?: ReactNode
}

/** A path's options: its style, then the options beside it. */
function pathOptionsOf({
  pathOptions,
  interactive,
  pane,
}: PathProps): L.PathOptions {
  return { ...pathOptions, ...defined({ interactive, pane }) }
}

/** Restyles a path when its style changes. */
function usePathStyle(path: L.Path, pathOptions?: L.PathOptions): void {
  useSync(pathOptions, next => path.setStyle(next ?? {}), sameData)
}

export function Polyline({
  positions,
  children,
  ...props
}: PathProps & {
  readonly positions: L.LatLngExpression[]
}): React.ReactElement {
  const line = useLayer(() => L.polyline(positions, pathOptionsOf(props)))
  useSync(positions, next => line.setLatLngs(next), sameData)
  usePathStyle(line, props.pathOptions)
  return <LayerContext.Provider value={line}>{children}</LayerContext.Provider>
}

/** A circle whose radius is in metres. */
export function Circle({
  center,
  radius,
  ...props
}: PathProps & {
  readonly center: L.LatLngExpression
  readonly radius: number
}): null {
  const circle = useLayer(() =>
    L.circle(center, { ...pathOptionsOf(props), radius })
  )
  useSync(center, next => circle.setLatLng(next), sameData)
  useSync(radius, next => circle.setRadius(next))
  usePathStyle(circle, props.pathOptions)
  return null
}

/** A circle whose radius is in pixels. */
export function CircleMarker({
  center,
  radius,
  ...props
}: PathProps & {
  readonly center: L.LatLngExpression
  readonly radius: number
}): null {
  const circle = useLayer(() =>
    L.circleMarker(center, { ...pathOptionsOf(props), radius })
  )
  useSync(center, next => circle.setLatLng(next), sameData)
  useSync(radius, next => circle.setRadius(next))
  usePathStyle(circle, props.pathOptions)
  return null
}

export function Rectangle({
  bounds,
  ...props
}: PathProps & { readonly bounds: L.LatLngBounds }): null {
  const rectangle = useLayer(() => L.rectangle(bounds, pathOptionsOf(props)))
  useSync(bounds, next => rectangle.setBounds(next), sameData)
  usePathStyle(rectangle, props.pathOptions)
  return null
}

interface ImageOverlayProps {
  readonly url: string
  readonly bounds: L.LatLngBounds
  readonly opacity?: number
  readonly zIndex?: number
  /** Read when the overlay is made. */
  readonly interactive?: boolean
  /** Read when the overlay is made. */
  readonly pane?: string
}

export function ImageOverlay({
  url,
  bounds,
  ...options
}: ImageOverlayProps): null {
  const overlay = useLayer(() => L.imageOverlay(url, bounds, defined(options)))
  useSync(url, next => overlay.setUrl(next))
  useSync(bounds, next => overlay.setBounds(next), sameData)
  useSync(options.opacity, next => overlay.setOpacity(next ?? 1))
  useSync(options.zIndex, next => overlay.setZIndex(next ?? 1))
  return null
}

// ---------------------------------------------------------------------------
// Overlays: a tooltip or a popup on the layer it sits in
// ---------------------------------------------------------------------------

function useParentLayer(name: string): L.Layer {
  const layer = useContext(LayerContext)
  if (!layer) throw new Error(`<${name}> is only usable inside a layer`)
  return layer
}

/**
 * The node an overlay shows, with its React children drawn into it. Leaflet
 * moves the node into the overlay when it opens, so the children are drawn
 * already and the overlay is measured with them in it.
 */
function useOverlayContent(children: ReactNode): {
  readonly node: HTMLElement
  readonly portal: ReactPortal
} {
  const [node] = useState(() => document.createElement('div'))
  return { node, portal: createPortal(children, node) }
}

interface TooltipProps {
  readonly sticky?: boolean
  readonly direction?: L.Direction
  readonly offset?: L.PointExpression
  readonly opacity?: number
  readonly children: ReactNode
}

export function Tooltip({ children, ...options }: TooltipProps): ReactPortal {
  const layer = useParentLayer('Tooltip')
  const { node, portal } = useOverlayContent(children)
  const optionsKey = JSON.stringify(options)
  useEffect(() => {
    layer.bindTooltip(node, defined(JSON.parse(optionsKey) as TooltipProps))
    return () => {
      layer.unbindTooltip()
    }
  }, [layer, node, optionsKey])
  return portal
}

export function Popup({
  children,
}: {
  readonly children: ReactNode
}): ReactPortal {
  const layer = useParentLayer('Popup')
  const { node, portal } = useOverlayContent(children)
  useEffect(() => {
    layer.bindPopup(node)
    return () => {
      layer.unbindPopup()
    }
  }, [layer, node])
  return portal
}
