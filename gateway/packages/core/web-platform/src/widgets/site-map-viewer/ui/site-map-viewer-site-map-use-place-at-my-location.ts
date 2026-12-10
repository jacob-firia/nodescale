// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * "Place at my location" — feeds the operator's GPS fix into the existing
 * repositioning flow rather than writing straight to the device. A phone GPS
 * fix is only good to a few meters and units can sit closer together
 * than that, so the operator must see where the marker landed (and be able
 * to drag it) before Confirm fires the property write.
 *
 * Gated on window.isSecureContext: geolocation is a secure-context-only
 * browser API, and the deployed gateway serves plain HTTP on the LAN
 * (deploy/caddy/Caddyfile :8000), where the button renders disabled with
 * the reason. It works on localhost dev and inside a host page's frame — the
 * frame delegates geolocation through its allow attribute.
 */

import { useCallback, useState } from 'react'

import { showErrorToast } from '../../../shared/lib/toast'
import { useSiteMapStore } from '../api/site-map.store'

const GPS_TIMEOUT_MS = 10_000

export function geolocationErrorMessage(err: GeolocationPositionError): string {
  switch (err.code) {
    case err.PERMISSION_DENIED:
      return 'Location permission denied — allow location access for this site in your browser settings'
    case err.POSITION_UNAVAILABLE:
      return 'Location unavailable — your device could not get a position fix'
    case err.TIMEOUT:
      return 'Location timed out — move to a clearer view of the sky and try again'
    default:
      return 'Location request failed'
  }
}

export function usePlaceAtMyLocation(nodeId: string | undefined): {
  placeAtMyLocation: () => void
  isLocating: boolean
  isSupported: boolean
} {
  const startRepositioning = useSiteMapStore(s => s.startRepositioning)
  const centerOnNode = useSiteMapStore(s => s.centerOnNode)
  const [isLocating, setIsLocating] = useState(false)

  const isSupported =
    typeof window !== 'undefined' &&
    window.isSecureContext &&
    'geolocation' in navigator

  const placeAtMyLocation = useCallback(() => {
    if (!nodeId || !isSupported || isLocating) return
    setIsLocating(true)
    navigator.geolocation.getCurrentPosition(
      pos => {
        setIsLocating(false)
        const { latitude, longitude } = pos.coords
        // No toast on success: the marker snapping to the fix and the
        // confirm bar appearing already announce the result, and a snackbar
        // on top of them covers the map the operator is about to drag on.
        startRepositioning(nodeId, { lat: latitude, lng: longitude })
        centerOnNode(latitude, longitude)
      },
      err => {
        setIsLocating(false)
        showErrorToast(new Error(geolocationErrorMessage(err)))
      },
      // maximumAge 0: never reuse a cached fix — the operator is walking the
      // field, so a stale position defeats the point of the button.
      { enableHighAccuracy: true, timeout: GPS_TIMEOUT_MS, maximumAge: 0 }
    )
  }, [
    nodeId,
    isSupported,
    isLocating,
    startRepositioning,
    centerOnNode,
  ])

  return { placeAtMyLocation, isLocating, isSupported }
}
