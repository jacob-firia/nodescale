// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * The gateway on the site map: its panel, and moving it.
 *
 * Clicking the gateway opens its panel in place of any device's; Edit Position
 * makes the marker draggable; Confirm writes the dragged spot as the site's
 * location (`PUT /gateway/location`), with the marker staying where it was
 * dropped. Assertions read the store and the settings cache, which is what the
 * marker reads: Leaflet does not run under jsdom.
 */

import { describe, expect, it, vi, beforeEach } from 'vitest'
import { renderHook } from '@testing-library/react'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import React from 'react'

vi.mock('../../../shared/lib/api-client', () => ({
  fetchResource: vi.fn(),
  mutateResource: vi.fn(),
  getApiBaseUrl: vi.fn().mockReturnValue('/api/v1'),
}))

vi.mock('../../../shared/lib/toast', () => ({
  showSuccessToast: vi.fn(),
  showErrorToast: vi.fn(),
}))

const { mutateResource } = await import('../../../shared/lib/api-client')
const mockMutate = vi.mocked(mutateResource)
const { showSuccessToast, showErrorToast } =
  await import('../../../shared/lib/toast')

const { useUpdateGatewayPosition } = await import('./site-map.mutations')
const { useSiteMapStore } = await import('./site-map.store')
const { gatewayKeys } =
  await import('../../../entities/settings/api/settings.keys')

const OLD = { lat: 33.45, lng: -112.07 }
const NEW = { lat: 33.451234, lng: -112.071234 }

function makeClient(): QueryClient {
  return new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  })
}

function wrapper(client: QueryClient) {
  return function Wrapper({ children }: { children: React.ReactNode }) {
    return React.createElement(QueryClientProvider, { client }, children)
  }
}

/** Let the mocked request and its callbacks run (all microtasks). */
function flush(): Promise<void> {
  return new Promise(resolve => setTimeout(resolve, 0))
}

beforeEach(() => {
  vi.clearAllMocks()
  useSiteMapStore.getState().reset()
  useSiteMapStore.getState().setGateway(OLD)
})

describe('the gateway panel', () => {
  it('opens in place of a device panel, and a device closes it', () => {
    const store = useSiteMapStore.getState()
    store.selectNode('wp-1')
    store.selectGateway()
    let s = useSiteMapStore.getState()
    expect(s.gatewayPanelOpen).toBe(true)
    expect(s.devicePanelOpen).toBe(false)
    expect(s.selectedNodeId).toBeNull()

    s.selectNode('wp-1')
    s = useSiteMapStore.getState()
    expect(s.gatewayPanelOpen).toBe(false)
    expect(s.devicePanelOpen).toBe(true)
  })

  it('Edit Position closes the panel and drags the gateway, not a device', () => {
    useSiteMapStore.getState().selectGateway()
    useSiteMapStore.getState().startGatewayRepositioning(OLD)
    const s = useSiteMapStore.getState()
    expect(s.gatewayPanelOpen).toBe(false)
    expect(s.repositioning).toEqual({
      isActive: true,
      target: 'gateway',
      nodeId: null,
      currentDragPosition: OLD,
    })
    // A device's confirm has nothing to write while the gateway moves.
    expect(useSiteMapStore.getState().confirmRepositioning()).toBeNull()
  })
})

describe('useUpdateGatewayPosition', () => {
  function seedSettings(client: QueryClient): void {
    client.setQueryData(gatewayKeys.settings(), {
      gatewayLat: OLD.lat,
      gatewayLng: OLD.lng,
      locationSet: true,
      siteName: 'Bench',
    })
  }

  async function confirmDrag(client: QueryClient): Promise<void> {
    const { result } = renderHook(() => useUpdateGatewayPosition(), {
      wrapper: wrapper(client),
    })
    const store = useSiteMapStore.getState()
    store.startGatewayRepositioning(OLD)
    store.updateDragPosition(NEW.lat, NEW.lng)
    result.current.handleConfirm()
    await flush()
  }

  it('writes the dragged spot as the site location', async () => {
    const client = makeClient()
    seedSettings(client)
    mockMutate.mockResolvedValueOnce({ gatewayLat: NEW.lat })

    await confirmDrag(client)

    expect(mockMutate).toHaveBeenCalledWith(
      '/gateway/location',
      'PUT',
      expect.anything(),
      { gatewayLat: NEW.lat, gatewayLng: NEW.lng }
    )
    expect(useSiteMapStore.getState().gateway).toEqual(NEW)
    expect(useSiteMapStore.getState().repositioning.isActive).toBe(false)
    expect(client.getQueryData(gatewayKeys.settings())).toMatchObject({
      gatewayLat: NEW.lat,
      gatewayLng: NEW.lng,
      siteName: 'Bench',
    })
    expect(showSuccessToast).toHaveBeenCalledWith('Gateway position updated')
  })

  it('says so when the gateway refuses, and re-reads the settings', async () => {
    const client = makeClient()
    seedSettings(client)
    const invalidate = vi.spyOn(client, 'invalidateQueries')
    mockMutate.mockRejectedValueOnce(new Error('out of range'))

    await confirmDrag(client)

    expect(showErrorToast).toHaveBeenCalled()
    expect(invalidate).toHaveBeenCalledWith({
      queryKey: gatewayKeys.settings(),
    })
  })

  it('does nothing while a device, not the gateway, is being moved', async () => {
    const client = makeClient()
    const { result } = renderHook(() => useUpdateGatewayPosition(), {
      wrapper: wrapper(client),
    })
    useSiteMapStore.getState().startRepositioning('wp-1', NEW)
    result.current.handleConfirm()
    await flush()
    expect(mockMutate).not.toHaveBeenCalled()
    expect(useSiteMapStore.getState().repositioning.isActive).toBe(true)
  })
})
