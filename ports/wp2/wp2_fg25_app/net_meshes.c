// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/* The meshes this board carries (net_mesh.h): Wi-SUN on the FG25's sub-GHz
 * radio, and Thread through the MG24. The order is the one `net use` and
 * `help` list them in. dk_fg25_app builds this file too. */

#include "net_mesh.h"
#include "net_thread_link.h"
#include "net_wisun.h"

const net_mesh_t *const net_meshes[] = { &net_wisun_mesh, &net_thread_mesh };
const size_t net_mesh_count = sizeof net_meshes / sizeof net_meshes[0];
