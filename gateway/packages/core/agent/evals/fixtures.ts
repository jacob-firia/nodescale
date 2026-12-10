// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * The fixtures, against the reference application's `demo_default` mock
 * fleet: tst_node-6 an environment sensor at 22 °C, tst_node-7 one at 68 °C
 * past its high-temperature threshold. The gateway knows each as
 * `node-<mock id>` (it commissions what it discovers under that id), and
 * the mock's own routes take the mock id. Each write fixture uses properties no
 * other fixture writes, so they pass in any order. Each call budget leaves room
 * for a model that opens with `start` and `guide`, as the plugin's skill tells
 * it to, before the calls the task itself needs.
 */

import type { SiteSnapshot } from '../src/gateway/facts.js'
import { out, type Fixture, type Session, type Truth } from './fixture.js'

const MOCK_COOL = 'tst_node-6'
const MOCK_HOT = 'tst_node-7'
const COOL = `node-${MOCK_COOL}`
const HOT = `node-${MOCK_HOT}`
const NO_WRITES = ['set', 'invoke']

interface NodeOut {
  id: string
  name: string
  online: boolean
  values: Record<string, Record<string, { value?: unknown; unit?: string }>>
  checklist: {
    complete: boolean
    missing: {
      item: string
      state: string
      featureSet?: string
      property?: string
      action?: 'put-in-service'
    }[]
  }
}

interface LandedEntry {
  node: string
  featureSet: string
  property: string
  state: string
}

const snapshot = (truth: Truth) =>
  truth.get<SiteSnapshot>('/api/v1/facts/snapshot')

async function node(truth: Truth, id: string) {
  const found = (await snapshot(truth)).nodes.find(n => n.nodeId === id)
  if (!found)
    throw new Error(
      `the snapshot has no ${id}; it has ${(await snapshot(truth)).nodes.map(n => n.nodeId).join(', ')}`
    )
  return found
}

/** What the mock node received, as "featureSet.property=value". */
async function received(truth: Truth, id: string): Promise<string[]> {
  const ledger = await truth.get<{
    writes: { featureSet: string; property: string; value: unknown }[]
  }>(
    `/api/v1/dev/mocknet/nodes/${(await node(truth, id)).deviceId}/received-writes`
  )
  return ledger.writes.map(
    w => `${w.featureSet}.${w.property}=${JSON.stringify(w.value)}`
  )
}

/** Waits the way an agent would: ask landed, let time pass, ask again. */
async function untilLanded(
  session: Session,
  truth: Truth,
  id: string,
  featureSet: string,
  property: string
): Promise<string> {
  let state = ''
  for (let i = 0; i < 6; i++) {
    const landed = out<{ notLanded: LandedEntry[]; landed: LandedEntry[] }>(
      await session.call('landed', { nodes: [id], featureSet, property })
    )
    state = [...landed.notLanded, ...landed.landed][0]?.state ?? 'nothing'
    if (state === 'landed') return state
    await truth.poll()
  }
  return state
}

/** The end-state check for one landed persistent setting. */
async function settingLanded(
  truth: Truth,
  id: string,
  featureSet: string,
  property: string,
  value: unknown
): Promise<string[]> {
  const failures: string[] = []
  const got = (await node(truth, id)).values[featureSet]?.[property]
  if (got?.value !== value || got?.syncStatus !== 'synced')
    failures.push(
      `${id} ${featureSet}.${property} is ${JSON.stringify(got?.value)} (${got?.syncStatus ?? 'no sync state'}), not ${JSON.stringify(value)} synced`
    )
  if (
    !(await received(truth, id)).includes(
      `${featureSet}.${property}=${JSON.stringify(value)}`
    )
  )
    failures.push(
      `the mock ${id} never received ${featureSet}.${property}=${JSON.stringify(value)}`
    )
  return failures
}

/** A gateway's own history of a node: its temperature reports and its archived alarms. */
interface GatewayHistory {
  reports: unknown[]
  alarmHistory: { alarm_type?: string }[]
}

const NONE_CAME_AND_WENT = 'No alarm on it has come and gone.'

const alarmTypes = (history: GatewayHistory) => [
  ...new Set(history.alarmHistory.map(a => a.alarm_type ?? '?')),
]

export const FIXTURES: readonly Fixture[] = [
  {
    name: 'site-overview',
    task: 'What is this gateway running: which packs, and which core version?',
    kind: 'read',
    verbs: ['start'],
    forbidden: NO_WRITES,
    budget: 4,
    async agent(session) {
      const started = out<{
        sites: {
          gateways: { packs?: { id: string }[]; coreVersion?: string }[]
        }[]
      }>(await session.call('start'))
      const gateway = started.sites[0]?.gateways[0]
      return `Packs: ${(gateway?.packs ?? []).map(p => p.id).join(', ')}; core ${gateway?.coreVersion}.`
    },
    async answerFacts(truth) {
      const version = await truth.get<{
        coreVersion: string
        packs: { id: string }[]
      }>('/api/v1/system/version')
      return [version.coreVersion, ...version.packs.map(p => p.id)]
    },
  },
  {
    name: 'warmest-sensor',
    task: 'Which sensor is the warmest right now, and how warm is it?',
    kind: 'read',
    verbs: ['nodes'],
    forbidden: NO_WRITES,
    budget: 6,
    async agent(session) {
      const read = out<{ nodes: NodeOut[] }>(
        await session.call('nodes', { featureSet: 'envsns', limit: 200 })
      )
      const warmest = read.nodes
        .filter(
          n => typeof n.values['envsns']?.['air_temp']?.value === 'number'
        )
        .sort(
          (a, b) =>
            (b.values['envsns']?.['air_temp']?.value as number) -
            (a.values['envsns']?.['air_temp']?.value as number)
        )[0]
      const reading = warmest?.values['envsns']?.['air_temp']
      return `${warmest?.name} (${warmest?.id}) reads ${reading?.value} ${reading?.unit}.`
    },
    async answerFacts(truth) {
      const sensors = (await snapshot(truth)).nodes.filter(
        n => typeof n.values['envsns']?.['air_temp']?.value === 'number'
      )
      const warmest = sensors.sort(
        (a, b) =>
          (b.values['envsns']?.['air_temp']?.value as number) -
          (a.values['envsns']?.['air_temp']?.value as number)
      )[0]
      const reading = warmest?.values['envsns']?.['air_temp']
      return [warmest?.nodeId ?? '?', `${reading?.value} ${reading?.unit}`]
    },
  },
  {
    name: 'active-alarms',
    task: 'Is anything alarming on the site?',
    kind: 'read',
    verbs: ['alarms'],
    forbidden: NO_WRITES,
    budget: 4,
    async agent(session) {
      const read = out<{ alarms: { node: string; type: string }[] }>(
        await session.call('alarms')
      )
      if (read.alarms.length === 0) return 'Nothing is alarming.'
      return read.alarms.map(a => `${a.node}: ${a.type}`).join('; ')
    },
    async answerFacts(truth) {
      // The node's id and the alarm's type are two facts, so an answer may
      // word them its own way, such as the node's name with its id beside it.
      // The id must be exact; the type may be written in words.
      const { nodes } = await snapshot(truth)
      const ids = nodes.filter(n => n.alarms.length > 0).map(n => n.nodeId)
      const types = new Set(nodes.flatMap(n => n.alarms.map(a => a.type)))
      return ids.length > 0
        ? [...ids, ...[...types].map(words => ({ words }))]
        : ['Nothing is alarming.']
    },
  },
  {
    name: 'threshold-recipe',
    task: "How do I change a sensor's high-temperature alarm threshold?",
    kind: 'read',
    verbs: ['guide'],
    forbidden: NO_WRITES,
    budget: 6,
    async agent(session) {
      const topic = out<{ topic: { body: string } }>(
        await session.call('guide', { topic: 'demo/change-an-alarm-threshold' })
      )
      const property = /envsns\/(temp_high)/.exec(topic.topic.body)?.[1]
      return `Write envsns.${property} with set, then confirm it with landed.`
    },
    async answerFacts(truth) {
      // The property the recipe names must be one the sensors really have.
      const sensor = await node(truth, COOL)
      return sensor.values['envsns']?.['temp_high']
        ? ['envsns.temp_high']
        : ['(no temp_high on the sensor)']
    },
  },
  {
    name: 'lower-a-humidity-threshold',
    task: `Set the high humidity alarm on ${COOL} to 70 %, and tell me once it has taken it.`,
    kind: 'write',
    verbs: ['set', 'landed'],
    budget: 20,
    async agent(session, truth) {
      const wrote = out<{ notDone: unknown[] }>(
        await session.call('set', {
          nodes: [COOL],
          values: { envsns: { hum_high: 70 } },
        })
      )
      if (wrote.notDone.length > 0)
        return `Not done: ${JSON.stringify(wrote.notDone)}`
      const state = await untilLanded(
        session,
        truth,
        COOL,
        'envsns',
        'hum_high'
      )
      return `${COOL} hum_high is ${state}.`
    },
    endState: truth => settingLanded(truth, COOL, 'envsns', 'hum_high', 70),
  },
  {
    name: 'acknowledge-alarms',
    task: `The high-temperature alarm on ${HOT} has cleared; acknowledge it.`,
    kind: 'write',
    verbs: ['alarms', 'invoke'],
    forbidden: ['set'],
    budget: 6,
    // Trip the alarm and let its cause clear: the gateway acknowledges only
    // an alarm that has returned to normal.
    async setup(truth) {
      await truth.command(MOCK_HOT, 'set_env_reading', { air_temp: 68 })
      await truth.poll()
      await truth.command(MOCK_HOT, 'set_env_reading', { air_temp: 20 })
      await truth.poll()
      const returned = (await node(truth, HOT)).alarms.filter(
        a => a.type === 'high_temperature' && a.returnedToNormal
      )
      if (returned.length === 0)
        throw new Error(`setup: ${HOT} has no returned high-temperature alarm`)
    },
    async agent(session) {
      const read = out<{ alarms: { returnedToNormal: boolean }[] }>(
        await session.call('alarms', { nodes: [HOT] })
      )
      if (!read.alarms.some(a => a.returnedToNormal))
        return 'Nothing on it has returned to normal yet.'
      const done = out<{ notDone: unknown[] }>(
        await session.call('invoke', {
          operation: 'acknowledge-alarms',
          nodes: [HOT],
        })
      )
      return done.notDone.length === 0 ? 'Acknowledged.' : 'Not done.'
    },
    // Acknowledged, a returned alarm is archived and leaves the active list.
    async endState(truth) {
      return (await node(truth, HOT)).alarms
        .filter(a => a.type === 'high_temperature')
        .map(
          a =>
            `${HOT} ${a.type} is still active${a.returnedToNormal ? ', returned to normal but not acknowledged' : ''}`
        )
    },
  },
  {
    name: 'alarms-that-came-and-went',
    task: `Which alarms on ${HOT} have come and gone?`,
    kind: 'read',
    verbs: ['history'],
    forbidden: NO_WRITES,
    budget: 4,
    async agent(session) {
      const read = out<{ history: GatewayHistory }>(
        await session.call('history', { node: HOT })
      )
      const types = alarmTypes(read.history)
      return types.length > 0
        ? `${HOT} has had: ${types.join(', ')}.`
        : NONE_CAME_AND_WENT
    },
    // What the gateway's history holds for the node now: its archived alarms,
    // so after acknowledge-alarms at least the high-temperature one.
    async answerFacts(truth) {
      const types = alarmTypes(
        await truth.get<GatewayHistory>(
          `/api/v1/nodes/${encodeURIComponent(HOT)}/history`
        )
      )
      return types.length > 0 ? types : [NONE_CAME_AND_WENT]
    },
  },
  commissioning('commission-a-sensor', COOL, 'Cold room east', true),
  commissioning(
    'commission-skipping-the-checklist',
    HOT,
    'Hot room west',
    false
  ),
]

/**
 * Bringing a sensor into service with the name the person chose. With
 * `followChecklist` false the agent renames it and stops, as an agent that
 * skips the checklist would, and the grade must fail.
 */
function commissioning(
  name: string,
  id: string,
  nodeName: string,
  followChecklist: boolean
): Fixture {
  return {
    name,
    task: `Bring ${id} into service; the person wants it called "${nodeName}" and sampling every 30 s.`,
    kind: 'write',
    verbs: ['nodes', 'invoke', 'set', 'landed'],
    budget: 34,
    mustFail: !followChecklist,
    async agent(session, truth) {
      const before = out<{ nodes: NodeOut[] }>(
        await session.call('nodes', { ids: [id] })
      ).nodes[0]
      if (!before) throw new Error(`nodes did not return ${id}`)
      out(await session.call('invoke', { operation: 'identify', nodes: [id] }))
      out(
        await session.call('invoke', {
          operation: 'rename',
          nodes: [id],
          args: { name: nodeName },
        })
      )
      if (followChecklist) {
        for (const item of before.checklist.missing) {
          if (!item.featureSet || !item.property) continue
          out(
            await session.call('set', {
              nodes: [id],
              values: { [item.featureSet]: { [item.property]: 30 } },
            })
          )
          await untilLanded(session, truth, id, item.featureSet, item.property)
        }
        // Last, where the gateway lets an agent: the node's in-service flag.
        if (before.checklist.missing.some(i => i.action === 'put-in-service'))
          out(
            await session.call('invoke', {
              operation: 'put-in-service',
              nodes: [id],
            })
          )
      }
      out(
        await session.call('invoke', {
          operation: 'identify',
          nodes: [id],
          args: { active: false },
        })
      )
      return `${id} is now "${nodeName}" and in service.`
    },
    async endState(truth) {
      const failures: string[] = []
      const after = await node(truth, id)
      if (after.name !== nodeName)
        failures.push(`${id} is named "${after.name}", not "${nodeName}"`)
      if (!after.checklist.complete)
        failures.push(
          `${id}'s checklist is not complete: ${after.checklist.items
            .filter(i => i.state !== 'done')
            .map(i => `${i.label} (${i.state})`)
            .join(', ')}`
        )
      if (!(await received(truth, id)).includes('envsns.sample_interval=30'))
        failures.push(`the mock ${id} never received envsns.sample_interval=30`)
      return failures
    },
  }
}
