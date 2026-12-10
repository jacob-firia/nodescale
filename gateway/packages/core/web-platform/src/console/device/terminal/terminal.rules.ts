// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * Pure rules for the device terminal: the quick commands and the shell-style
 * command history (newest first; Up walks back, Down walks forward to an empty
 * line).
 */

/**
 * One-click commands for the node firmware's CLI, each named in words on its
 * button; the command itself is in the button's accessible name and tooltip.
 */
export const QUICK_COMMANDS: readonly {
  command: string
  label: string
  title: string
}[] = [
  { command: '?', label: 'Help', title: 'List the commands' },
  { command: 'net', label: 'Network', title: 'Network status' },
  { command: 'nb', label: 'Neighbors', title: 'Wi-SUN neighbor table' },
  { command: 'mem', label: 'Memory', title: 'Heap, GC heap and VM stack' },
  { command: 'dm', label: 'Data model', title: 'Data model feature sets' },
  { command: 'app', label: 'App status', title: 'Application status' },
]

export interface TerminalBannerInput {
  readonly deviceName: string
  readonly deviceId: string
  /** The gateway's hostname, when known. */
  readonly gateway: string | null
  readonly isOnline: boolean
}

/**
 * The lines an empty terminal opens with: which node it reaches and through
 * what, what to expect of a reply, and how to start. An offline node says so
 * instead, since the prompt is off until the gateway hears from it.
 */
export function terminalBanner({
  deviceName,
  deviceId,
  gateway,
  isOnline,
}: TerminalBannerInput): readonly string[] {
  const through = gateway ? gateway : 'this gateway'
  if (!isOnline) {
    return [
      `${deviceName} (${deviceId}) is offline; ${through} has not heard from it lately.`,
      'Commands are off until it is back on the mesh.',
    ]
  }
  return [
    `Connected to ${deviceName} (${deviceId}) through ${through}.`,
    'Commands go straight to the node; a reply can take a few seconds over the mesh.',
  ]
}

export interface HistoryStep {
  /** Position in the history (0 = newest); -1 = not browsing. */
  readonly index: number
  /** What the input shows after the step. */
  readonly input: string
}

/**
 * One step through the history. Up stops at the oldest command; Down past the
 * newest leaves browsing with an empty line.
 */
export function stepHistory(
  history: readonly string[],
  index: number,
  direction: 'up' | 'down'
): HistoryStep | null {
  if (direction === 'up') {
    if (history.length === 0) return null
    const next = Math.min(index + 1, history.length - 1)
    return { index: next, input: history[next] ?? '' }
  }
  if (index > 0) {
    const next = index - 1
    return { index: next, input: history[next] ?? '' }
  }
  return { index: -1, input: '' }
}

/** The history after running a command: newest first. */
export function pushHistory(
  history: readonly string[],
  command: string
): string[] {
  return [command, ...history]
}

/**
 * CLI output as the terminal shows it: the firmware ends lines `\r\n` and opens
 * each reply with one, so line ends become `\n` and the opening break goes.
 */
export function normalizeOutput(output: string): string {
  return output.replace(/\r\n?/g, '\n').replace(/^\n/, '')
}
