// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * The tool-set budget. Every tool and every argument description is put in
 * front of the model on each turn, and more tools do not make an agent
 * better: past a handful, picking the right one gets worse. So a server holds
 * at most 12 tools (the eight verbs and up to four a host adds) and at most
 * 8 KB of description text. A host that needs more raises the limit on
 * purpose, with a recorded reason, not by adding a tool.
 */

export const MAX_TOOLS = 12
export const MAX_DESCRIPTION_BYTES = 8 * 1024

interface ListedTool {
  readonly name: string
  readonly description?: string | undefined
  readonly inputSchema: {
    readonly properties?: Readonly<Record<string, unknown>> | undefined
  }
}

/** The description bytes a client shows the model: each tool's, and each argument's. */
export function descriptionBytes(tools: readonly ListedTool[]): number {
  const encoder = new TextEncoder()
  let bytes = 0
  for (const tool of tools) {
    bytes += encoder.encode(tool.description ?? '').length
    for (const prop of Object.values(tool.inputSchema.properties ?? {})) {
      const text = (prop as { description?: unknown }).description
      if (typeof text === 'string') bytes += encoder.encode(text).length
    }
  }
  return bytes
}

/** What is over budget in a `tools/list` answer; empty when it fits. */
export function overBudget(tools: readonly ListedTool[]): string[] {
  const problems: string[] = []
  if (tools.length > MAX_TOOLS)
    problems.push(`${tools.length} tools, over ${MAX_TOOLS}`)
  const bytes = descriptionBytes(tools)
  if (bytes > MAX_DESCRIPTION_BYTES)
    problems.push(
      `${bytes} bytes of description, over ${MAX_DESCRIPTION_BYTES}`
    )
  return problems
}
