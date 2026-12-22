// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

// test_net_thread_ot: Thread on a one-chip node (ports/thread/node/
// net_thread_ot.c) against a stand-in for OpenThread (host/ot_fake.h), with
// AppMain's queue and timers driven by hand. The receive ring: datagrams reach
// the endpoint in order, one too many or too long is dropped, and the ring
// empties again after AppMain's queue refused its drain while it filled. The
// join by name: the strongest network of the name, and a network found that
// does not start scanned for again. `nb`: the table the console parses.
// Built with NODESCALE_SECURE_BUILD it holds the other rule: a network name
// alone starts nothing. Each case runs in a process of its own, since the
// file keeps its state in statics, as on the node.

#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/wait.h>
#include <unistd.h>

#include "app.h"
#include "net_thread_link.h"
#include "net_thread_ot.h"
#include "ot_fake.h"

#define CHECK(cond)                                                     \
  do {                                                                  \
    if (!(cond)) {                                                      \
      fprintf(stderr, "%s:%d: CHECK failed: %s\n", __FILE__, __LINE__, #cond); \
      exit(1);                                                          \
    }                                                                   \
  } while (0)

void sl_ot_create_instance(void);   // the SDK's sl_ot_init() calls it

// ---- AppMain ----

#define QUEUE 8
static AppEvent_t s_queue[QUEUE];
static int s_queued;
static bool s_queue_full;           // refuses every post
static AppEvent_t s_delayed;        // the last delayed post
static int s_delays;

bool post_event_handler(AppEventHandler_t func, void *arg)
{
  if (s_queue_full || s_queued == QUEUE) {
    return false;
  }
  s_queue[s_queued++] = (AppEvent_t){ func, arg };
  return true;
}

void post_event_handler_delayed(AppEventHandler_t func, void *arg, uint32_t delay_ms)
{
  (void)delay_ms;
  s_delayed = (AppEvent_t){ func, arg };
  s_delays++;
}

static void run_queue(void)
{
  while (s_queued > 0) {
    AppEvent_t e = s_queue[0];
    memmove(&s_queue[0], &s_queue[1], (size_t)--s_queued * sizeof s_queue[0]);
    e.func(e.arg);
  }
}

app_timer_t register_periodic_event(PeriodicEventHandler_t handler, uint32_t period_ms)
{
  (void)handler;
  (void)period_ms;
  return (app_timer_t)&s_queue;
}

uint64_t get_system_time_ms(void)
{
  return 1000;
}

// ---- OpenThread ----

struct otInstance { int unused; };
struct otMessage { const uint8_t *data; uint16_t offset, len; };

static otInstance s_ot;
static int s_locked;
static otDeviceRole s_role;
static otUdpReceive s_udp_rx;
static void *s_udp_ctx;
static otHandleActiveScanResult s_scan_cb;
static int s_discovers;
static otError s_enable_err;
static bool s_enabled;
static otOperationalDataset s_active;
static int s_datasets_set;
static const otNeighborInfo *s_neighbors;
static int s_neighbor_count;

void sl_ot_rtos_acquire_stack_mutex(void) { CHECK(s_locked == 0); s_locked++; }
void sl_ot_rtos_release_stack_mutex(void) { CHECK(s_locked == 1); s_locked--; }

otInstance *otInstanceInitSingle(void) { return &s_ot; }
otError otSetStateChangedCallback(otInstance *i, void (*cb)(otChangedFlags, void *), void *ctx)
{
  (void)i; (void)cb; (void)ctx;
  return OT_ERROR_NONE;
}
bool otIp6IsEnabled(otInstance *i) { (void)i; return true; }
otError otIp6SetEnabled(otInstance *i, bool on) { (void)i; (void)on; return OT_ERROR_NONE; }
bool otIp6IsAddressEqual(const otIp6Address *a, const otIp6Address *b) { return memcmp(a, b, sizeof *a) == 0; }

otError otDatasetGetActive(otInstance *i, otOperationalDataset *ds) { (void)i; (void)ds; return OT_ERROR_NOT_FOUND; }
otError otDatasetSetActive(otInstance *i, const otOperationalDataset *ds)
{
  (void)i;
  s_active = *ds;
  s_datasets_set++;
  return OT_ERROR_NONE;
}
otError otDatasetSetActiveTlvs(otInstance *i, const otOperationalDatasetTlvs *tlvs)
{
  (void)i; (void)tlvs;
  s_datasets_set++;
  return OT_ERROR_NONE;
}

uint32_t otLinkGetFrameCounter(otInstance *i) { (void)i; return 0; }
void otLinkGetFactoryAssignedIeeeEui64(otInstance *i, otExtAddress *out) { (void)i; memset(out, 0, sizeof *out); }
const otExtAddress *otLinkGetExtendedAddress(otInstance *i) { static otExtAddress a; (void)i; return &a; }
void otPlatRadioSetMacFrameCounterIfLarger(otInstance *i, uint32_t counter) { (void)i; (void)counter; }
int8_t otPlatRadioGetReceiveSensitivity(otInstance *i) { (void)i; return -100; }
otError otPlatRadioSetTransmitPower(otInstance *i, int8_t dbm) { (void)i; (void)dbm; return OT_ERROR_NONE; }
otError otPlatRadioGetTransmitPower(otInstance *i, int8_t *dbm) { (void)i; (void)dbm; return OT_ERROR_FAILED; }

otDeviceRole otThreadGetDeviceRole(otInstance *i) { (void)i; return s_role; }
otError otThreadSetEnabled(otInstance *i, bool on)
{
  (void)i;
  if (on && s_enable_err != OT_ERROR_NONE) {
    return s_enable_err;
  }
  s_enabled = on;
  return OT_ERROR_NONE;
}
otError otThreadSetLinkMode(otInstance *i, otLinkModeConfig mode) { (void)i; (void)mode; return OT_ERROR_NONE; }
otError otThreadSetRouterEligible(otInstance *i, bool eligible) { (void)i; (void)eligible; return OT_ERROR_NONE; }
otError otThreadDiscover(otInstance *i, uint32_t mask, uint16_t pan, bool joiner, bool eui_filter,
                         otHandleActiveScanResult cb, void *ctx)
{
  (void)i; (void)mask; (void)pan; (void)joiner; (void)eui_filter; (void)ctx;
  s_scan_cb = cb;
  s_discovers++;
  return OT_ERROR_NONE;
}
uint8_t otThreadGetMaxRouterId(otInstance *i) { (void)i; return 62; }
otError otThreadGetRouterInfo(otInstance *i, uint16_t id, otRouterInfo *out) { (void)i; (void)id; (void)out; return OT_ERROR_NOT_FOUND; }
otError otThreadGetParentInfo(otInstance *i, otRouterInfo *out) { (void)i; (void)out; return OT_ERROR_NOT_FOUND; }
otError otThreadGetParentAverageRssi(otInstance *i, int8_t *rssi) { (void)i; (void)rssi; return OT_ERROR_NOT_FOUND; }
otError otThreadGetLeaderRloc(otInstance *i, otIp6Address *out) { (void)i; (void)out; return OT_ERROR_NOT_FOUND; }
uint16_t otThreadGetRloc16(otInstance *i) { (void)i; return 0x1400; }
otError otThreadGetNextNeighborInfo(otInstance *i, otNeighborInfoIterator *it, otNeighborInfo *out)
{
  (void)i;
  CHECK(s_locked == 1);
  if (*it >= s_neighbor_count) {
    return OT_ERROR_NOT_FOUND;
  }
  *out = s_neighbors[(*it)++];
  return OT_ERROR_NONE;
}
otError otThreadGetNextCacheEntry(otInstance *i, otCacheEntryInfo *out, otCacheEntryIterator *it) { (void)i; (void)out; (void)it; return OT_ERROR_NOT_FOUND; }
void otThreadGetNextHopAndPathCost(otInstance *i, uint16_t dest, uint16_t *next_hop, uint8_t *cost) { (void)i; (void)dest; (void)next_hop; (void)cost; }

otError otUdpOpen(otInstance *i, otUdpSocket *sock, otUdpReceive cb, void *ctx)
{
  (void)i; (void)sock;
  s_udp_rx = cb;
  s_udp_ctx = ctx;
  return OT_ERROR_NONE;
}
otError otUdpBind(otInstance *i, otUdpSocket *sock, const otSockAddr *name, int netif) { (void)i; (void)sock; (void)name; (void)netif; return OT_ERROR_NONE; }
otError otUdpClose(otInstance *i, otUdpSocket *sock) { (void)i; (void)sock; return OT_ERROR_NONE; }
otError otUdpSend(otInstance *i, otUdpSocket *sock, otMessage *msg, const otMessageInfo *info) { (void)i; (void)sock; (void)msg; (void)info; return OT_ERROR_FAILED; }
otMessage *otUdpNewMessage(otInstance *i, const void *settings) { (void)i; (void)settings; return NULL; }
uint16_t otMessageGetOffset(const otMessage *m) { return m->offset; }
uint16_t otMessageGetLength(const otMessage *m) { return m->len; }
uint16_t otMessageRead(const otMessage *m, uint16_t offset, void *buf, uint16_t len)
{
  memcpy(buf, m->data + offset, len);
  return len;
}
otError otMessageAppend(otMessage *m, const void *buf, uint16_t len) { (void)m; (void)buf; (void)len; return OT_ERROR_FAILED; }
void otMessageFree(otMessage *m) { (void)m; }

// ---- The receive ring ----

static uint8_t s_got[16];
static int s_got_count;

static void got(net_udp_t udp, const net_addr_t *src, uint16_t src_port, const uint8_t *data, size_t len,
                int hop_limit, void *ctx)
{
  (void)udp; (void)ctx;
  CHECK(len == 2 && data[1] == 0xA5 && src->bytes[15] == 7 && src_port == 5683 && hop_limit == 64);
  CHECK(s_got_count < (int)sizeof s_got);
  s_got[s_got_count++] = data[0];
}

// A datagram of @p len bytes, its first @p id, from the stack task.
static void arrive(uint8_t id, uint16_t len)
{
  static uint8_t bytes[4096];
  otMessageInfo info = { .mPeerPort = 5683, .mHopLimit = 64 };
  info.mPeerAddr.mFields.m8[15] = 7;
  bytes[8] = id;   // past a UDP header, as OpenThread hands it over
  bytes[9] = 0xA5;
  otMessage m = { bytes, 8, (uint16_t)(8 + len) };
  s_udp_rx(s_udp_ctx, &m, &info);
}

static uint32_t s_dropped;
static void read_dropped(const net_thread_link_state_t *st, void *ctx) { (void)ctx; s_dropped = st->rx_dropped; }
static uint32_t dropped(void)
{
  net_thread_link_read_state(NULL, read_dropped, NULL);
  return s_dropped;
}

static void open_endpoint(void)
{
  sl_ot_create_instance();
  CHECK(net_thread_link_port.udp_open(5683, 64, got, NULL) != NULL);
}

static void case_ring(void)
{
  open_endpoint();
  arrive(1, 2);
  arrive(2, 2);
  arrive(3, 2);             // the ring holds two
  CHECK(s_queued == 1);     // one drain for both
  run_queue();
  CHECK(s_got_count == 2 && s_got[0] == 1 && s_got[1] == 2);
  arrive(4, 1281);          // longer than a datagram may be
  arrive(5, 2);
  run_queue();
  CHECK(s_got_count == 3 && s_got[2] == 5);
  CHECK(dropped() == 2);
}

static void case_ring_after_full_queue(void)
{
  open_endpoint();
  s_queue_full = true;      // AppMain's queue takes nothing while the ring fills
  arrive(1, 2);
  arrive(2, 2);
  CHECK(s_queued == 0);
  s_queue_full = false;
  arrive(3, 2);             // dropped, but it gets the two before it read
  run_queue();
  CHECK(s_got_count == 2 && s_got[0] == 1 && s_got[1] == 2);
  arrive(4, 2);
  run_queue();
  CHECK(s_got_count == 3 && s_got[2] == 4);
  CHECK(dropped() == 1);
}

// ---- `nb` ----

static void case_neighbors(void)
{
  static const otNeighborInfo table[] = {
    { .mExtAddress = { { 2, 0, 0, 0, 0, 0, 0, 1 } }, .mAge = 1, .mRloc16 = 0x1400, .mLinkQualityIn = 3,
      .mAverageRssi = -56, .mLastRssi = -57, .mVersion = 5, .mRxOnWhenIdle = true, .mFullThreadDevice = true,
      .mFullNetworkData = true },
    { .mExtAddress = { { 2, 0, 0, 0, 0, 0, 0, 0xab } }, .mAge = 11, .mRloc16 = 0xe001, .mLinkQualityIn = 2,
      .mAverageRssi = -35, .mLastRssi = -35, .mVersion = 5, .mIsChild = true },
  };
  // OpenThread's `neighbor table`, as neighbors.test.ts holds it.
  static const char want[] =
      "\r\n| Role | RLOC16 | Age | Avg RSSI | Last RSSI | LQ In |R|D|N| Extended MAC     | Version |"
      "\r\n+------+--------+-----+----------+-----------+-------+-+-+-+------------------+---------+"
      "\r\n|   R  | 0x1400 |   1 |      -56 |       -57 |     3 |1|1|1| 0200000000000001 |       5 |"
      "\r\n|   C  | 0xe001 |  11 |      -35 |       -35 |     2 |0|0|0| 02000000000000ab |       5 |";
  sl_ot_create_instance();
  s_neighbors = table;
  s_neighbor_count = 2;
  fflush(stdout);
  FILE *f = tmpfile();
  int saved = dup(STDOUT_FILENO);
  CHECK(f != NULL && saved >= 0 && dup2(fileno(f), STDOUT_FILENO) >= 0);
  net_thread_ot_neighbors();
  fflush(stdout);
  dup2(saved, STDOUT_FILENO);
  close(saved);
  rewind(f);
  char out[1024];
  size_t n = fread(out, 1, sizeof out - 1, f);
  out[n] = '\0';
  fclose(f);
  CHECK(strcmp(out, want) == 0);
}

// ---- Joining ----

static int start_by_name(void)
{
  const net_thread_link_config_t cfg = { .network_name = "mesh-a" };
  sl_ot_create_instance();
  net_thread_link_configure(&cfg);
  return net_thread_link_port.init(NULL, NULL);
}

#if defined(NODESCALE_SECURE_BUILD)

static void case_name_alone(void)
{
  CHECK(start_by_name() != 0);
  run_queue();
  CHECK(s_discovers == 0 && s_datasets_set == 0 && !s_enabled);
}

#else

static void hear(const char *name, uint16_t pan, int8_t rssi)
{
  otActiveScanResult r = { .mPanId = pan, .mChannel = 15, .mRssi = rssi };
  snprintf(r.mNetworkName.m8, sizeof r.mNetworkName.m8, "%s", name);
  s_scan_cb(&r, NULL);
}

static void case_join_by_name(void)
{
  CHECK(start_by_name() == 0);
  CHECK(s_discovers == 1);
  hear("mesh-b", 1, -20);
  hear("mesh-a", 2, -70);
  hear("mesh-a", 3, -50);
  hear("mesh-a", 4, -60);
  s_scan_cb(NULL, NULL);    // the scan ended
  run_queue();
  CHECK(s_datasets_set == 1 && s_active.mPanId == 3 && s_enabled && s_delays == 0);
}

static void case_join_retried(void)
{
  CHECK(start_by_name() == 0);
  hear("mesh-a", 2, -70);
  s_enable_err = OT_ERROR_FAILED;
  s_scan_cb(NULL, NULL);
  run_queue();
  CHECK(!s_enabled && s_delays == 1);
  s_enable_err = OT_ERROR_NONE;
  s_delayed.func(s_delayed.arg);
  CHECK(s_discovers == 2);
  hear("mesh-a", 2, -70);
  s_scan_cb(NULL, NULL);
  run_queue();
  CHECK(s_enabled && s_delays == 1);
}

#endif

static const struct { const char *name; void (*run)(void); } CASES[] = {
  { "ring", case_ring },
  { "ring after a full queue", case_ring_after_full_queue },
  { "neighbors", case_neighbors },
#if defined(NODESCALE_SECURE_BUILD)
  { "a name alone", case_name_alone },
#else
  { "join by name", case_join_by_name },
  { "join retried", case_join_retried },
#endif
};

int main(void)
{
  int failed = 0;
  for (size_t i = 0; i < sizeof CASES / sizeof CASES[0]; i++) {
    fflush(stdout);
    pid_t pid = fork();
    if (pid == 0) {
      CASES[i].run();
      exit(0);
    }
    int status = 1;
    if (pid < 0 || waitpid(pid, &status, 0) != pid || !WIFEXITED(status) || WEXITSTATUS(status) != 0) {
      printf("FAIL: %s\n", CASES[i].name);
      failed++;
    }
  }
#if defined(NODESCALE_SECURE_BUILD)
  printf("net_thread_ot (secure): %s\n", failed == 0 ? "ok" : "FAILED");
#else
  printf("net_thread_ot: %s\n", failed == 0 ? "ok" : "FAILED");
#endif
  return failed != 0;
}
