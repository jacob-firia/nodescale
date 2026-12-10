// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import { afterEach, describe, it, expect, vi } from 'vitest'
import { cleanup, screen } from '@testing-library/react'
import { renderWithProviders } from '@iot/web-platform/shared/test-utils'
import { NetworkingSection } from './networking-section'

afterEach(cleanup)

const hostNetwork = {
  hostname: 'gw-lab-1',
  defaultGateway: '192.168.1.254',
  dns: {
    nameservers: ['192.168.1.254', '100.100.100.100'],
    searchDomains: ['example.net'],
  },
  interfaces: [
    {
      name: 'eth0',
      isUp: true,
      mac: '00:00:5e:00:53:01',
      mtu: 1500,
      ipv4Addresses: ['192.168.1.231/24'],
      ipv6Addresses: [],
      carriesDefaultRoute: true,
    },
    {
      name: 'wlan0',
      isUp: false,
      mac: null,
      mtu: 1500,
      ipv4Addresses: [],
      ipv6Addresses: [],
      carriesDefaultRoute: false,
    },
  ],
  timeSync: {
    ntpServiceActive: true,
    synchronized: true,
    serverName: 'time.cloudflare.com',
    serverAddress: '2606:4700:f1::123',
    stratum: 3,
    offsetSeconds: -0.0032,
    rootDistanceSeconds: 0.0176,
    pollIntervalSeconds: 2048,
    packetCount: 635,
    configuredServers: ['time.cloudflare.com', 'time.google.com'],
    fallbackServers: ['0.debian.pool.ntp.org'],
    timezone: 'America/Chicago',
    rtcPresent: true,
    rtcDevice: 'rtc-abx80x 0-0069',
    rtcTime: null,
    rtcOffsetSeconds: 0.37,
  },
}

const { mockUseHostNetwork } = vi.hoisted(() => ({
  mockUseHostNetwork: vi.fn(),
}))

vi.mock('../api/network.queries', () => ({
  useHostNetwork: mockUseHostNetwork,
}))

describe('NetworkingSection', () => {
  it('renders a skeleton while loading', () => {
    mockUseHostNetwork.mockReturnValue({
      data: undefined,
      isLoading: true,
      error: null,
      refetch: vi.fn(),
    })

    renderWithProviders(<NetworkingSection />)

    expect(screen.queryByText('gw-lab-1')).toBeNull()
  })

  it('renders host, interface, and time-sync facts', () => {
    mockUseHostNetwork.mockReturnValue({
      data: hostNetwork,
      isLoading: false,
      error: null,
      refetch: vi.fn(),
    })

    renderWithProviders(<NetworkingSection />)

    expect(screen.getByText('gw-lab-1')).toBeTruthy()
    expect(screen.getByText('192.168.1.254, 100.100.100.100')).toBeTruthy()
    expect(screen.getByText('eth0')).toBeTruthy()
    expect(screen.getByText('192.168.1.231/24')).toBeTruthy()
    expect(screen.getByText('default route')).toBeTruthy()
    expect(screen.getByText('Synchronized')).toBeTruthy()
    expect(
      screen.getByText('time.cloudflare.com (2606:4700:f1::123)')
    ).toBeTruthy()
    expect(screen.getByText('-3.2 ms')).toBeTruthy()
    expect(screen.getByText('Tracking system clock')).toBeTruthy()
  })

  it('shows a down interface as having no addresses', () => {
    mockUseHostNetwork.mockReturnValue({
      data: hostNetwork,
      isLoading: false,
      error: null,
      refetch: vi.fn(),
    })

    renderWithProviders(<NetworkingSection />)

    expect(screen.getByText('wlan0')).toBeTruthy()
    expect(screen.getByText('Down')).toBeTruthy()
    expect(screen.getByText('No addresses')).toBeTruthy()
  })

  it('says so when interface enumeration degraded to nothing', () => {
    // The backend returns an empty list rather than failing the request if it
    // cannot enumerate interfaces — the card must not render blank.
    mockUseHostNetwork.mockReturnValue({
      data: { ...hostNetwork, interfaces: [] },
      isLoading: false,
      error: null,
      refetch: vi.fn(),
    })

    renderWithProviders(<NetworkingSection />)

    expect(screen.getByText('Interface list unavailable')).toBeTruthy()
    // The rest of the panel still renders.
    expect(screen.getByText('gw-lab-1')).toBeTruthy()
  })

  it('surfaces a load failure with a retry affordance', () => {
    const refetch = vi.fn()
    mockUseHostNetwork.mockReturnValue({
      data: undefined,
      isLoading: false,
      error: new Error('Gateway is restarting'),
      refetch,
    })

    renderWithProviders(<NetworkingSection />)

    expect(screen.getByText('Unable to load network information')).toBeTruthy()
    expect(screen.getByText('Gateway is restarting')).toBeTruthy()
    expect(screen.getByRole('button', { name: /try again/i })).toBeTruthy()
  })

  it('shows values hidden from a viewer as plain bullets, with nothing to copy or follow', () => {
    const H = '••••••'
    mockUseHostNetwork.mockReturnValue({
      data: {
        ...hostNetwork,
        hostname: H,
        defaultGateway: H,
        dns: { nameservers: [H], searchDomains: [H] },
        interfaces: [
          {
            ...hostNetwork.interfaces[0],
            mac: H,
            mtu: null,
            ipv4Addresses: [H],
            ipv6Addresses: [H],
          },
        ],
        timeSync: {
          ...hostNetwork.timeSync,
          serverName: H,
          serverAddress: H,
          stratum: null,
          offsetSeconds: null,
          rootDistanceSeconds: null,
          pollIntervalSeconds: null,
          packetCount: null,
          configuredServers: [H],
          fallbackServers: [H],
          rtcDevice: null,
          rtcOffsetSeconds: null,
        },
      },
      isLoading: false,
      error: null,
      refetch: vi.fn(),
    })

    const { container } = renderWithProviders(<NetworkingSection />)

    // Hostname, gateway, DNS, search domains, the one address line (the two
    // hidden lists read as one, not as two addresses), NTP server, configured
    // and fallback servers: each a single dimmed marker.
    const hidden = container.querySelectorAll('[data-redacted]')
    expect(hidden).toHaveLength(8)
    hidden.forEach(el => expect(el.textContent).toBe(H))
    // Nothing to copy or follow, and no address parsed out of the marker.
    expect(container.querySelector('a')).toBeNull()
    expect(screen.queryByRole('button', { name: /copy/i })).toBeNull()
    expect(screen.queryByText(/\(••••••\)/)).toBeNull()
    // Hidden numbers read as unknown rather than crashing.
    expect(screen.getAllByText('Unknown').length).toBeGreaterThan(0)
    expect(screen.getByText('eth0')).toBeTruthy()
  })
})
