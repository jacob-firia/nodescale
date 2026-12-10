// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/* The meshes this image carries (net_mesh.h): Thread on the kit's own MG24.
 * The kit has no sub-GHz radio, so it carries no Wi-SUN: `net use` takes
 * `thread` or `none`, and a stored Wi-SUN choice boots as none. */

#include "net_mesh.h"
#include "net_thread_link.h"

const net_mesh_t *const net_meshes[] = { &net_thread_mesh };
const size_t net_mesh_count = sizeof net_meshes / sizeof net_meshes[0];
