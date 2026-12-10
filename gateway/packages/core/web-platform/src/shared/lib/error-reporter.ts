// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * Error-reporting seam.
 *
 * The core's error boundaries report what they catch through this
 * indirection. The core sends errors nowhere itself: a product that collects
 * them (an error-reporting service, its own endpoint) registers a reporter at bootstrap,
 * and a console that registers none reports nothing.
 *
 * Same shape as `route-prefetch.ts`: an inert default, one setter for the app
 * shell, and a reset for tests.
 */

/** Context a boundary attaches to the error, such as which tier caught it. */
export type ErrorContext = Record<string, unknown>

type ErrorReporter = (error: unknown, context?: ErrorContext) => void

const noop: ErrorReporter = () => {}

let reporter: ErrorReporter = noop

/** Called once by the app shell at bootstrap with the product's reporter. */
export function setErrorReporter(fn: ErrorReporter): void {
  reporter = fn
}

/** Test/teardown hook — restores the inert default. */
export function resetErrorReporter(): void {
  reporter = noop
}

/**
 * Report a caught error, if the shell registered a reporter. A reporter that
 * throws is ignored: reporting must never break the fallback it runs beside.
 */
export function reportError(error: unknown, context?: ErrorContext): void {
  try {
    reporter(error, context)
  } catch {
    // A failing reporter is the product's to fix; the boundary still renders.
  }
}
