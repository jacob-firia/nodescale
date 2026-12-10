// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * Embedding Store
 *
 * Whether another page frames this console, and the path prefix that page
 * serves it under. A product that runs the console inside a host page sets it
 * once, before the first render, with `setEmbedding`; a console on its own
 * keeps the defaults (not embedded, no prefix).
 *
 * The console reads only these facts: API calls, reloads and asset URLs go
 * under `basePath`, an expired session inside a frame is left to the host
 * page (which owns sign-in) instead of redirecting to `/login`, and the role
 * the host page says the user holds (`setHostRole`) stands in for the
 * gateway's until the user payload carries one.
 */

import { create } from 'zustand'
import type { Role } from '../../shared/lib/roles'

interface EmbeddingState {
  /** True when a host page frames this console and owns sign-in. */
  embedded: boolean
  /**
   * The path prefix the host page serves this console under (`/gw/abc`), or
   * null when there is none: a console on its own, or a frame with no prefix.
   */
  basePath: string | null
  /**
   * The user's role as the host page reported it, or null when it sent none.
   * A stand-in only: `useRole` prefers the role on the gateway's `/auth/me`
   * payload, and the gateway enforces the role on its own regardless.
   */
  hostRole: Role | null
}

const DEFAULT_EMBEDDING: EmbeddingState = {
  embedded: false,
  basePath: null,
  hostRole: null,
}

export const useEmbeddingStore = create<EmbeddingState>()(() => ({
  ...DEFAULT_EMBEDDING,
}))

/**
 * Declare that a host page frames this console, and under what prefix. Called
 * once by the product, before the first render: the very first API request
 * (the sign-in check) already needs the prefixed base.
 */
export function setEmbedding(embedding: {
  embedded: true
  basePath: string | null
}): void {
  useEmbeddingStore.setState(embedding)
}

/**
 * Record the role the host page says the user holds (null to forget it). The
 * product calls it when its host page reports a role; it reads only while the
 * console is embedded.
 */
export function setHostRole(role: Role | null): void {
  useEmbeddingStore.setState({ hostRole: role })
}

/** Back to a console on its own. For tests. */
export function resetEmbedding(): void {
  useEmbeddingStore.setState(DEFAULT_EMBEDDING)
}

/**
 * Remove a leading `basePath` from a pathname; null when it is not there (or
 * there is no `basePath`).
 */
export function stripBasePath(pathname: string): string | null {
  const { basePath } = useEmbeddingStore.getState()
  if (!basePath) return null
  if (pathname === basePath) return '/'
  return pathname.startsWith(`${basePath}/`)
    ? pathname.slice(basePath.length)
    : null
}

/**
 * A root path (`/`, `/api/v1/overlays/image?v=2`) the browser can load from
 * wherever the console runs: under `basePath` when there is one.
 */
export function withBasePath(path: string): string {
  const { basePath } = useEmbeddingStore.getState()
  return basePath ? `${basePath}${path}` : path
}
