// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * The firmware screens' three calls, carried by the platform client: a read,
 * a JSON write or delete, and a file upload sent as the form itself.
 */
import { beforeEach, describe, expect, it, vi } from 'vitest'

const fetchResource = vi.fn()
const mutateResource = vi.fn()

vi.mock('../../../shared/lib/api-client', () => ({
  fetchResource: (...args: unknown[]) => fetchResource(...args),
  mutateResource: (...args: unknown[]) => mutateResource(...args),
}))

const { platformFirmwareApi } = await import('./platform-firmware-api')

beforeEach(() => {
  fetchResource.mockReset().mockResolvedValue({ items: [] })
  mutateResource.mockReset().mockResolvedValue({ ok: true })
})

describe('platformFirmwareApi', () => {
  it('reads a path under the API', async () => {
    await expect(
      platformFirmwareApi.get('/firmware/available')
    ).resolves.toEqual({ items: [] })
    expect(fetchResource).toHaveBeenCalledWith(
      '/firmware/available',
      expect.anything()
    )
  })

  it('sends a JSON body, or a delete with none', async () => {
    await platformFirmwareApi.send('POST', '/firmware/rollouts', { a: 1 })
    await platformFirmwareApi.send('DELETE', '/firmware/rollouts/r1')

    expect(mutateResource.mock.calls).toEqual([
      ['/firmware/rollouts', 'POST', expect.anything(), { a: 1 }],
      ['/firmware/rollouts/r1', 'DELETE', expect.anything(), undefined],
    ])
  })

  it('uploads the form itself', async () => {
    const form = new FormData()
    await platformFirmwareApi.upload('/firmware/upload', form)

    expect(mutateResource).toHaveBeenCalledWith(
      '/firmware/upload',
      'POST',
      expect.anything(),
      form
    )
  })
})
