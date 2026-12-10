// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

// net_core's mesh table (firmware/net/net_mesh.h) on tables of its own: the
// word `net use` takes matched against each port's name, the NV kind looked
// up, and `net`'s help and usage lines built from the table, byte for byte
// the console's on a board with Wi-SUN and Thread, and on one with Thread
// alone.

#include <assert.h>
#include <stdio.h>
#include <string.h>

#include "net_mesh.h"

static int s_checks;
#define CHECK(c) do { assert(c); s_checks++; } while (0)

static const net_port_ops_t s_wisun_ops = { .name = "wisun" };
static const net_port_ops_t s_thread_ops = { .name = "thread" };
static const net_mesh_t s_wisun = { .ops = &s_wisun_ops, .nv_kind = 1, .net_usage = "deny <mac>|clear" };
static const net_mesh_t s_thread = { .ops = &s_thread_ops, .nv_kind = 2 };

static const net_mesh_t *const s_both[] = { &s_wisun, &s_thread };
static const net_mesh_t *const s_thread_only[] = { &s_thread };

static void use_matches_the_port_name(void)
{
  CHECK(net_mesh_named(s_both, 2, "wisun") == &s_wisun);
  CHECK(net_mesh_named(s_both, 2, "thread") == &s_thread);
  CHECK(net_mesh_named(s_both, 2, "none") == NULL);   // net_core's own word
  CHECK(net_mesh_named(s_both, 2, "WiSUN") == NULL);  // exact, as strcmp was
  CHECK(net_mesh_named(s_both, 2, "wisu") == NULL);
  CHECK(net_mesh_named(s_both, 2, "wisunx") == NULL);
  CHECK(net_mesh_named(s_both, 2, "") == NULL);
  CHECK(net_mesh_named(s_thread_only, 1, "wisun") == NULL);
  CHECK(net_mesh_named(s_thread_only, 1, "thread") == &s_thread);
}

static void kind_names_the_mesh(void)
{
  CHECK(net_mesh_of_kind(s_both, 2, NET_MESH_KIND_NONE) == NULL);
  CHECK(net_mesh_of_kind(s_both, 2, 1) == &s_wisun);
  CHECK(net_mesh_of_kind(s_both, 2, 2) == &s_thread);
  CHECK(net_mesh_of_kind(s_both, 2, 3) == NULL);
  CHECK(net_mesh_of_kind(s_both, 2, 255) == NULL);
  CHECK(net_mesh_of_kind(s_thread_only, 1, 1) == NULL);   // a kind this image does not carry: none
}

static void console_lines(void)
{
  char out[96];
  net_mesh_names(out, sizeof out, s_both, 2);
  CHECK(strcmp(out, "wisun|thread") == 0);
  net_mesh_usage(out, sizeof out, s_both, 2, true);
  CHECK(strcmp(out, "net [use wisun|thread|none | deny <mac>|clear]") == 0);
  net_mesh_usage(out, sizeof out, s_both, 2, false);
  CHECK(strcmp(out, "net [use wisun|thread|none] [deny <mac>|clear]") == 0);

  net_mesh_names(out, sizeof out, s_thread_only, 1);
  CHECK(strcmp(out, "thread") == 0);
  net_mesh_usage(out, sizeof out, s_thread_only, 1, true);
  CHECK(strcmp(out, "net [use thread|none]") == 0);
  net_mesh_usage(out, sizeof out, s_thread_only, 1, false);
  CHECK(strcmp(out, "net [use thread|none]") == 0);

  char small[12];   // truncated, never overrun
  net_mesh_usage(small, sizeof small, s_both, 2, true);
  CHECK(strlen(small) == sizeof small - 1);
  net_mesh_names(small, 4, s_both, 2);
  CHECK(strcmp(small, "wis") == 0);
}

int main(void)
{
  use_matches_the_port_name();
  kind_names_the_mesh();
  console_lines();
  printf("test_net_mesh: %d checks passed\n", s_checks);
  return 0;
}
