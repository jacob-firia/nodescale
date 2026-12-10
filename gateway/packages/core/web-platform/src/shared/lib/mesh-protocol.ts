// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * A mesh's name for an operator: the protocol its radio runs.
 *
 * A gateway runs a mesh per radio, and every surface that shows more than one
 * names each by its protocol. The radio id (`subghz`, `2p4ghz`) is hardware
 * and is shown only where the protocol is unknown, a radio that is off.
 *
 * A protocol is the gateway's id for it: the core's `wisun` and `thread`, or
 * one a module adds. Its label comes from the gateway (`MeshConfig`'s
 * `protocolOptions`); the core protocols' labels here are the fallback where
 * that is not at hand.
 */
export type MeshProtocol = string

/** The protocols the platform builds a mesh for. */
export type MeshTechnologyProtocol = 'wisun' | 'thread'

export const MESH_PROTOCOL_LABEL: Readonly<
  Record<MeshTechnologyProtocol, string>
> = {
  wisun: 'Wi-SUN',
  thread: 'Thread',
}

/** Whether `protocol` is one the platform builds a mesh for. */
export function isMeshTechnologyProtocol(
  protocol: string | null | undefined
): protocol is MeshTechnologyProtocol {
  return protocol === 'wisun' || protocol === 'thread'
}

/** A protocol a radio can run, as the gateway describes it. */
export type ProtocolOption = {
  readonly id: MeshProtocol
  readonly label: string
  /** Whether running it builds a platform mesh. */
  readonly mesh: boolean
}

const RADIO_LABEL: Readonly<Record<string, string>> = {
  subghz: 'Sub-GHz radio',
  '2p4ghz': '2.4 GHz radio',
}

/**
 * A protocol's label: the gateway's when `options` names it, else the core's,
 * else its id.
 */
export function protocolLabel(
  protocol: MeshProtocol,
  options?: ReadonlyArray<ProtocolOption>
): string {
  return (
    options?.find(o => o.id === protocol)?.label ??
    (isMeshTechnologyProtocol(protocol)
      ? MESH_PROTOCOL_LABEL[protocol]
      : protocol)
  )
}

/** The mesh's label: its protocol's, or its radio's while it runs none. */
export function meshLabel(
  radio: string,
  protocol: MeshProtocol | null | undefined,
  options?: ReadonlyArray<ProtocolOption>
): string {
  return protocol && protocol !== 'off'
    ? protocolLabel(protocol, options)
    : (RADIO_LABEL[radio] ?? radio)
}

/**
 * A mesh's link status in one word, as an operator reads a network adapter's:
 * whether its border router is running, not how well its nodes answer (poll
 * success and nodes online say that). From the gateway's `MeshStatus.state`:
 * `up` and `stalled` (running, no node answered a cycle) are Up; `faulted`
 * (border router down, or its transmitter wedged) and `no_route` (the host
 * cannot reach the mesh) are Down; `disabled` is Off.
 */
export type MeshLinkStatus = 'up' | 'down' | 'off'

export const MESH_LINK_LABEL: Readonly<Record<MeshLinkStatus, string>> = {
  up: 'Up',
  down: 'Down',
  off: 'Off',
}

export function meshLinkStatus(state: string): MeshLinkStatus {
  if (state === 'disabled') return 'off'
  return state === 'up' || state === 'stalled' ? 'up' : 'down'
}
