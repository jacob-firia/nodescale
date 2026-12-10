// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/* net_core — the core's network (TheoryOfOps.md 5.6).
 *
 * The network is core configuration in NV, chosen over the CLI (`net use`)
 * and started at boot before Python runs; a change takes effect at the next
 * reboot. The meshes an image can run are its net_meshes[] (net_mesh.h),
 * each described by its own adapter. On a configured network it runs the
 * gateway protocol (core's node_proto) with this image's hooks, shows the
 * link on the LED, and keeps the UTC and the link state nodescale.net reads;
 * the mesh does the rest (on Wi-SUN, the rejoin escalation; on Thread,
 * thrdnet, when the image compiles it). Runs in AppMain.
 */
#pragma once
#include <stdbool.h>
#include <stdint.h>
#include "net_port.h"

// The sets the core reports on the configured network, whatever the stored
// feature mask says (net_mesh_t.sets: thrdnet on Thread, when the image
// compiles it). For dm_core_init().
uint32_t net_core_sets(void);

// Start the configured network and the gateway protocol, and register the
// `net`, `nb` and `utc` commands and each mesh's own. Call from AppMain after
// dm_core_init() and once the coprocessor link is started (app_init.c).
void net_core_init(void);

// Show the network on the LED: nodescale.led's JOINING until the configured
// network is up, then the plain heartbeat. The application may indicate
// something else; a VM restart and the next link change put this back.
void net_core_show_link(void);

// The configured network as app.json's "networks" names it: its mesh's
// net_port_ops_t name ("wisun", "thread"), or "none". Set once net_core_init() has run.
const char *net_core_name(void);

// The link as `net` prints it: "down", "joining", "routing" or "up"
// (net_port.h's states); "down" with no network configured. nodescale.net.state().
// Any task.
const char *net_core_link_name(void);

// Registered with the gateway: it has polled us since our registration, and
// contact has held since (node_proto_is_registered()), as of the last link
// change or network tick (within 5 s). nodescale.net.registered(). Any task.
bool net_core_registered(void);

// The node's UTC, ms since 1970, from the gateway's advertisements filtered
// by core/utc_sync.h; 0 until three consistent samples have synced
// it. Any task.
uint64_t net_core_utc_ms(void);

// Whether net_core_utc_ms() is synced (node.utcSync). Any task.
bool net_core_utc_synced(void);

// The gateway's address, from the advertisement registration followed: what
// the unicast firmware download reads from (core/ota/fw_fetch.h). False until
// a gateway has been heard.
bool net_core_gateway(net_addr_t *out);

// For the meshes' adapters (net_mesh.h), in AppMain.

// Choose the configured mesh's port (net_mesh_t.ops) as the network, show
// the link on the LED and start it, with net_core taking its link changes.
// From the mesh's start(). Returns net_port_init()'s result.
int net_core_attach(void);

// Start the gateway protocol with the core's hooks, once the mesh is
// attached: 0, or -1 (logged).
int net_core_start_gateway_protocol(void);

// Tell the application of a change of registration (nodescale.net), which has no
// event of its own when it lapses: each mesh's tick calls it.
void net_core_publish(void);

// A link state as `net` prints it: "down", "joining", "routing" or "up".
const char *net_core_state_name(net_link_state_t state);

// An EUI-64 as `net` and `nb` print it: AA:BB:...:HH, upper case.
void net_core_print_eui64(const uint8_t eui64[8]);
