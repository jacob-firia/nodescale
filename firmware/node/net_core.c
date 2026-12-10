// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

// The core's network (net_core.h). The meshes are this image's net_meshes[]
// (net_mesh.h); this file names none of them.

#include "net_core.h"
#include "app.h"
#include "app_log.h"
#include "em_core.h"
#include "em_system_generic.h"
#include "cli.h"
#include "dm_core.h"
#include "hex_decode.h"
#include "led_mgr.h"
#include "mfota_rx.h"
#include "net_mesh.h"
#include "net_port.h"
#include "net_port_select.h"
#include "node_proto.h"
#include "utc_sync.h"
#include "nv_keys.h"
#include "nvm3_default.h"
#include "vm.h"
#include "log_ring.h"
#include <stdio.h>
#include <string.h>

// Gateway polls with no advertisement heard before the advertisement socket
// is presumed deaf and rebuilt.
#define MAX_POLLS_WITHOUT_BROADCAST 5

// The LED while the configured network is not up, and once it is
// (nodescale.led's JOINING and OK).
#define LED_JOINING_ON_MS   500
#define LED_JOINING_OFF_MS  500

// `net`'s help text, built from the table at net_core_init().
#define NET_HELP_MAX 96

// The configured network, NULL for none.
static const net_mesh_t *s_mesh;
static net_link_state_t s_link = NET_LINK_DOWN;
static volatile bool s_registered;   // node_proto_is_registered() as last published (publish())
// The node's UTC from the advertisements, held firmly (core/utc_sync.h), and the uptime of the last sample. Written in AppMain,
// read from the VM task too, so both change inside a critical section.
static utc_sync_t s_utc;
static uint64_t s_utc_at_ms;

// The gateway's address, from registration: what the unicast download reads
// from, and how a mesh finds the border router (net_core_gateway()).
static net_addr_t s_gateway;
static bool s_gateway_known;

static const char *mesh_name(const net_mesh_t *mesh)
{
  return mesh != NULL ? mesh->ops->name : "none";
}

const char *net_core_name(void)
{
  return mesh_name(s_mesh);
}

const char *net_core_state_name(net_link_state_t state)
{
  switch (state) {
    case NET_LINK_JOINING: return "joining";
    case NET_LINK_ROUTING: return "routing";
    case NET_LINK_UP:      return "up";
    default:               return "down";
  }
}

// The mesh NV_KEY_NET_KIND names; NULL for none, an unreadable key, or a
// mesh this image does not carry.
static const net_mesh_t *stored_mesh(void)
{
  uint8_t kind = NET_MESH_KIND_NONE;
  if (nvm3_readData(nvm3_defaultHandle, NV_KEY_NET_KIND, &kind, sizeof kind) != ECODE_NVM3_OK) {
    return NULL;
  }
  return net_mesh_of_kind(net_meshes, net_mesh_count, kind);
}

uint32_t net_core_sets(void)
{
  const net_mesh_t *mesh = stored_mesh();
  return mesh != NULL ? mesh->sets : 0U;
}

void net_core_show_link(void)
{
  if (s_mesh == NULL || s_link == NET_LINK_UP) {
    led_mgr_set_pattern(LED_MGR_HEARTBEAT_ON_MS, LED_MGR_HEARTBEAT_OFF_MS);
  } else {
    led_mgr_set_pattern(LED_JOINING_ON_MS, LED_JOINING_OFF_MS);
  }
}

void net_core_print_eui64(const uint8_t eui64[8])
{
  printf("%02X:%02X:%02X:%02X:%02X:%02X:%02X:%02X", eui64[0], eui64[1], eui64[2], eui64[3], eui64[4],
         eui64[5], eui64[6], eui64[7]);
}

// The unit's identity, the same on every mesh: this chip's factory EUI-64,
// high word first, as the USB serial number prints it. On the node that is the
// main SoC's, which is also its Wi-SUN MAC, whichever network runs; on a
// one-chip dev kit, the one SoC's own.
static void device_id(uint8_t id[8])
{
  uint64_t uid = SYSTEM_GetUnique();
  for (size_t i = 0; i < 8; i++) {
    id[i] = (uint8_t)(uid >> (56 - 8 * i));
  }
}

// The gateway's address as node_proto shows it: eight groups of four hex
// digits, uncompressed.
static bool parse_gateway_address(const char *text, net_addr_t *out)
{
  size_t n = 0;
  for (const char *p = text; *p != '\0' && n < 32; p++) {
    if (*p == ':') {
      continue;
    }
    int v = hex_nibble(*p);
    if (v < 0) {
      return false;
    }
    out->bytes[n / 2] = (uint8_t)((n % 2 == 0) ? (v << 4) : (out->bytes[n / 2] | v));
    n++;
  }
  return n == 32;
}

// ---------------------------------------------------------- node_proto hooks

// Each advertisement's clock, into the filter. No time until three
// consistent samples: an application's startup gate and its
// schedule rest on nodescale.sys.utc() being None until then.
static void time_sync(uint64_t utc_ms)
{
  uint64_t at = get_system_time_ms();
  CORE_DECLARE_IRQ_STATE;
  CORE_ENTER_ATOMIC();
  utc_sync_event_t ev = utc_sync_sample(&s_utc, utc_ms, at);
  s_utc_at_ms = at;
  int32_t drift = s_utc.drift_last_ms;
  CORE_EXIT_ATOMIC();
  if (ev == UTC_SYNC_SYNCED) {
    app_log_info("UTC synced from the gateway's advertisements\n");
  } else if (ev == UTC_SYNC_RESYNCED) {
    core_log(APP_LOG_LEVEL_WARNING, "UTC: the gateway's clock moved %ld ms; resynced\n", (long)drift);
  }
}

bool net_core_utc_synced(void)
{
  return s_utc.synced;
}

uint64_t net_core_utc_ms(void)
{
  uint64_t now = get_system_time_ms();
  CORE_DECLARE_IRQ_STATE;
  CORE_ENTER_ATOMIC();
  uint64_t utc = utc_sync_now(&s_utc, now);
  CORE_EXIT_ATOMIC();
  return utc;
}

// The gateway's `cmd`. A command that answers later (`ot`, `ble`, a Python
// command) leaves node_proto's reply pending until its answer, which follows
// what it printed before it deferred.
static uint32_t s_remote_cli_seq;
static uint32_t s_remote_cli_token;

static void run_cli(char *line, char *out, size_t out_len)
{
  uint32_t seq = cli_exec_capture(line, out, out_len);
  if (seq != 0) {
    s_remote_cli_seq = seq;
    s_remote_cli_token = node_proto_cli_defer();
  }
}

static void remote_cli_answer(uint32_t seq, const char *text)
{
  if (seq == s_remote_cli_seq) {
    node_proto_cli_answer(s_remote_cli_token, text);
  }
}

static void gateway_address(const char *address)
{
  s_gateway_known = parse_gateway_address(address, &s_gateway);
}

bool net_core_gateway(net_addr_t *out)
{
  if (s_gateway_known) {
    *out = s_gateway;
  }
  return s_gateway_known;
}

// What nodescale.net reads (net_core_link_name(), net_core_registered()), kept
// here so the VM never calls into node_proto, and a change of either told to
// the application. Registration has no event of its own when it lapses
// (node_proto re-checks it wherever it is read), so each mesh's tick calls
// it too (net_core_publish()).
static void publish(bool changed, bool rejoined)
{
  bool registered = node_proto_is_registered();
  if (registered != s_registered) {
    s_registered = registered;
    changed = true;
  }
  if (changed || rejoined) {
    vm_post_net(rejoined);
  }
}

void net_core_publish(void)
{
  publish(false, false);
}

static void link_changed(net_link_state_t state, bool rejoined, void *ctx)
{
  (void)ctx;
  bool changed = state != s_link;
  if (changed || rejoined) {
    app_log_info("Network: %s%s\n", net_core_state_name(state), rejoined ? " (rejoined)" : "");
  }
  s_link = state;
  net_core_show_link();
  node_proto_link_changed(state, rejoined);
  mfota_rx_link_changed(state, rejoined);
  publish(changed, rejoined);
}

const char *net_core_link_name(void)
{
  return net_core_state_name(s_link);
}

bool net_core_registered(void)
{
  return s_registered;
}

// ----------------------------------------------------------------- commands

static void cmd_net(int argc, char *argv[])
{
  if (argc >= 3 && strcmp(argv[1], "use") == 0) {
    const net_mesh_t *mesh = net_mesh_named(net_meshes, net_mesh_count, argv[2]);
    if (mesh == NULL && strcmp(argv[2], "none") != 0) {
      char names[64];
      net_mesh_names(names, sizeof names, net_meshes, net_mesh_count);
      printf("\r\nnet use %s|none", names);
      return;
    }
    uint8_t kind = mesh != NULL ? mesh->nv_kind : NET_MESH_KIND_NONE;
    Ecode_t ec = nvm3_writeData(nvm3_defaultHandle, NV_KEY_NET_KIND, &kind, sizeof kind);
    if (ec != ECODE_NVM3_OK) {
      printf("\r\nNVM3 write failed (0x%lx)", (unsigned long)ec);
      return;
    }
    printf("\r\nnetwork set to %s; reboot to apply", mesh_name(mesh));
    return;
  }
  for (size_t i = 0; i < net_mesh_count; i++) {
    if (net_meshes[i]->net_command != NULL && net_meshes[i]->net_command(argc, argv)) {
      return;
    }
  }
  if (argc >= 2) {
    char usage[NET_HELP_MAX];
    net_mesh_usage(usage, sizeof usage, net_meshes, net_mesh_count, false);
    printf("\r\n%s", usage);
    return;
  }
  const net_mesh_t *stored = stored_mesh();
  printf("\r\nNetwork: %s", net_core_name());
  if (stored != s_mesh) {
    printf(" (%s after a reboot)", mesh_name(stored));
  }
  if (s_mesh == NULL) {
    return;
  }
  uint8_t eui64[8];
  net_get_eui64(eui64);
  node_proto_stats_t stats;
  node_proto_get_stats(&stats);
  s_mesh->status();
  uint8_t unit[8];
  device_id(unit);
  printf("\r\nDevice:  ");
  net_core_print_eui64(unit);
  printf("\r\nLink MAC: ");
  net_core_print_eui64(eui64);
  printf(" (%s)", s_mesh->link_mac);
  printf("\r\nGateway: %s, %s", stats.gateway_ip[0] ? stats.gateway_ip : "(none heard)",
         stats.confirmed ? "registered" : "not registered");
  printf("\r\nAdverts: %lu, last %lu s ago; last request %lu s ago; socket reopens %lu",
         (unsigned long)stats.adv_count, (unsigned long)(stats.last_update_ms / 1000U),
         (unsigned long)(stats.last_request_ms / 1000U), (unsigned long)stats.adv_socket_reopens);
  uint64_t now = net_core_utc_ms();
  if (now != 0) {
    printf("\r\nUTC:     %llu ms", (unsigned long long)now);
  }
}

static void cmd_nb(int argc, char *argv[])
{
  (void)argc;
  (void)argv;
  if (s_mesh == NULL) {
    char names[64];
    net_mesh_names(names, sizeof names, net_meshes, net_mesh_count);
    printf("\r\nno network (net use %s)", names);
    return;
  }
  s_mesh->neighbors();
}

// --------------------------------------------------------------------- init

int net_core_start_gateway_protocol(void)
{
  const node_proto_hooks_t hooks = {
    .on_time_sync = time_sync,
    .on_gateway_address = gateway_address,
    .on_registered = net_core_publish,
    .on_props_written = dm_core_props_written,
    .on_guards_pending = dm_core_guards_pending,
    .cli_exec = run_cli,
    .device_id = device_id,
    .max_polls_without_broadcast = MAX_POLLS_WITHOUT_BROADCAST,
  };
  cli_on_remote_answer(remote_cli_answer);
  if (node_proto_init(&hooks) != 0) {
    core_log(APP_LOG_LEVEL_ERROR, "ERROR: the gateway protocol did not start\n");
    return -1;
  }
  return 0;
}

int net_core_attach(void)
{
  net_port_select(s_mesh->ops);
  net_core_show_link();
  return net_port_init(link_changed, NULL);
}

// Days since 1970-01-01 to a civil date (Hinnant's days_from_civil, inverted).
static void civil(int64_t days, int *y, unsigned *m, unsigned *d)
{
  days += 719468;
  int64_t era = (days >= 0 ? days : days - 146096) / 146097;
  unsigned doe = (unsigned)(days - era * 146097);
  unsigned yoe = (doe - doe / 1460 + doe / 36524 - doe / 146096) / 365;
  unsigned doy = doe - (365 * yoe + yoe / 4 - yoe / 100);
  unsigned mp = (5 * doy + 2) / 153;
  *d = doy - (153 * mp + 2) / 5 + 1;
  *m = mp < 10 ? mp + 3 : mp - 9;
  *y = (int)(yoe + era * 400) + (*m <= 2);
}

// The gateway's clock, from its advertisements (5.6): its status first, and
// of its statistics the samples, outliers, resyncs and last, min and max drift
// (each sample less the filtered clock).
static void cmd_utc(int argc, char *argv[])
{
  CORE_DECLARE_IRQ_STATE;
  if (argc == 2 && strcmp(argv[1], "clear") == 0) {
    CORE_ENTER_ATOMIC();
    utc_sync_clear_stats(&s_utc);
    CORE_EXIT_ATOMIC();
    printf("\r\nUTC statistics cleared");
    return;
  }
  uint64_t now = net_core_utc_ms();
  CORE_ENTER_ATOMIC();
  utc_sync_t st = s_utc;
  CORE_EXIT_ATOMIC();
  printf("\r\nUTC Time Sync Status:");
  if (now == 0) {
    printf("\r\n  Status:     NOT SYNCED (%lu of %u consistent samples)", (unsigned long)st.samples,
           (unsigned)UTC_SYNC_MIN_SAMPLES);
  } else {
    uint64_t s = now / 1000u;
    int y;
    unsigned mo;
    unsigned d;
    civil((int64_t)(s / 86400u), &y, &mo, &d);
    unsigned sod = (unsigned)(s % 86400u);
    printf("\r\n  Status:     SYNCED");
    printf("\r\n  UTC Time:   %llu.%03u s (epoch), %04d-%02u-%02uT%02u:%02u:%02uZ", (unsigned long long)s,
           (unsigned)(now % 1000u), y, mo, d, sod / 3600u, sod / 60u % 60u, sod % 60u);
    printf("\r\n  Last Sync:  %lu s ago", (unsigned long)((get_system_time_ms() - s_utc_at_ms) / 1000u));
  }
  printf("\r\n\r\nSync Statistics:");
  printf("\r\n  Samples:    %lu", (unsigned long)st.received);
  printf("\r\n  Outliers:   %lu", (unsigned long)st.outliers);
  printf("\r\n  Resyncs:    %lu", (unsigned long)st.resyncs);
  printf("\r\n  Catch-ups:  %lu", (unsigned long)st.catchups);
  if (st.drift_count > 0) {
    printf("\r\n\r\nDrift (ms), %lu samples since sync, resync or clear:", (unsigned long)st.drift_count);
    printf("\r\n  Last:       %ld", (long)st.drift_last_ms);
    printf("\r\n  Min:        %ld", (long)st.drift_min_ms);
    printf("\r\n  Max:        %ld", (long)st.drift_max_ms);
  }
}

void net_core_init(void)
{
  static char net_help[NET_HELP_MAX];
  net_mesh_usage(net_help, sizeof net_help, net_meshes, net_mesh_count, true);
  cli_register("net", cmd_net, net_help);
  for (size_t i = 0; i < net_mesh_count; i++) {
    if (net_meshes[i]->commands != NULL) {
      net_meshes[i]->commands();
    }
  }
  cli_register("nb", cmd_nb, "neighbors");
  cli_register("utc", cmd_utc, "utc [clear]: UTC sync");
  for (size_t i = 0; i < net_mesh_count; i++) {
    if (net_meshes[i]->commands_last != NULL) {
      net_meshes[i]->commands_last();
    }
  }
  s_mesh = stored_mesh();
  app_log_info("Network: %s\n", net_core_name());
  if (s_mesh != NULL) {
    s_mesh->start();
  }
  for (size_t i = 0; i < net_mesh_count; i++) {
    if (net_meshes[i] != s_mesh && net_meshes[i]->not_chosen != NULL) {
      net_meshes[i]->not_chosen();
    }
  }
}
