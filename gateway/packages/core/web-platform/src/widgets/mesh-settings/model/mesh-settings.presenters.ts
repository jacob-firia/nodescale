// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * Mesh settings presenters: one card per radio.
 *
 * A gateway runs a mesh per radio. Each radio has its protocol and that
 * protocol's network settings, and its antenna where it has a switch (all
 * written to the radio's file and applied by restarting its radio service),
 * and its own tuning (applied at once). The
 * card's form state and the request it sends are built here, so the rules a
 * save follows are testable without rendering.
 *
 * The protocols a radio can run are the gateway's (`protocolOptions`). The
 * network settings and TX power below are the core protocols', Wi-SUN's and
 * Thread's; a protocol with no platform mesh has none, and its card offers
 * only the protocol select (and the antenna, which is the radio's).
 */

import {
  isMeshTechnologyProtocol,
  meshLabel,
  type MeshProtocol,
  type ProtocolOption,
} from '../../../shared/lib/mesh-protocol'
import type {
  MeshConfig,
  MeshConfigUpdate,
  NodeWisunPhy,
  ThreadSettingsUpdate,
  TxPowerGuide,
  WisunSettingsUpdate,
} from '../../../shared/api/generated/types.gen'

/** Every size wsbrd runs (CERT, SMALL, MEDIUM, LARGE, XLARGE, AUTO), as the gateway reports it. */
export type WisunSize = NonNullable<MeshConfig['wisun']>['size']

export type Antenna = NonNullable<MeshConfig['antenna']>

export const ANTENNA_OPTIONS: ReadonlyArray<{
  readonly value: Antenna
  readonly label: string
}> = [
  { value: 'internal', label: 'Internal (on-board)' },
  { value: 'external', label: 'External (U.FL)' },
]

/**
 * The TX power `protocol` takes on this radio, as the gateway reports it
 * (`protocolOptions[].txPower`): the least a setting may ask for, what the
 * radio asks for with none set, and the most its part delivers. Null when the
 * gateway does not know it.
 */
export function txPowerGuide(
  mesh: MeshConfig,
  protocol: MeshProtocol
): TxPowerGuide | null {
  return mesh.protocolOptions.find(o => o.id === protocol)?.txPower ?? null
}

/**
 * The TX power a radio may be set to here, dBm: from the least its protocol
 * takes to the most its part delivers, whole dBm. The gateway accepts up to
 * 20, but a radio cannot read back what it delivers (wsbrd reports no power;
 * ot-ctl does, held to its part's most), so a request above the part's most
 * is refused here rather than shown as if in force. Null when the gateway
 * reports no guide.
 */
export function txPowerRange(
  guide: TxPowerGuide | null
): { readonly min: number; readonly max: number } | null {
  if (guide === null) return null
  return { min: guide.least, max: Math.ceil(guide.most) }
}

/** A saved power held to what the radio delivers; empty stays empty. */
function heldTxPower(
  guide: TxPowerGuide | null,
  saved: number | null | undefined
): number | '' {
  if (saved == null) return ''
  const range = txPowerRange(guide)
  return range === null ? saved : Math.min(saved, range.max)
}

/**
 * What the TX power input shows: the power in force while it is empty (as its
 * placeholder), and MAX or MIN when the power asked is at a limit (MAX: at or
 * above the most the radio delivers). With no guide from the gateway, the
 * placeholder says the radio uses its own, and no limit is tagged.
 */
export function toTxPowerShown(
  guide: TxPowerGuide | null,
  value: number | ''
): { readonly placeholder: string; readonly tag: 'MAX' | 'MIN' | null } {
  if (guide === null) {
    return { placeholder: "The radio's own", tag: null }
  }
  const asked = value === '' ? guide.default : value
  const tag = asked >= guide.most ? 'MAX' : asked <= guide.least ? 'MIN' : null
  return {
    placeholder: `${Math.min(guide.default, guide.most)} (default)`,
    tag,
  }
}

/** The regulatory domains offered, and the saved one when it is another. */
export function domainOptions(saved: string): string[] {
  const offered = ['NA', 'EU']
  return saved === '' || offered.includes(saved) ? offered : [...offered, saved]
}

/** The network sizes, with the node counts wsbrd tunes each for. */
export const WISUN_SIZE_OPTIONS: ReadonlyArray<{
  readonly value: WisunSize
  readonly label: string
}> = [
  { value: 'AUTO', label: 'AUTO (adapts to the nodes that join)' },
  { value: 'SMALL', label: 'SMALL (fewer than 100 nodes)' },
  { value: 'MEDIUM', label: 'MEDIUM (100 to 1000 nodes)' },
  { value: 'LARGE', label: 'LARGE (more than 1000 nodes)' },
]

/**
 * The size picker's options: the offered sizes, and the saved size when it is
 * one the card does not offer (wsbrd also runs CERT and XLARGE), shown as the
 * current value but not offered again, as the Wi-SUN card does. Without it the
 * picker would show a blank for a radio that runs XLARGE.
 */
export function wisunSizeOptions(
  saved: WisunSize | null | undefined
): ReadonlyArray<{
  readonly value: WisunSize
  readonly label: string
  readonly disabled?: boolean
}> {
  if (!saved || WISUN_SIZE_OPTIONS.some(o => o.value === saved)) {
    return WISUN_SIZE_OPTIONS
  }
  return [
    { value: saved, label: `${saved} (current, not offered)`, disabled: true },
    ...WISUN_SIZE_OPTIONS,
  ]
}

/** The problem type of a change that forms a new network, sent unconfirmed. */
export const NEW_NETWORK_PROBLEM =
  'urn:problem-type:new-network-needs-confirmation'

export type MeshCardViewModel = {
  readonly radio: MeshConfig['radio']
  /** The mesh's name: its protocol's, or its radio's while it is off. */
  readonly title: string
  /** The radio by band: the card's heading. */
  readonly radioLabel: string
  /** What the radio runs, for the heading's badge: a protocol, or "Off". */
  readonly runningLabel: string
  /** The protocols the radio can run, with their labels. */
  readonly protocolOptions: ReadonlyArray<{
    value: MeshProtocol
    label: string
    /** Whether running it builds a platform mesh. */
    mesh: boolean
  }>
  /**
   * The radio runs a mesh, or is off: its tuning applies. False while it
   * runs a protocol with no platform mesh, which the gateway does not poll.
   */
  readonly hasTuning: boolean
  /** False on a gateway configured at setup: its network is read-only here. */
  readonly configurable: boolean
}

/** What the radio runs, or null while it is off. */
function running(protocol: string): MeshProtocol | null {
  return protocol === 'off' ? null : protocol
}

/** The protocols the radio can run, as the gateway describes them. */
function protocolOptionsOf(mesh: MeshConfig): ReadonlyArray<ProtocolOption> {
  return mesh.protocolOptions
}

/**
 * Whether `protocol` builds a platform mesh on this radio: the gateway's
 * word, or for a protocol it does not list, whether it is a core one.
 */
function isMeshProtocol(mesh: MeshConfig, protocol: MeshProtocol): boolean {
  const option = protocolOptionsOf(mesh).find(o => o.id === protocol)
  return option ? option.mesh : isMeshTechnologyProtocol(protocol)
}

export function toMeshCardViewModel(mesh: MeshConfig): MeshCardViewModel {
  const options = protocolOptionsOf(mesh)
  const now = running(mesh.protocol)
  return {
    radio: mesh.radio,
    title: meshLabel(mesh.radio, now, options),
    radioLabel: meshLabel(mesh.radio, null),
    runningLabel: now ? meshLabel(mesh.radio, now, options) : 'Off',
    protocolOptions: options.map(o => ({
      value: o.id,
      label: o.label,
      mesh: o.mesh,
    })),
    hasTuning: now === null || isMeshProtocol(mesh, now),
    configurable: mesh.configurable,
  }
}

// ============================================================================
// The network form
// ============================================================================

export type MeshNetworkForm = {
  enabled: boolean
  protocol: MeshProtocol
  /** The radio's own, whatever it runs; null on a radio with no antenna switch. */
  antenna: Antenna | null
  wisun: {
    networkName: string
    domain: string
    size: WisunSize
    chanPlanId: number | ''
    phyModeId: number | ''
    /** dBm; empty: the radio's own. */
    txPower: number | ''
    enableLfn: boolean
  }
  thread: {
    networkName: string
    /** Comma- or space-separated channel numbers. */
    channels: string
    /** Hex, as an operator writes a PAN ID; empty: a random one. */
    panId: string
    /** dBm; empty: the radio's own. */
    txPower: number | ''
    /** A new key to set; empty keeps the one in force. */
    networkKey: string
    /** Return to the published default key. */
    useDefaultKey: boolean
  }
}

/**
 * The Wi-SUN network a node joins until it is given another: the node core's
 * compiled-in name (`WISUN_DEFAULT_NAME` in `firmware/net/net_mesh.h`) when
 * its port names none of its own. A radio that holds no Wi-SUN network yet
 * offers the nodes' default, so a gateway turned to Wi-SUN takes new nodes
 * with no typing. An app whose nodes' images name another default gives it to
 * `MeshSettings` (`nodeDefaultWisunName`).
 */
export const NODE_DEFAULT_WISUN_NAME = 'NodeScale'

/**
 * The form as saved. `setupWisunName` is the Wi-SUN name the border router's
 * configuration holds, shown where the radio was set up at gateway setup and
 * its settings carry no name of their own. A radio with no Wi-SUN settings at
 * all and no setup name offers the nodes' default, `nodeDefaultWisunName`.
 */
export function toMeshNetworkForm(
  mesh: MeshConfig,
  setupWisunName: string | null = null,
  nodeDefaultWisunName: string = NODE_DEFAULT_WISUN_NAME
): MeshNetworkForm {
  const supported = toMeshCardViewModel(mesh).protocolOptions
  const now = running(mesh.protocol)
  const wisun = mesh.wisun
  const thread = mesh.thread
  return {
    enabled: now !== null,
    protocol: now ?? supported[0]?.value ?? 'wisun',
    antenna: mesh.antenna ?? null,
    wisun: {
      networkName:
        wisun?.networkName ||
        setupWisunName ||
        (wisun ? '' : nodeDefaultWisunName),
      domain: wisun?.domain ?? 'NA',
      size: wisun?.size ?? 'MEDIUM',
      chanPlanId: wisun?.chanPlanId ?? 1,
      phyModeId: wisun?.phyModeId ?? 3,
      txPower: heldTxPower(txPowerGuide(mesh, 'wisun'), wisun?.txPower),
      enableLfn: wisun?.enableLfn ?? true,
    },
    thread: {
      networkName: thread?.networkName ?? '',
      channels: (thread?.channels ?? [15, 20, 25]).join(', '),
      panId: thread?.panId == null ? '' : formatPanId(thread.panId),
      txPower: heldTxPower(txPowerGuide(mesh, 'thread'), thread?.txPower),
      networkKey: '',
      useDefaultKey: false,
    },
  }
}

export function formatPanId(panId: number): string {
  return `0x${panId.toString(16).padStart(4, '0')}`
}

/** A PAN ID as typed (hex, with or without 0x); null when empty, undefined when not valid. */
export function parsePanId(text: string): number | null | undefined {
  const trimmed = text.trim()
  if (trimmed === '') return null
  const match = /^(?:0x)?([0-9a-f]{1,4})$/i.exec(trimmed)
  if (!match?.[1]) return undefined
  const value = Number.parseInt(match[1], 16)
  return value <= 0xfffe ? value : undefined
}

/** Channel numbers as typed; undefined when any is not a Thread channel or one repeats. */
export function parseChannels(text: string): number[] | undefined {
  const parts = text.split(/[\s,]+/).filter(Boolean)
  if (parts.length === 0) return undefined
  const channels = parts.map(Number)
  if (channels.some(c => !Number.isInteger(c) || c < 11 || c > 26)) {
    return undefined
  }
  return new Set(channels).size === channels.length ? channels : undefined
}

function wisunBody(form: MeshNetworkForm['wisun']): WisunSettingsUpdate {
  return {
    networkName: form.networkName.trim(),
    domain: form.domain.trim().toUpperCase(),
    size: form.size,
    chanPlanId: Number(form.chanPlanId),
    phyModeId: Number(form.phyModeId),
    txPower: form.txPower === '' ? null : form.txPower,
    enableLfn: form.enableLfn,
  }
}

function threadBody(form: MeshNetworkForm['thread']): ThreadSettingsUpdate {
  const body: ThreadSettingsUpdate = {
    networkName: form.networkName.trim(),
    channels: parseChannels(form.channels) ?? [],
    panId: parsePanId(form.panId) ?? null,
    txPower: form.txPower === '' ? null : form.txPower,
  }
  if (form.useDefaultKey) {
    body.networkKey = ''
  } else if (form.networkKey.trim() !== '') {
    body.networkKey = form.networkKey.trim().toLowerCase()
  }
  return body
}

/**
 * The request a save sends.
 *
 * The protocol's settings travel whenever they name a network, so settings
 * edited on a radio that is off are kept for when it is turned on. A radio
 * turned off with no network named sends no network settings. The antenna
 * travels on every save of a radio that has one: it is not a protocol's.
 */
export function toMeshConfigUpdate(
  form: MeshNetworkForm,
  confirmNewNetwork = false
): MeshConfigUpdate {
  const body: MeshConfigUpdate = {
    protocol: form.enabled ? form.protocol : 'off',
  }
  if (form.protocol === 'wisun' && form.wisun.networkName.trim() !== '') {
    body.wisun = wisunBody(form.wisun)
  }
  if (form.protocol === 'thread' && form.thread.networkName.trim() !== '') {
    body.thread = threadBody(form.thread)
  }
  if (form.antenna !== null) body.antenna = form.antenna
  if (confirmNewNetwork) body.confirmNewNetwork = true
  return body
}

/**
 * What a save would change that forms a new network, as an operator names it.
 *
 * The gateway decides (and refuses an unconfirmed change); this only words
 * the question it asks. A radio with no network yet forms its first, which
 * strands nobody.
 */
export function newNetworkChanges(
  mesh: MeshConfig,
  form: MeshNetworkForm
): string[] {
  const changes: string[] = []
  if (form.protocol === 'wisun' && mesh.wisun) {
    if (mesh.wisun.networkName !== form.wisun.networkName.trim()) {
      changes.push('network name')
    }
  }
  if (form.protocol === 'thread' && mesh.thread) {
    if (mesh.thread.networkName !== form.thread.networkName.trim()) {
      changes.push('network name')
    }
    const keyChanges = form.thread.useDefaultKey
      ? mesh.thread.networkKeySet
      : form.thread.networkKey.trim() !== ''
    if (keyChanges) changes.push('network key')
    if ((parsePanId(form.thread.panId) ?? null) !== mesh.thread.panId) {
      changes.push('PAN ID')
    }
  }
  return changes
}

/**
 * The Wi-SUN PHY the node firmware is built with, as the gateway reports it
 * (`protocolOptions[].nodeWisunPhy`). No CLI, NV or CoAP path changes it on a
 * node. Its size is a timing profile each end keeps for itself: the two need
 * not match. Null when the gateway does not know it.
 */
export function nodeWisunPhy(mesh: MeshConfig): NodeWisunPhy | null {
  return mesh.protocolOptions.find(o => o.id === 'wisun')?.nodeWisunPhy ?? null
}

/**
 * The Wi-SUN settings that differ from what the node firmware is built with,
 * as an operator names them. Any one strands every node on the mesh until it
 * gets firmware built for the new value. None when the gateway does not know
 * the nodes' PHY.
 */
export function nodeFirmwareMismatches(
  mesh: MeshConfig,
  form: MeshNetworkForm
): string[] {
  const phy = nodeWisunPhy(mesh)
  if (form.protocol !== 'wisun' || phy === null) return []
  const w = form.wisun
  const out: string[] = []
  if (w.domain.trim().toUpperCase() !== phy.domain) {
    out.push('regulatory domain')
  }
  if (w.chanPlanId !== phy.chanPlanId) {
    out.push('channel plan ID')
  }
  if (w.phyModeId !== phy.phyModeId) {
    out.push('PHY mode ID')
  }
  return out
}

/**
 * The settings in a form that the nodes must match, which the gateway never
 * sets on them: one line per kind. The gateway cannot see what its nodes hold,
 * so these state the rule rather than judge the change: a name changed back to
 * the nodes' own is as much a change here as one away from it.
 */
export function nodeWarnings(
  mesh: MeshConfig,
  form: MeshNetworkForm
): string[] {
  const lines: string[] = []
  const phy = nodeFirmwareMismatches(mesh, form)
  if (phy.length > 0) {
    lines.push(
      `Nodes must match the ${phy.join(' and ')}. Theirs is built into the node firmware, so a different value needs new node firmware.`
    )
  }
  const changes = newNetworkChanges(mesh, form)
  for (const what of ['network name', 'network key'] as const) {
    if (changes.includes(what)) {
      lines.push(
        `Nodes must match the ${what}. It is not applied to them: each node must be set to match separately.`
      )
    }
  }
  return lines
}

/**
 * Each network setting at its default, leaving what names the network (its
 * name, and on Thread its key and PAN ID) and whether the radio runs as they
 * are. The defaults are the gateway's (`mesh_config_schemas.py`) and the node
 * firmware's PHY (`nodeWisunPhy`); with no PHY reported, the Wi-SUN PHY
 * settings stay as they are.
 */
export function toDefaultNetworkForm(
  form: MeshNetworkForm,
  mesh: MeshConfig
): MeshNetworkForm {
  const phy = nodeWisunPhy(mesh)
  return {
    ...form,
    antenna: form.antenna === null ? null : 'internal',
    wisun: {
      ...form.wisun,
      ...(phy !== null && {
        domain: phy.domain,
        size: phy.size,
        chanPlanId: phy.chanPlanId,
        phyModeId: phy.phyModeId,
      }),
      txPower: '',
      enableLfn: true,
    },
    thread: { ...form.thread, channels: '15, 20, 25', txPower: '' },
  }
}

/** Two network forms hold the same settings. */
export function sameNetworkForm(
  a: MeshNetworkForm,
  b: MeshNetworkForm
): boolean {
  return JSON.stringify(a) === JSON.stringify(b)
}

/** What applying a network form does, as the confirmation before it says. */
export type ApplyConfirmation = {
  readonly title: string
  readonly lines: readonly string[]
  readonly confirmLabel: string
  /** Yellow when the change strands nodes; blue otherwise. */
  readonly color: 'yellow' | 'blue'
  /** The change forms a new network: send it confirmed. */
  readonly confirmNewNetwork: boolean
}

/**
 * The question asked before a network form is applied, from what the gateway
 * does with it (`configure_mesh`): it writes the radio's file, then restarts
 * the radio's border router, whose entrypoint maps the file onto wsbrd.conf
 * (Wi-SUN) or ot-daemon's settings (Thread) as it starts. Starting or
 * stopping a mesh restarts the gateway too. A radio that is off and stays off
 * restarts nothing. What the change does to the nodes follows
 * (`nodeWarnings`): the gateway configures itself, never its nodes.
 */
export function toApplyConfirmation(
  mesh: MeshConfig,
  form: MeshNetworkForm
): ApplyConfirmation {
  const options = protocolOptionsOf(mesh)
  const now = running(mesh.protocol)
  const next = form.enabled ? form.protocol : null
  const label = meshLabel(mesh.radio, form.protocol, options)
  const changes = newNetworkChanges(mesh, form)
  const lines: string[] = []

  if (now === null && next === null) {
    lines.push(
      'The settings are saved for when the radio runs a mesh. The radio is off, so nothing restarts.'
    )
  } else if (now !== next) {
    const nowLabel = meshLabel(mesh.radio, now, options)
    lines.push(
      next !== null
        ? isMeshProtocol(mesh, next)
          ? `The ${label} mesh starts with these settings.`
          : `The radio starts running ${label}.`
        : now !== null && isMeshProtocol(mesh, now)
          ? `The ${nowLabel} mesh stops and its nodes go offline.`
          : `The radio stops running ${nowLabel}.`,
      'The gateway restarts to apply it. This page loses its connection for about a minute.'
    )
  } else if (form.protocol === 'wisun' || form.protocol === 'thread') {
    lines.push(
      `The settings are written to the radio's configuration and the ${label} border router restarts to read them.`,
      form.protocol === 'wisun'
        ? 'Every Wi-SUN node re-authenticates and rejoins, which takes several minutes. Devices show offline until they do.'
        : 'The Thread network resumes, and its nodes reattach within a minute or so.'
    )
  } else {
    lines.push(
      `The radio's configuration is written and its ${label} service restarts to read it.`
    )
  }
  if (changes.length > 0) {
    lines.push(`Changing the ${changes.join(' and ')} forms a new network.`)
  }
  lines.push(...nodeWarnings(mesh, form))
  const strands =
    changes.length > 0 || nodeFirmwareMismatches(mesh, form).length > 0
  return {
    title:
      changes.length > 0
        ? 'Form a new network?'
        : now === null && next === null
          ? 'Save the network settings?'
          : `Apply and restart the ${label} ${isMeshProtocol(mesh, form.protocol) ? 'border router' : 'service'}?`,
    lines,
    confirmLabel:
      changes.length > 0
        ? 'Form the new network'
        : now === null && next === null
          ? 'Save'
          : 'Apply and restart',
    color: strands ? 'yellow' : 'blue',
    confirmNewNetwork: changes.length > 0,
  }
}

// ============================================================================
// Validation
// ============================================================================

/** Field errors, keyed by the form path (`wisun.networkName`). Empty: the form is valid. */
export type FieldErrors = Readonly<Record<string, string>>

const NAME_PATTERN = /^[\x20-\x5b\x5d-\x7e]+$/
const NAME_MESSAGE = 'Printable characters only, and no backslash'

/**
 * The gateway's rule for a Wi-SUN name: a node splits its `wisun name` command
 * on whitespace, so a name with a space reaches the nodes as another network.
 */
const WISUN_NAME_PATTERN = /^[A-Za-z0-9._-]+$/
const WISUN_NAME_MESSAGE =
  'Letters, numbers, dots (.), dashes (-) or underscores (_) only'
const WISUN_NO_NAME = 'UNCONFIGURED'

function outOfRange(value: number | '', low: number, high: number): boolean {
  return value === '' || !Number.isInteger(value) || value < low || value > high
}

/** A TX power outside what the radio takes, in words; null when it is fine. */
function txPowerProblem(
  value: number | '',
  guide: TxPowerGuide | null
): string | null {
  if (value === '') return null
  const range = txPowerRange(guide)
  if (range === null) {
    return Number.isInteger(value) ? null : 'Whole dBm only'
  }
  return outOfRange(value, range.min, range.max)
    ? `Must be between ${range.min} and ${range.max} dBm`
    : null
}

/**
 * What is wrong with a network form, as the gateway would refuse it.
 *
 * A radio that is off may keep no network; one that runs needs one. Only the
 * selected protocol's fields are checked: the other's are not sent.
 */
export function validateMeshNetworkForm(
  form: MeshNetworkForm,
  mesh: MeshConfig
): FieldErrors {
  const errors: Record<string, string> = {}
  // A protocol with no platform mesh has no settings here to check.
  if (!isMeshTechnologyProtocol(form.protocol)) return errors
  if (form.protocol === 'wisun') {
    const w = form.wisun
    const name = w.networkName.trim()
    if (name === '' && !form.enabled) return errors
    if (name.length < 1 || name.length > 32) {
      errors['wisun.networkName'] = 'From 1 to 32 characters'
    } else if (!WISUN_NAME_PATTERN.test(name)) {
      errors['wisun.networkName'] = WISUN_NAME_MESSAGE
    } else if (name === WISUN_NO_NAME) {
      errors['wisun.networkName'] =
        `${WISUN_NO_NAME} means the network has no name. Choose another`
    }
    if (!/^[A-Za-z]{2}$/.test(w.domain.trim())) {
      errors['wisun.domain'] = 'Choose a regulatory domain'
    }
    if (outOfRange(w.chanPlanId, 0, 255)) {
      errors['wisun.chanPlanId'] = 'Must be between 0 and 255'
    }
    if (outOfRange(w.phyModeId, 1, 255)) {
      errors['wisun.phyModeId'] = 'Must be between 1 and 255'
    }
    const tx = txPowerProblem(w.txPower, txPowerGuide(mesh, 'wisun'))
    if (tx !== null) errors['wisun.txPower'] = tx
    return errors
  }
  const t = form.thread
  const name = t.networkName.trim()
  if (name === '' && !form.enabled) return errors
  if (name.length < 1 || name.length > 16) {
    errors['thread.networkName'] = 'From 1 to 16 characters'
  } else if (!NAME_PATTERN.test(name)) {
    errors['thread.networkName'] = NAME_MESSAGE
  }
  if (parseChannels(t.channels) === undefined) {
    errors['thread.channels'] = 'Channels 11 to 26, each once'
  }
  if (parsePanId(t.panId) === undefined) {
    errors['thread.panId'] = 'Up to four hex digits, at most 0xfffe'
  }
  const tx = txPowerProblem(t.txPower, txPowerGuide(mesh, 'thread'))
  if (tx !== null) errors['thread.txPower'] = tx
  const key = t.networkKey.trim()
  if (key !== '' && !/^[0-9a-fA-F]{32}$/.test(key)) {
    errors['thread.networkKey'] = '32 hex digits'
  }
  return errors
}

export type MeshTuningForm = {
  pollingInterval: number | ''
  advertisementInterval: number | ''
  offlineTimeout: number | ''
  rpcTimeout: number | ''
  maxFailedPolls: number | ''
}

/** A range that never breaks across lines: word joiners hold the dash to its numbers. */
function range(min: number, max: number): string {
  return `(${min}\u2060–\u2060${max})`
}

export const TUNING_FIELDS: ReadonlyArray<{
  readonly name: keyof MeshTuningForm
  readonly label: string
  readonly description: string
  readonly min: number
  readonly max: number
}> = [
  {
    name: 'pollingInterval',
    label: 'Pause between poll cycles',
    description: `Seconds the gateway waits after one poll cycle before starting the next ${range(1, 120)}`,
    min: 1,
    max: 120,
  },
  {
    name: 'advertisementInterval',
    label: 'Advertisement interval',
    description: `Seconds between discovery advertisements ${range(5, 60)}`,
    min: 5,
    max: 60,
  },
  {
    name: 'offlineTimeout',
    label: 'Offline retry',
    description: `Seconds before an offline node is tried again ${range(5, 600)}`,
    min: 5,
    max: 600,
  },
  {
    name: 'rpcTimeout',
    label: 'Answer timeout',
    description: `Seconds to wait for a node to answer ${range(4, 30)}`,
    min: 4,
    max: 30,
  },
  {
    name: 'maxFailedPolls',
    label: 'Missed polls before offline',
    description: `Polls a node may miss before it is declared offline ${range(1, 10)}`,
    min: 1,
    max: 10,
  },
]

/** The gateway's tuning defaults (`mesh_sweep.py` `default_tuning`). */
export const DEFAULT_TUNING: MeshTuningForm = {
  pollingInterval: 5,
  advertisementInterval: 10,
  offlineTimeout: 30,
  rpcTimeout: 10,
  maxFailedPolls: 3,
}

export function validateMeshTuningForm(form: MeshTuningForm): FieldErrors {
  const errors: Record<string, string> = {}
  for (const spec of TUNING_FIELDS) {
    if (outOfRange(form[spec.name], spec.min, spec.max)) {
      errors[spec.name] = `Must be between ${spec.min} and ${spec.max}`
    }
  }
  return errors
}

// ============================================================================
// The radio's firmware
// ============================================================================

/**
 * What the card says about the radio's firmware, from the host's record
 * (`mesh.firmware`): a quiet line when the radio runs its image, a notice
 * while the host flashes it, an error when two flashes failed and the radio
 * is left down. Null where the host flashes nothing, or before the radio's
 * first flash. A failed radio is flashed again at the gateway's next start,
 * and by any protocol change that needs an image.
 */
export interface RadioFirmwareNotice {
  readonly tone: 'quiet' | 'info' | 'error'
  readonly text: string
}

export function toRadioFirmwareNotice(
  firmware: MeshConfig['firmware']
): RadioFirmwareNotice | null {
  if (!firmware) return null
  switch (firmware.state) {
    case 'ok':
      return { tone: 'quiet', text: `Radio firmware: ${firmware.image}` }
    case 'flashing':
      return {
        tone: 'info',
        text: `The radio is being flashed with ${firmware.image}. It is off until the flash is done, within two minutes.`,
      }
    case 'failed':
      return {
        tone: 'error',
        text:
          `The radio could not be flashed with ${firmware.image}` +
          (firmware.error ? `: ${firmware.error}` : '') +
          '. It is off. Restarting the gateway tries the flash again.',
      }
  }
}
