// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import type React from 'react'

/** Step definition used by all wizard layouts */
export interface WizardStepDef {
  /** Step number (1-indexed) */
  step: number
  /** Display label for the step */
  label: string
  /** Optional icon for the step */
  icon?: React.ReactNode
  /** Optional description shown below the label */
  description?: string
  /** Longer description for the mobile step header (falls back to description) */
  headerDescription?: string
}

/** Identity of the single device a wizard is anchored to (e.g. commissioning target) */
export interface WizardDeviceIdentity {
  /** Display name — caller resolves fallbacks (e.g. suggested name from MAC) */
  name: string
  mac: string | null
  /** true/false from the device's online status; null while loading — identity renders without a liveness claim */
  isOnline: boolean | null
}

export interface WizardSidebarLayoutProps {
  /** Wizard title displayed in sidebar header */
  title: string
  /** Compact title for dense contexts (mobile eyebrow); falls back to title */
  shortTitle?: string
  /** Device this wizard operates on — renders the desktop header chip and the mobile drawer identity block */
  device?: WizardDeviceIdentity
  /** Array of step definitions */
  steps: WizardStepDef[]
  /** Current active step (1-indexed) */
  currentStep: number
  /** Callback when a completed step is clicked (enables step navigation) */
  onStepClick?: (step: number) => void
  /** Whether the user can proceed to the next step */
  canProceed: boolean
  /** Validation message to display when canProceed is false */
  validationMessage?: string | null
  /** Callback for Next button */
  onNext: () => void
  /** Callback for Back button */
  onBack: () => void
  /** Callback for Cancel/Exit button */
  onCancel: () => void
  /** Label for the cancel/discard button (default: "Discard") */
  cancelLabel?: string
  /** Whether the final action is in progress */
  isSubmitting?: boolean
  /** Label for the Next button (default: "Next") */
  nextLabel?: string
  /** Label for the final submit button (default: "Submit") */
  submitLabel?: string
  /** Error message to display (persistent, for failures) */
  errorMessage?: string | null
  /** Callback to dismiss error message */
  onDismissError?: () => void
  /** Step content */
  children: React.ReactNode
  /** Hide the sidebar stepper — used when in execution/completion phase */
  hideSidebar?: boolean
  /** Hide the footer navigation (Back/Next/Submit buttons) — used when in execution/completion phase */
  hideFooter?: boolean
  /** Skip the discard confirmation dialog when cancelling (default: true). Set to false when the wizard
   * action has already been submitted and there is nothing left to discard. */
  confirmCancel?: boolean
}
