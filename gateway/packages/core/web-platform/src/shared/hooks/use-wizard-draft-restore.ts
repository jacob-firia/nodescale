// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * useWizardDraftRestore — Snapshot-Clear-Prompt pattern
 *
 * Prevents Zustand persist from auto-showing draft data on mount.
 *
 * On mount:
 * 1. Snapshot rehydrated store state
 * 2. Immediately clearDraft() → store resets to step 1
 * 3. Show "Restore Draft?" modal
 * 4. "Restore Draft" → setState(snapshot), return persisted step
 * 5. "Start Fresh" / Escape → noop (already clean)
 *
 * Returns `{ ready, persistedStep }`. While ready=false, the wizard
 * should render nothing — preventing useWizardNavigation from mounting
 * and firing its one-time step restore.
 */

import { useEffect, useRef, useState } from 'react'
import type { StoreApi, UseBoundStore } from 'zustand'
import { openConfirmModal } from '../lib/confirm-modal'
import {
  formatDraftDate,
  type DraftMetadata,
} from '../lib/persistence-utils'

/* eslint-disable @typescript-eslint/no-explicit-any -- generic store interface */
interface UseWizardDraftRestoreOptions {
  store: UseBoundStore<StoreApi<any>>
  selectHasDraft: (state: any) => boolean
  selectDraftMetadata: (state: any) => DraftMetadata | null | undefined
  clearDraft: () => void
  featureName: string
}
/* eslint-enable @typescript-eslint/no-explicit-any */

interface UseWizardDraftRestoreReturn {
  ready: boolean
  persistedStep: number
}

export function useWizardDraftRestore({
  store,
  selectHasDraft,
  selectDraftMetadata,
  clearDraft,
  featureName,
}: UseWizardDraftRestoreOptions): UseWizardDraftRestoreReturn {
  const [ready, setReady] = useState(false)
  const [restoredStep, setRestoredStep] = useState(1)
  const hasRunRef = useRef(false)

  useEffect(() => {
    if (hasRunRef.current) return
    hasRunRef.current = true

    const state = store.getState()
    const hasDraft = selectHasDraft(state)

    if (!hasDraft) {
      setReady(true)
      return
    }

    // Snapshot the rehydrated state before clearing
    const snapshot = { ...state }
    const draftStep: number = state.currentStep ?? 1
    const metadata = selectDraftMetadata(state)

    // Clear immediately — wizard will mount at step 1 with clean state
    clearDraft()

    openConfirmModal({
      title: 'Restore Draft?',
      message: `You have an unsaved ${featureName} draft from ${formatDraftDate(metadata ?? undefined)}.`,
      variant: 'info',
      confirmLabel: 'Restore Draft',
      cancelLabel: 'Start Fresh',
      // ModalsProvider invokes these during its own render phase, so state
      // updates here trip React's update-during-render warning. Microtask
      // deferral moves them after the render while FIFO keeps the load-bearing
      // order: confirm's restore commits before close's ready.
      onConfirm: () => {
        queueMicrotask(() => {
          store.setState(snapshot)
          setRestoredStep(draftStep)
        })
      },
      onCancel: () => {
        // noop — store already cleared
      },
      onClose: () => {
        // Fires on ALL dismiss paths (confirm, cancel, Escape, click-outside)
        queueMicrotask(() => {
          setReady(true)
        })
      },
    })
  }, []) // eslint-disable-line react-hooks/exhaustive-deps -- mount-only

  return { ready, persistedStep: restoredStep }
}
