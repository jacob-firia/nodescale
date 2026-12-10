// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * Toast Notification Utilities
 *
 * Provides functions for displaying toast notifications using Sonner.
 * Integrates with ApiError and ValidationError for user-friendly messages.
 */

import { toast } from 'sonner'

import { ApiError, ValidationError } from '../api'

interface GetErrorMessageOptions {
  /** Override error message */
  errorMessage?: string
}

/**
 * Extract a user-friendly error message from various error types.
 *
 * @param error - The error to extract a message from
 * @param options - Options for message extraction
 * @returns A user-friendly error message
 */
export function getErrorMessage(
  error: unknown,
  options: GetErrorMessageOptions = {}
): string {
  // Use override if provided
  if (options.errorMessage) {
    return options.errorMessage
  }

  // Handle ApiError (RFC 9457)
  if (error instanceof ApiError) {
    // A role refusal's title is only "Forbidden"; its detail says which role
    // is needed and which one the person holds.
    if (error.isRoleRefusal() && error.detail) return error.detail
    return error.title
  }

  // Handle ValidationError (Zod schema mismatch)
  if (error instanceof ValidationError) {
    return 'Response validation failed'
  }

  // Handle standard Error
  if (error instanceof Error) {
    return error.message
  }

  // Fallback for unknown error types
  return 'An unexpected error occurred'
}

/**
 * Get error description for additional context.
 *
 * @param error - The error to extract description from
 * @returns Description string or undefined
 */
function getErrorDescription(error: unknown): string | undefined {
  if (error instanceof ApiError) {
    return error.detail !== error.title ? error.detail : undefined
  }

  if (error instanceof ValidationError) {
    // Log technical details for developers, show user-friendly message
    console.error('[ValidationError]', error.getSummary())
    return 'Please try again or contact support if the problem persists.'
  }

  return undefined
}

/**
 * Error toast duration: Infinity = manual dismiss required
 *
 * ISA-101 pattern: Errors must NOT auto-dismiss.
 * Operators may be looking elsewhere (multi-monitor setup).
 * Auto-dismiss = error goes unnoticed = potential data loss.
 */
const ERROR_TOAST_DURATION = Infinity

interface ShowErrorToastOptions {
  /** Override error message */
  errorMessage?: string
  /** Custom toast ID for deduplication */
  toastId?: string
}

/**
 * Generate a toast ID for deduplication based on error content.
 */
function getErrorToastId(error: unknown, message: string): string {
  if (error instanceof ApiError) {
    return `error-${error.type}-${error.status}`
  }
  if (error instanceof ValidationError) {
    return 'error-validation'
  }
  return `error-${message.slice(0, 50)}`
}

/**
 * Display an error toast notification.
 *
 * Errors persist until manually dismissed (ISA-101 compliance).
 * This ensures operators don't miss critical error information.
 *
 * @param error - The error to display
 * @param options - Options for the toast
 */
export function showErrorToast(
  error: unknown,
  options: ShowErrorToastOptions = {}
): void {
  const message = getErrorMessage(error, options)
  const description = options.errorMessage
    ? undefined
    : getErrorDescription(error)
  const id = options.toastId ?? getErrorToastId(error, message)

  toast.error(message, {
    id,
    description,
    duration: ERROR_TOAST_DURATION,
  })
}

/**
 * Display a success toast notification.
 *
 * @param message - The success message to display
 * @param description - An optional second line, e.g. what happens next
 */
export function showSuccessToast(message: string, description?: string): void {
  if (description) {
    toast.success(message, { description })
    return
  }
  toast.success(message)
}
