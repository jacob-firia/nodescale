// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * Note Drafts Store
 *
 * Holds the unsaved text in each device's Operator Notes box, keyed by
 * node. The device tabs are sibling routes under one parent layout, so
 * switching tabs unmounts the notes card and ordinary component state goes
 * with it — an operator who typed a finding and clicked another tab to check
 * something came back to an empty box with no warning.
 *
 * Deliberately NOT persisted. A saved note already survives everything (it is
 * a real server record); the only thing kept here is composer text that has
 * not been sent yet. Writing that to localStorage would buy refresh-survival
 * at the cost of a storage failure path, a cleanup obligation, and drafts from
 * last week resurfacing on a device whose situation has moved on. A note about
 * a device is time-sensitive, so a stale one is worse than no note at all.
 *
 * Keyed per node because an unkeyed draft would leak across devices, and a
 * note written about the wrong row is a field error rather than an annoyance.
 */

import { create } from 'zustand'

interface NoteDraftsState {
  /** Unsaved composer text per node id. Absent means nothing typed. */
  drafts: Record<string, string>
  /** Read the draft for a node; empty string when there is none. */
  getDraft: (nodeId: string) => string
  /** Replace the draft for a node. */
  setDraft: (nodeId: string, draft: string) => void
  /** Drop a node's draft — call once its note has actually saved. */
  clearDraft: (nodeId: string) => void
}

export const useNoteDraftsStore = create<NoteDraftsState>()((set, get) => ({
  drafts: {},
  getDraft: nodeId => get().drafts[nodeId] ?? '',
  setDraft: (nodeId, draft) =>
    set(state => ({ drafts: { ...state.drafts, [nodeId]: draft } })),
  clearDraft: nodeId =>
    set(state => {
      if (!(nodeId in state.drafts)) return state
      // Delete rather than set to '' so the map does not grow one permanent
      // entry per device the operator has ever opened.
      const rest = { ...state.drafts }
      delete rest[nodeId]
      return { drafts: rest }
    }),
}))
