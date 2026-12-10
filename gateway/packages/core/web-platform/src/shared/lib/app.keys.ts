// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * Query keys for facts about the running app itself, not about devices.
 *
 * Deliberately outside the device channel: the build signal detects a newer
 * bundle being deployed underneath a tab that is still running the old one,
 * and a stale bundle may not be able to speak the current push protocol. It
 * has to be able to notice a deploy without depending on anything the deploy
 * might have changed.
 */
export const appKeys = {
  all: ['app'] as const,
  /** Entry-bundle hash of the currently-served index.html. */
  buildSignal: () => [...appKeys.all, 'build-signal'] as const,
}
