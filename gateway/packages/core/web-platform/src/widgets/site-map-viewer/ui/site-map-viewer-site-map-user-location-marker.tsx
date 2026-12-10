// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * UserLocationMarker Component
 *
 * The operator's own GPS position as an always-on map layer: a blue dot
 * with a translucent accuracy circle, updating live via watchPosition for
 * as long as the map is open.
 *
 * The watch starts on mount, so the browser's permission prompt appears
 * when the site map opens. Errors are silent by design — a denied or
 * unavailable location simply leaves the fix null, which the toolbar
 * button reads as its greyed-out state; a toast on every page open would
 * nag operators who deliberately said no. The map never centers itself
 * on a fix — centering is the toolbar button's explicit action.
 */

import { useEffect } from 'react'
import { Circle, CircleMarker } from './site-map-viewer-leaflet'

import { useSiteMapStore } from '../api/site-map.store'

export function UserLocationMarker(): React.ReactElement | null {
  const fix = useSiteMapStore(s => s.userLocation)
  const setUserLocation = useSiteMapStore(s => s.setUserLocation)

  useEffect(() => {
    if (!(window.isSecureContext && 'geolocation' in navigator)) return

    const watchId = navigator.geolocation.watchPosition(
      pos => {
        const { latitude, longitude, accuracy } = pos.coords
        setUserLocation({ lat: latitude, lng: longitude, accuracy })
      },
      () => {
        setUserLocation(null)
      },
      // maximumAge 5s: a slightly stale fix is fine for a passive layer and
      // saves the GPS radio; contrast "place at my location", which demands
      // a fresh fix because it writes the value to a device.
      { enableHighAccuracy: true, maximumAge: 5_000 }
    )
    return () => {
      navigator.geolocation.clearWatch(watchId)
      setUserLocation(null)
    }
  }, [setUserLocation])

  if (!fix) return null

  return (
    <>
      <Circle
        center={[fix.lat, fix.lng]}
        radius={fix.accuracy}
        pathOptions={{
          color: '#228be6',
          weight: 1,
          opacity: 0.4,
          fillColor: '#228be6',
          fillOpacity: 0.1,
        }}
        interactive={false}
      />
      <CircleMarker
        center={[fix.lat, fix.lng]}
        radius={7}
        pathOptions={{
          color: '#ffffff',
          weight: 2,
          fillColor: '#228be6',
          fillOpacity: 1,
        }}
        interactive={false}
      />
    </>
  )
}
