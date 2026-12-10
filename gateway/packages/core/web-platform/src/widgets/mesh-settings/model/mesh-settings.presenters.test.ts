// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import { describe, expect, test } from 'vitest'
import type {
  MeshConfig,
  ProtocolOption,
} from '../../../shared/api/generated/types.gen'
import {
  domainOptions,
  formatPanId,
  newNetworkChanges,
  NODE_DEFAULT_WISUN_NAME,
  parseChannels,
  parsePanId,
  toMeshCardViewModel,
  toApplyConfirmation,
  toDefaultNetworkForm,
  toTxPowerShown,
  toMeshConfigUpdate,
  toMeshNetworkForm,
  toRadioFirmwareNotice,
  txPowerGuide,
  nodeFirmwareMismatches,
  validateMeshNetworkForm,
  validateMeshTuningForm,
  WISUN_SIZE_OPTIONS,
  wisunSizeOptions,
} from './mesh-settings.presenters'

describe('wisunSizeOptions', () => {
  test('offers the usual sizes when the saved one is among them', () => {
    expect(wisunSizeOptions('MEDIUM')).toBe(WISUN_SIZE_OPTIONS)
    expect(wisunSizeOptions(undefined)).toBe(WISUN_SIZE_OPTIONS)
  })

  test('shows a saved size wsbrd runs but the card does not offer, without offering it', () => {
    // The Wi-SUN card reads XLARGE from wsbrd.conf; the mesh card must not show a blank.
    const options = wisunSizeOptions('XLARGE')
    expect(options[0]).toEqual({
      value: 'XLARGE',
      label: 'XLARGE (current, not offered)',
      disabled: true,
    })
    expect(options.slice(1)).toEqual(WISUN_SIZE_OPTIONS)
  })
})

/** The options a gateway serves for its core protocols (`protocolOptions`). */
const WISUN_OPTION: ProtocolOption = {
  id: 'wisun',
  label: 'Wi-SUN',
  mesh: true,
  txPower: { least: -10, default: 20, most: 16.9 },
  nodeWisunPhy: { domain: 'NA', chanPlanId: 1, phyModeId: 3, size: 'MEDIUM' },
}
const THREAD_OPTION: ProtocolOption = {
  id: 'thread',
  label: 'Thread',
  mesh: true,
  txPower: { least: -20, default: 10, most: 10 },
  nodeWisunPhy: null,
}

const TUNING = {
  pollingInterval: 5,
  advertisementInterval: 10,
  offlineTimeout: 30,
  rpcTimeout: 10,
  maxFailedPolls: 3,
}

function wisunMesh(overrides: Partial<MeshConfig> = {}): MeshConfig {
  return {
    radio: 'subghz',
    protocols: ['wisun'],
    protocolOptions: [WISUN_OPTION],
    protocol: 'wisun',
    configurable: true,
    wisun: {
      networkName: 'Lab-Net-1',
      domain: 'NA',
      size: 'MEDIUM',
      chanPlanId: 1,
      phyModeId: 3,
      txPower: null,
      enableLfn: true,
    },
    thread: null,
    antenna: null,
    tuning: TUNING,
    firmware: null,
    ...overrides,
  }
}

function threadMesh(overrides: Partial<MeshConfig> = {}): MeshConfig {
  return {
    radio: '2p4ghz',
    protocols: ['thread'],
    protocolOptions: [THREAD_OPTION],
    protocol: 'thread',
    configurable: true,
    wisun: null,
    thread: {
      networkName: 'Lab-Net-1',
      channels: [15, 20, 25],
      panId: 0x1234,
      networkKeySet: false,
      txPower: null,
    },
    antenna: 'internal',
    tuning: TUNING,
    firmware: null,
    ...overrides,
  }
}

describe('toMeshCardViewModel', () => {
  test('a running mesh is named by its protocol, beside its radio', () => {
    const vm = toMeshCardViewModel(wisunMesh())
    expect(vm.title).toBe('Wi-SUN')
    expect(vm.radioLabel).toBe('Sub-GHz radio')
    expect(vm.protocolOptions).toEqual([
      { value: 'wisun', label: 'Wi-SUN', mesh: true },
    ])
    expect(vm.hasTuning).toBe(true)
  })

  test('a radio that is off is named by its radio', () => {
    const vm = toMeshCardViewModel(threadMesh({ protocol: 'off' }))
    expect(vm.title).toBe('2.4 GHz radio')
    expect(vm.runningLabel).toBe('Off')
  })
})

describe('TX power', () => {
  const wisun = txPowerGuide(wisunMesh(), 'wisun')
  const thread = txPowerGuide(threadMesh(), 'thread')

  test('is the guide the gateway serves for the protocol', () => {
    expect(wisun).toEqual({ least: -10, default: 20, most: 16.9 })
    expect(thread).toEqual({ least: -20, default: 10, most: 10 })
  })

  test('an empty Wi-SUN power shows the 16.9 delivered, at the most', () => {
    expect(toTxPowerShown(wisun, '')).toEqual({
      placeholder: '16.9 (default)',
      tag: 'MAX',
    })
  })

  test('a power between the limits carries no tag', () => {
    expect(toTxPowerShown(wisun, 8).tag).toBeNull()
    expect(toTxPowerShown(thread, 5).tag).toBeNull()
  })

  test('a power at either limit is tagged', () => {
    const mesh = wisunMesh()
    expect(toTxPowerShown(wisun, 17).tag).toBe('MAX')
    expect(
      validateMeshNetworkForm(
        {
          ...toMeshNetworkForm(mesh),
          wisun: { ...toMeshNetworkForm(mesh).wisun, txPower: 20 },
        },
        mesh
      )
    ).toHaveProperty(['wisun.txPower'], 'Must be between -10 and 17 dBm')
    expect(toTxPowerShown(wisun, -10).tag).toBe('MIN')
    expect(toTxPowerShown(thread, '')).toEqual({
      placeholder: '10 (default)',
      tag: 'MAX',
    })
  })

  test('a protocol the gateway names no guide for takes the radio’s own, unchecked but whole', () => {
    const mesh = wisunMesh({
      protocolOptions: [{ ...WISUN_OPTION, txPower: null }],
    })
    expect(toTxPowerShown(txPowerGuide(mesh, 'wisun'), '')).toEqual({
      placeholder: "The radio's own",
      tag: null,
    })
    const form = toMeshNetworkForm({
      ...mesh,
      wisun: { ...mesh.wisun!, txPower: 20 },
    })
    expect(form.wisun.txPower).toBe(20)
    expect(validateMeshNetworkForm(form, mesh)).toEqual({})
    expect(
      validateMeshNetworkForm(
        { ...form, wisun: { ...form.wisun, txPower: 1.5 } },
        mesh
      )
    ).toEqual({ 'wisun.txPower': 'Whole dBm only' })
  })
})

describe("a saved power above the radio's most", () => {
  test('is held to it in the form', () => {
    const mesh = wisunMesh()
    const form = toMeshNetworkForm({
      ...mesh,
      wisun: { ...mesh.wisun!, txPower: 20 },
    })
    expect(form.wisun.txPower).toBe(17)
  })
})

describe('the node firmware’s Wi-SUN PHY', () => {
  test('is the one the gateway serves, and a form that differs names each setting', () => {
    const mesh = wisunMesh()
    const form = toMeshNetworkForm(mesh)
    expect(nodeFirmwareMismatches(mesh, form)).toEqual([])
    const other = {
      ...form,
      wisun: { ...form.wisun, domain: 'EU', phyModeId: 5 },
    }
    expect(nodeFirmwareMismatches(mesh, other)).toEqual([
      'regulatory domain',
      'PHY mode ID',
    ])
    expect(toDefaultNetworkForm(other, mesh).wisun).toMatchObject({
      domain: 'NA',
      phyModeId: 3,
      chanPlanId: 1,
      size: 'MEDIUM',
    })
  })

  test('is not judged when the gateway does not report it', () => {
    const mesh = wisunMesh({
      protocolOptions: [{ ...WISUN_OPTION, nodeWisunPhy: null }],
    })
    const form = toMeshNetworkForm(mesh)
    const other = { ...form, wisun: { ...form.wisun, domain: 'EU' } }
    expect(nodeFirmwareMismatches(mesh, other)).toEqual([])
    expect(toDefaultNetworkForm(other, mesh).wisun.domain).toBe('EU')
  })
})

describe('the Wi-SUN network name', () => {
  test('a radio with no Wi-SUN network yet offers the nodes’ default', () => {
    const mesh = wisunMesh({ protocol: 'off', wisun: null })
    const form = toMeshNetworkForm(mesh)
    expect(form.wisun.networkName).toBe(NODE_DEFAULT_WISUN_NAME)
    expect(NODE_DEFAULT_WISUN_NAME).toBe('NodeScale')
    form.enabled = true
    expect(validateMeshNetworkForm(form, mesh)).toEqual({})
    expect(toMeshConfigUpdate(form).wisun?.networkName).toBe('NodeScale')
    expect(newNetworkChanges(mesh, form)).toEqual([])
  })

  test('an app whose nodes name another default offers that one', () => {
    const mesh = wisunMesh({ protocol: 'off', wisun: null })
    const form = toMeshNetworkForm(mesh, null, 'Lab-Net-1')
    expect(form.wisun.networkName).toBe('Lab-Net-1')
    expect(toMeshNetworkForm(mesh, 'Setup-Net', 'Lab-Net-1').wisun.networkName).toBe(
      'Setup-Net'
    )
  })

  test('a saved name is kept', () => {
    const mesh = wisunMesh()
    const form = toMeshNetworkForm({
      ...mesh,
      wisun: { ...mesh.wisun!, networkName: 'Plant-East' },
    })
    expect(form.wisun.networkName).toBe('Plant-East')
  })
})

describe('domainOptions', () => {
  test('offers NA and EU, and keeps a saved domain that is neither', () => {
    expect(domainOptions('NA')).toEqual(['NA', 'EU'])
    expect(domainOptions('JP')).toEqual(['NA', 'EU', 'JP'])
  })
})

describe('toApplyConfirmation', () => {
  test('a change on a running Wi-SUN mesh restarts its border router', () => {
    const mesh = wisunMesh()
    const form = toMeshNetworkForm(mesh)
    form.wisun.txPower = 10
    const ask = toApplyConfirmation(mesh, form)
    expect(ask.title).toBe('Apply and restart the Wi-SUN border router?')
    expect(ask.lines.join(' ')).toMatch(/Every Wi-SUN node re-authenticates/)
    expect(ask.confirmNewNetwork).toBe(false)
  })

  test('a rename asks to form a new network, and sends it confirmed', () => {
    const mesh = wisunMesh()
    const form = toMeshNetworkForm(mesh)
    form.wisun.networkName = 'Lab-Net-2'
    const ask = toApplyConfirmation(mesh, form)
    expect(ask.title).toBe('Form a new network?')
    expect(ask.color).toBe('yellow')
    expect(ask.confirmNewNetwork).toBe(true)
  })

  test('starting a mesh says the gateway restarts', () => {
    const mesh = threadMesh({ protocol: 'off' })
    const form = toMeshNetworkForm(mesh)
    form.enabled = true
    expect(toApplyConfirmation(mesh, form).lines.join(' ')).toMatch(
      /The gateway restarts/
    )
  })

  test('a radio that stays off restarts nothing', () => {
    const mesh = threadMesh({ protocol: 'off' })
    const form = toMeshNetworkForm(mesh)
    form.antenna = 'external'
    const ask = toApplyConfirmation(mesh, form)
    expect(ask.title).toBe('Save the network settings?')
    expect(ask.lines.join(' ')).toMatch(/nothing restarts/)
  })
})

describe('toMeshNetworkForm', () => {
  test('a radio with no network yet starts on the defaults', () => {
    const form = toMeshNetworkForm(
      threadMesh({ protocol: 'off', thread: null })
    )
    expect(form.enabled).toBe(false)
    expect(form.protocol).toBe('thread')
    expect(form.thread.channels).toBe('15, 20, 25')
    expect(form.thread.panId).toBe('')
  })

  test('a PAN ID shows as hex', () => {
    expect(toMeshNetworkForm(threadMesh()).thread.panId).toBe('0x1234')
    expect(formatPanId(0xbeef)).toBe('0xbeef')
  })
})

describe('parsing', () => {
  test('channels', () => {
    expect(parseChannels('15, 20 25')).toEqual([15, 20, 25])
    expect(parseChannels('')).toBeUndefined()
    expect(parseChannels('10')).toBeUndefined()
    expect(parseChannels('15 15')).toBeUndefined()
  })

  test('PAN ID', () => {
    expect(parsePanId('')).toBeNull()
    expect(parsePanId('0x1234')).toBe(0x1234)
    expect(parsePanId('beef')).toBe(0xbeef)
    expect(parsePanId('0xffff')).toBeUndefined()
    expect(parsePanId('nope')).toBeUndefined()
  })
})

describe('toMeshConfigUpdate', () => {
  test('a running Wi-SUN radio sends its settings', () => {
    const body = toMeshConfigUpdate(toMeshNetworkForm(wisunMesh()))
    expect(body).toEqual({
      protocol: 'wisun',
      wisun: {
        networkName: 'Lab-Net-1',
        domain: 'NA',
        size: 'MEDIUM',
        chanPlanId: 1,
        phyModeId: 3,
        txPower: null,
        enableLfn: true,
      },
    })
  })

  test('turning a radio off keeps its settings for when it is turned on', () => {
    const form = { ...toMeshNetworkForm(threadMesh()), enabled: false }
    const body = toMeshConfigUpdate(form)
    expect(body.protocol).toBe('off')
    expect(body.thread?.networkName).toBe('Lab-Net-1')
  })

  test('a radio with no network turned off sends no network settings', () => {
    const form = toMeshNetworkForm(
      threadMesh({ protocol: 'off', thread: null })
    )
    expect(toMeshConfigUpdate(form)).toEqual({
      protocol: 'off',
      antenna: 'internal',
    })
  })

  test('the antenna travels whatever the radio runs, and only where it has a switch', () => {
    const off = toMeshNetworkForm(
      threadMesh({ protocol: 'off', thread: null, antenna: 'external' })
    )
    expect(off.antenna).toBe('external')
    expect(toMeshConfigUpdate(off).antenna).toBe('external')
    const changed = {
      ...toMeshNetworkForm(threadMesh()),
      antenna: 'external' as const,
    }
    expect(toMeshConfigUpdate(changed)).toEqual(
      expect.objectContaining({ protocol: 'thread', antenna: 'external' })
    )
    const wisun = toMeshNetworkForm(wisunMesh())
    expect(wisun.antenna).toBeNull()
    expect(toMeshConfigUpdate(wisun)).not.toHaveProperty('antenna')
  })

  test('the network key: left out to keep, set when typed, empty for the default', () => {
    const base = toMeshNetworkForm(threadMesh())
    expect(toMeshConfigUpdate(base).thread).not.toHaveProperty('networkKey')
    const typed = {
      ...base,
      thread: {
        ...base.thread,
        networkKey: 'FFEEDDCCBBAA99887766554433221100',
      },
    }
    expect(toMeshConfigUpdate(typed).thread?.networkKey).toBe(
      'ffeeddccbbaa99887766554433221100'
    )
    const reset = { ...base, thread: { ...base.thread, useDefaultKey: true } }
    expect(toMeshConfigUpdate(reset).thread?.networkKey).toBe('')
  })

  test('a confirmed new network says so', () => {
    const body = toMeshConfigUpdate(toMeshNetworkForm(wisunMesh()), true)
    expect(body.confirmNewNetwork).toBe(true)
  })
})

describe('newNetworkChanges', () => {
  test('names what forms a new network', () => {
    const mesh = threadMesh({
      thread: { ...threadMesh().thread!, networkKeySet: true },
    })
    const form = toMeshNetworkForm(mesh)
    expect(newNetworkChanges(mesh, form)).toEqual([])
    const changed = {
      ...form,
      thread: {
        ...form.thread,
        networkName: 'Other',
        panId: '',
        useDefaultKey: true,
      },
    }
    expect(newNetworkChanges(mesh, changed)).toEqual([
      'network name',
      'network key',
      'PAN ID',
    ])
  })
})

describe('validation', () => {
  test('a running radio needs a valid network', () => {
    const form = toMeshNetworkForm(wisunMesh())
    expect(validateMeshNetworkForm(form, wisunMesh())).toEqual({})
    const bad = {
      ...form,
      wisun: {
        ...form.wisun,
        networkName: 'back\\slash',
        domain: 'N',
        chanPlanId: 300 as const,
      },
    }
    expect(
      Object.keys(validateMeshNetworkForm(bad, wisunMesh())).sort()
    ).toEqual(['wisun.chanPlanId', 'wisun.domain', 'wisun.networkName'])
  })

  test.each(['my site', 'node#1', 'UNCONFIGURED'])(
    'a Wi-SUN name the nodes cannot take is refused: %s',
    networkName => {
      const form = toMeshNetworkForm(wisunMesh())
      const bad = { ...form, wisun: { ...form.wisun, networkName } }
      expect(Object.keys(validateMeshNetworkForm(bad, wisunMesh()))).toEqual([
        'wisun.networkName',
      ])
    }
  )

  test('a radio that is off may name no network', () => {
    const form = toMeshNetworkForm(
      threadMesh({ protocol: 'off', thread: null })
    )
    expect(validateMeshNetworkForm(form, threadMesh())).toEqual({})
  })

  test('Thread names are at most 16 characters, keys are 32 hex digits', () => {
    const form = toMeshNetworkForm(threadMesh())
    const bad = {
      ...form,
      thread: {
        ...form.thread,
        networkName: 'x'.repeat(17),
        networkKey: 'abc',
      },
    }
    expect(
      Object.keys(validateMeshNetworkForm(bad, threadMesh())).sort()
    ).toEqual(['thread.networkKey', 'thread.networkName'])
  })

  test('tuning bounds', () => {
    expect(validateMeshTuningForm(TUNING)).toEqual({})
    expect(
      validateMeshTuningForm({ ...TUNING, pollingInterval: 0, rpcTimeout: '' })
    ).toEqual({
      pollingInterval: 'Must be between 1 and 120',
      rpcTimeout: 'Must be between 4 and 30',
    })
  })
})

describe('a protocol with no platform mesh', () => {
  // A made-up protocol a module could add to the 2.4 GHz radio.
  const acme = (protocol: string) =>
    threadMesh({
      protocols: ['thread', 'acme'],
      protocolOptions: [
        THREAD_OPTION,
        {
          id: 'acme',
          label: 'Acme',
          mesh: false,
          txPower: null,
          nodeWisunPhy: null,
        },
      ],
      protocol,
    })

  test('is offered and named by the label the gateway sends', () => {
    const vm = toMeshCardViewModel(acme('acme'))
    expect(vm.protocolOptions.map(o => o.label)).toEqual(['Thread', 'Acme'])
    expect(vm.title).toBe('Acme')
    expect(vm.runningLabel).toBe('Acme')
    expect(vm.hasTuning).toBe(false)
  })

  test('sends the protocol and no network settings, and has none to check', () => {
    const form = { ...toMeshNetworkForm(acme('acme')) }
    expect(form.protocol).toBe('acme')
    expect(validateMeshNetworkForm(form, acme('acme'))).toEqual({})
    expect(toMeshConfigUpdate(form)).toEqual({
      protocol: 'acme',
      antenna: 'internal',
    })
  })

  test('switching to it says the radio runs it, not that a mesh starts', () => {
    const form = { ...toMeshNetworkForm(acme('thread')), protocol: 'acme' }
    const ask = toApplyConfirmation(acme('thread'), form)
    expect(ask.lines[0]).toBe('The radio starts running Acme.')
    expect(ask.title).toBe('Apply and restart the Acme service?')
  })
})

describe('toRadioFirmwareNotice', () => {
  const at = '2026-11-07T14:00:00Z' as never
  test('nothing where the host flashes nothing', () => {
    expect(toRadioFirmwareNotice(null)).toBeNull()
  })
  test('a quiet line when the radio runs its image', () => {
    expect(
      toRadioFirmwareNotice({
        image: 'wp2_mg24_ncp_zb.gbl',
        state: 'ok',
        error: null,
        at,
      })
    ).toEqual({ tone: 'quiet', text: 'Radio firmware: wp2_mg24_ncp_zb.gbl' })
  })
  test('a notice while the host flashes it', () => {
    const notice = toRadioFirmwareNotice({
      image: 'wp2_mg24_rcp_ot.gbl',
      state: 'flashing',
      error: null,
      at,
    })
    expect(notice?.tone).toBe('info')
    expect(notice?.text).toContain('being flashed with wp2_mg24_rcp_ot.gbl')
  })
  test('an error naming why when two flashes failed', () => {
    const notice = toRadioFirmwareNotice({
      image: 'wp2_mg24_rcp_ot.gbl',
      state: 'failed',
      error: 'no bootloader menu from the coprocessor on /dev/ttyAMA0',
      at,
    })
    expect(notice?.tone).toBe('error')
    expect(notice?.text).toBe(
      'The radio could not be flashed with wp2_mg24_rcp_ot.gbl: no bootloader menu from the coprocessor on /dev/ttyAMA0. It is off. Restarting the gateway tries the flash again.'
    )
  })
})

describe('a radio set up at gateway setup', () => {
  test("shows the border router's name where its settings hold none", () => {
    const mesh = wisunMesh()
    const unnamed = { ...mesh, wisun: { ...mesh.wisun!, networkName: '' } }
    expect(toMeshNetworkForm(unnamed, 'Lab-Net-1').wisun.networkName).toBe(
      'Lab-Net-1'
    )
    expect(toMeshNetworkForm(unnamed).wisun.networkName).toBe('')
  })

  test('keeps a name its settings hold', () => {
    const mesh = wisunMesh()
    expect(toMeshNetworkForm(mesh, 'Lab-Net-1').wisun.networkName).toBe(
      mesh.wisun!.networkName
    )
  })
})
