// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * Whether this is a development build (`vite` dev server or a dev-mode build).
 *
 * The one place the web apps decide whether a developer surface exists: the
 * MockNet section, the packs' mock controls and provider pickers, the dev
 * inspector and its full page event log. A production build holds none
 * of them, so an operator cannot reach one by URL.
 *
 * Vite replaces `import.meta.env.DEV` with a literal at build time, so in a
 * production build this is the constant `false` and every `isDevBuild &&`
 * branch, and the routes it guards, drop out of the bundle. Vitest runs with
 * it true.
 */
export const isDevBuild: boolean = import.meta.env.DEV
