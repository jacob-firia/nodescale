// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * Poll semantics, and the bound that keeps them safe.
 *
 * A CoAP poll times out a few percent of the time under load, and a timed-out
 * node keeps its previous values — so a caller that treats "the poll returned"
 * as "my write landed" reads the value from before its own write.
 *
 * The obvious fix is to retry, and the obvious fix is wrong past a point: a
 * poll cycle is not an idempotent read. The gateway counts consecutive
 * failures per node and marks one OFFLINE at `max_failed_polls` (3), so every
 * retry walks a struggling node toward offline — and an offline node fails
 * everything downstream far more expensively than one stale read. These tests
 * pin both halves: the retry exists, and it is bounded.
 */

import { describe, test, expect, vi, afterEach } from 'vitest'
import { FrontendE2EHarness } from './harness'
import { DeviceHandle } from './device-handle'
import { NODE_SET } from '../../config'

/** Stub fetch so each POST returns the next scripted unresponsive list. */
function stubPolls(cycles: string[][]) {
  const urls: string[] = []
  const calls: Array<{ url: string; body: unknown }> = []
  const fetchMock = vi.fn(async (url: string, init?: RequestInit) => {
    urls.push(url)
    calls.push({
      url,
      body: typeof init?.body === 'string' ? JSON.parse(init.body) : undefined,
    })
    const polls = urls.filter(u => u.endsWith('/dev/poll'))
    const unresponsive = cycles[polls.length - 1] ?? []
    return { ok: true, json: async () => ({ unresponsive }) } as unknown as Response
  })
  vi.stubGlobal('fetch', fetchMock)
  const pollCount = () => urls.filter(u => u.endsWith('/dev/poll')).length
  return { urls, calls, pollCount }
}

afterEach(() => {
  vi.unstubAllGlobals()
})

describe('FrontendE2EHarness.poll', () => {
  test('drives exactly one cycle and never retries', async () => {
    const { pollCount } = stubPolls([['tst_node-2'], []])
    const harness = new FrontendE2EHarness('http://gw.test')

    // Reports the miss rather than papering over it: re-polling a node that
    // just timed out is what pushes it to the offline threshold.
    expect(await harness.poll()).toEqual(['tst_node-2'])
    expect(pollCount()).toBe(1)
  })

  test('reports an empty list when every node answered', async () => {
    stubPolls([[]])
    const harness = new FrontendE2EHarness('http://gw.test')

    expect(await harness.poll()).toEqual([])
  })

  test('throws when the dev route rejects the poll', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn(async () => ({ ok: false, status: 503 }) as unknown as Response)
    )
    const harness = new FrontendE2EHarness('http://gw.test')

    await expect(harness.poll()).rejects.toThrow('poll failed (503)')
  })
})

describe('FrontendE2EHarness.pollUntilResponsive', () => {
  test('stops as soon as the named node answers', async () => {
    const { pollCount } = stubPolls([['a', 'b'], ['b']])
    const harness = new FrontendE2EHarness('http://gw.test')

    // 'b' is still silent, but the caller only asked about 'a'.
    expect(await harness.pollUntilResponsive('a')).toBe(true)
    expect(pollCount()).toBe(2)
  })

  test('never exceeds its attempt budget, even when the node stays silent', async () => {
    // The bound is the point: a fourth consecutive failure is what the
    // gateway counts as offline, so an unbounded wait would cause the very
    // outage it is trying to ride out.
    const { pollCount } = stubPolls([['a'], ['a'], ['a'], ['a']])
    const harness = new FrontendE2EHarness('http://gw.test')

    expect(await harness.pollUntilResponsive('a')).toBe(false)
    expect(pollCount()).toBe(3)
  })
})

describe('FrontendE2EHarness.pollUntilFleetResponsive', () => {
  test('costs one cycle when the whole fleet answers', async () => {
    const { pollCount } = stubPolls([[]])
    const harness = new FrontendE2EHarness('http://gw.test')

    expect(await harness.pollUntilFleetResponsive()).toBe(true)
    expect(pollCount()).toBe(1)
  })

  test('keeps going while any node is still silent', async () => {
    const { pollCount } = stubPolls([['a'], ['b'], []])
    const harness = new FrontendE2EHarness('http://gw.test')

    // Different node each cycle: the caller has no one node in mind, so the
    // post-condition is the empty set rather than one name being absent.
    expect(await harness.pollUntilFleetResponsive()).toBe(true)
    expect(pollCount()).toBe(3)
  })

  test('never exceeds its attempt budget', async () => {
    const { pollCount } = stubPolls([['a'], ['a'], ['a'], ['a']])
    const harness = new FrontendE2EHarness('http://gw.test')

    expect(await harness.pollUntilFleetResponsive()).toBe(false)
    expect(pollCount()).toBe(3)
  })
})

describe('FrontendE2EHarness.transition', () => {
  test('does not wait for a node it has just told to stop answering', async () => {
    const { pollCount } = stubPolls([['a'], ['a'], ['a']])
    const harness = new FrontendE2EHarness('http://gw.test')

    await harness.transition('a', 'set_online', { online: false })

    // One cycle, so the gateway observes the silence — but no retry, because
    // the node answering would mean the command failed.
    expect(pollCount()).toBe(1)
  })

  test('waits for the node on every other command', async () => {
    const { pollCount } = stubPolls([['a'], []])
    const harness = new FrontendE2EHarness('http://gw.test')

    await harness.transition('a', 'set_mode', { mode: 'AUTO' })

    expect(pollCount()).toBe(2)
  })
})

describe('DeviceHandle.batch', () => {
  test('retries the poll until the node it wrote to answers', async () => {
    const { pollCount } = stubPolls([['tst_node-2'], []])
    const harness = new FrontendE2EHarness('http://gw.test')
    harness.refetch = async () => {}
    const handle = new DeviceHandle(harness, 'tst_node-2', 'node-tst_node-2')

    await handle.batch([{ feature: 'pwr', prop: 'iIn', value: 1.2 }])

    // One cycle missed the node; the second got it. A single cycle would have
    // left the write unread with nothing later in a test to drive another.
    expect(pollCount()).toBe(2)
  })

  test('stops after one cycle when the node answered', async () => {
    const { pollCount } = stubPolls([[], []])
    const harness = new FrontendE2EHarness('http://gw.test')
    harness.refetch = async () => {}
    const handle = new DeviceHandle(harness, 'tst_node-2', 'node-tst_node-2')

    await handle.batch([{ feature: 'pwr', prop: 'iIn', value: 1.2 }])

    expect(pollCount()).toBe(1)
  })

  test('force-reads exactly the properties it set, before polling', async () => {
    const { calls, urls } = stubPolls([[]])
    const harness = new FrontendE2EHarness('http://gw.test')
    harness.refetch = async () => {}
    const handle = new DeviceHandle(harness, 'tst_node-2', 'node-tst_node-2')

    await handle.batch([
      { feature: 'pwr', prop: 'iIn', value: 1.2 },
      { feature: 'pwr', prop: 'vIn', value: 24.1 },
      { feature: NODE_SET, prop: 'utcSync', value: true },
    ])

    // Without this, a FLOAT set close to the value the mock generated is
    // suppressed by the reporting deadband and the gateway serves the old one.
    const forceRead = calls.find(c => c.url.includes('/dev/force-read/'))
    expect(forceRead?.url).toContain('/dev/force-read/tst_node-2')
    expect(forceRead?.body).toEqual({
      targets: { pwr: ['iIn', 'vIn'], [NODE_SET]: ['utcSync'] },
    })

    // Order matters: the queue is drained by the next poll, so a force-read
    // issued after it would take effect a cycle too late.
    expect(urls.findIndex(u => u.includes('/dev/force-read/'))).toBeLessThan(
      urls.findIndex(u => u.endsWith('/dev/poll'))
    )
  })
})
