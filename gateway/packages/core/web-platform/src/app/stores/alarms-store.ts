// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * Alarms UI Store
 *
 * Zustand store for alarms page UI state.
 * Stores only the selected alarm ID - the full alarm object should be
 * derived from query data to ensure it stays in sync after mutations.
 */

import { create } from 'zustand'

interface AlarmsState {
  /** ID of the currently selected alarm for detail view */
  selectedAlarmId: string | null
  /** Whether the detail panel is open */
  detailPanelOpen: boolean
}

interface AlarmsActions {
  /** Select an alarm by ID to show in detail panel */
  selectAlarmId: (alarmId: string) => void
  /** Close the detail panel */
  closeDetailPanel: () => void
  /** Reset store state */
  reset: () => void
}

type AlarmsStore = AlarmsState & AlarmsActions

const initialState: AlarmsState = {
  selectedAlarmId: null,
  detailPanelOpen: false,
}

export const useAlarmsStore = create<AlarmsStore>((set) => ({
  ...initialState,

  selectAlarmId: (alarmId) => set({ selectedAlarmId: alarmId, detailPanelOpen: true }),

  closeDetailPanel: () => set({ selectedAlarmId: null, detailPanelOpen: false }),

  reset: () => set(initialState),
}))
