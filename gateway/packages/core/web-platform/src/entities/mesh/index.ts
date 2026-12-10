// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * entities/mesh: each radio's mesh, as configured.
 *
 * The app supplies the API (`MeshConfigApiProvider`); this entity reads it
 * and names a node's mesh. The fleet poll-schedule hook beside it is imported
 * by path: it rides the platform client, which this barrel keeps out so an
 * app with its own client can import it.
 */

export * from './api/mesh-config.api'
export * from './api/mesh-config.keys'
export * from './api/use-meshes'
export * from './lib/mesh-labels'
export * from './ui/mesh-badge'
