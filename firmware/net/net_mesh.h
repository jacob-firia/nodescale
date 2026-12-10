// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/* net_mesh — the meshes an image carries, each described by its adapter.
 *
 * Each mesh's node code (ports/<mesh>/node/) gives net_core one net_mesh_t:
 * its port ops (whose name is the word `net use` takes), the value it stores
 * under NV_KEY_NET_KIND, how it starts when it is the configured network,
 * what it does when it is not, its lines in `net` and `nb`, and its console
 * commands. Each board lists the meshes it carries in a small table file of
 * its own (net_meshes[]); net_core starts the one NV names, and knows none of
 * them by name.
 *
 * The helpers below are pure functions of a table, so the host tests run
 * them on a table of their own (core/tests/test_net_mesh.c).
 */

#ifndef NET_MESH_H
#define NET_MESH_H

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>

#include "net_port_select.h"

#ifdef __cplusplus
extern "C" {
#endif

// What a node joins until `wisun name` or `thread name` stores another. A port
// whose boards join a network of another name by default defines these in its
// image's CMakeLists.txt (a Thread name is at most 16 bytes); the core's own
// is the name deploy/openthread/entrypoint.sh forms a Thread network with when
// OT_NETWORK_NAME is unset.
#ifndef WISUN_DEFAULT_NAME
#define WISUN_DEFAULT_NAME   "NodeScale"
#endif
#ifndef THREAD_DEFAULT_NAME
#define THREAD_DEFAULT_NAME  "NodeScale"
#endif

/** NV_KEY_NET_KIND's value for no network: the factory default. */
#define NET_MESH_KIND_NONE 0u

typedef struct {
  /** The adapter net_port.h forwards to; ops->name is `net use <name>`'s word
   *  and app.json's "networks" entry. */
  const net_port_ops_t *ops;
  /** Its value of NV_KEY_NET_KIND (never NET_MESH_KIND_NONE). */
  uint8_t nv_kind;
  /** The data-model sets the core reports on this mesh (net_core_sets()). */
  uint32_t sets;
  /** Start it, at boot, as the configured network (net_core_attach() and
   *  net_core_start_gateway_protocol() do the shared part). */
  void (*start)(void);
  /** At boot, when another network or none is configured; NULL: nothing. */
  void (*not_chosen)(void);
  /** `net`'s lines of its own, from Name/Link on, before Device. */
  void (*status)(void);
  /** What `net` shows after the link MAC, in parentheses. */
  const char *link_mac;
  /** `nb` on this mesh. */
  void (*neighbors)(void);
  /** A `net` subcommand of its own: true when it took the line. NULL: none. */
  bool (*net_command)(int argc, char *argv[]);
  /** That subcommand's usage, for `net`'s help and usage lines, or NULL. */
  const char *net_usage;
  /** Register its console commands after `net`, and after `utc`; NULL:
   *  none. `help` lists commands in the order they register. */
  void (*commands)(void);
  void (*commands_last)(void);
} net_mesh_t;

/** The meshes this image carries, in the order `net use` lists them: each
 *  board's table file defines them. */
extern const net_mesh_t *const net_meshes[];
extern const size_t net_mesh_count;

/** The mesh `net use` names @p name, or NULL. */
static inline const net_mesh_t *net_mesh_named(const net_mesh_t *const *meshes, size_t n, const char *name)
{
  for (size_t i = 0; i < n; i++) {
    if (strcmp(meshes[i]->ops->name, name) == 0) {
      return meshes[i];
    }
  }
  return NULL;
}

/** The mesh NV_KEY_NET_KIND's @p kind names, or NULL (none, or one this
 *  image does not carry). */
static inline const net_mesh_t *net_mesh_of_kind(const net_mesh_t *const *meshes, size_t n, uint8_t kind)
{
  if (kind == NET_MESH_KIND_NONE) {
    return NULL;
  }
  for (size_t i = 0; i < n; i++) {
    if (meshes[i]->nv_kind == kind) {
      return meshes[i];
    }
  }
  return NULL;
}

/** The meshes' names split by '|' ("wisun|thread"), into @p out. */
static inline void net_mesh_names(char *out, size_t len, const net_mesh_t *const *meshes, size_t n)
{
  size_t at = 0;
  out[0] = '\0';
  for (size_t i = 0; i < n && at < len; i++) {
    at += (size_t)snprintf(&out[at], len - at, "%s%s", i > 0 ? "|" : "", meshes[i]->ops->name);
  }
}

/** `net`'s usage into @p out: its `help` text when @p help ("net [use
 *  wisun|thread|none | deny <mac>|clear]"), else the line a wrong
 *  subcommand prints ("net [use wisun|thread|none] [deny <mac>|clear]"). */
static inline void net_mesh_usage(char *out, size_t len, const net_mesh_t *const *meshes, size_t n, bool help)
{
  char names[64];
  net_mesh_names(names, sizeof names, meshes, n);
  size_t at = (size_t)snprintf(out, len, "net [use %s|none%s", names, help ? "" : "]");
  for (size_t i = 0; i < n && at < len; i++) {
    if (meshes[i]->net_usage != NULL) {
      at += (size_t)snprintf(&out[at], len - at, help ? " | %s" : " [%s]", meshes[i]->net_usage);
    }
  }
  if (help && at < len) {
    (void)snprintf(&out[at], len - at, "]");
  }
}

#ifdef __cplusplus
}
#endif

#endif /* NET_MESH_H */
