// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

// Types for route-roles.mjs, so its unit test typechecks.
export declare const DEFAULT_OUT: string
export declare const DEFAULT_SNAPSHOTS: string
export declare const DEFAULT_SPEC: string
export declare const ROLE_ORDER: readonly string[]
export declare function collectRouteRoles(
  documents: ReadonlyArray<{ name: string; doc: unknown }>
): { table: Map<string, string>; warnings: string[] }
export declare function renderRouteRoles(table: Map<string, string>): string
export declare function readSnapshots(
  dir: string
): Array<{ name: string; doc: unknown }>
