// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

// utc_sync.h, the rules one at a time: no time until three consistent
// samples, an outlier rejected once warm, a jump held back until it repeats
// three times, and a held jump forgotten after a good sample; then random
// advertisements.
//
// A product may hold the module to an oracle of its own: built with
// UTC_ORACLE=<folder> (the Makefile), the folder's utc_oracle.h takes every
// advertisement too, and utc_oracle_check() compares its clock with this
// module's after each one. Without one, the rules and the random run check
// this module alone.

#include <assert.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "utc_sync.h"
#ifdef UTC_SYNC_ORACLE
#include "utc_oracle.h"
#endif

static const uint64_t T0 = 1795000000000ULL;   // 2026-11-17, ms since 1970

typedef struct {
  utc_sync_t utc;
  uint64_t now;   // uptime, ms
} rig_t;

// One advertisement carrying @p gw_ms, heard at the rig's uptime, into the
// module and the oracle when there is one.
static utc_sync_event_t feed(rig_t *r, uint64_t gw_ms)
{
  utc_sync_event_t ev = utc_sync_sample(&r->utc, gw_ms, r->now);
  assert(r->utc.synced == (utc_sync_now(&r->utc, r->now) != 0));
#ifdef UTC_SYNC_ORACLE
  utc_oracle_check(&r->utc, gw_ms, r->now);
#endif
  return ev;
}

// An oracle may keep its state in statics with no reset; each scenario runs
// in its own process (main forks by argument).
static void scenario_rules(void)
{
  rig_t r = { .now = 20000 };
  utc_sync_init(&r.utc);
  assert(utc_sync_now(&r.utc, r.now) == 0);

  // Three consistent samples, 10 s apart, a few ms of queueing each.
  assert(feed(&r, T0) == UTC_SYNC_FIRST);
  assert(utc_sync_now(&r.utc, r.now) == 0);
  r.now += 10000;
  assert(feed(&r, T0 + 10000 + 40) == UTC_SYNC_APPLIED);
  assert(utc_sync_now(&r.utc, r.now) == 0);
  r.now += 10000;
  assert(feed(&r, T0 + 20000 - 30) == UTC_SYNC_SYNCED);
  uint64_t utc = utc_sync_now(&r.utc, r.now);
  assert(utc > T0 + 20000 - 100 && utc < T0 + 20000 + 100);

  // A 2 s late advertisement once warm: rejected, the clock unmoved.
  r.now += 10000;
  uint64_t before = utc_sync_now(&r.utc, r.now);
  assert(feed(&r, T0 + 30000 - 2000) == UTC_SYNC_OUTLIER);
  assert(utc_sync_now(&r.utc, r.now) == before);

  // A 60 s jump: held twice, then taken; the clock stays synced throughout.
  for (int i = 0; i < 2; i++) {
    r.now += 10000;
    assert(feed(&r, T0 + (r.now - 20000) + 60000) == UTC_SYNC_HELD);
    assert(r.utc.synced);
  }
  r.now += 10000;
  assert(feed(&r, T0 + (r.now - 20000) + 60000) == UTC_SYNC_RESYNCED);
  assert(utc_sync_now(&r.utc, r.now) == T0 + (r.now - 20000) + 60000);

  // A jump that does not repeat is forgotten after a good sample.
  r.now += 10000;
  assert(feed(&r, T0 + (r.now - 20000) + 60000 + 9000) == UTC_SYNC_HELD);
  r.now += 10000;
  assert(feed(&r, T0 + (r.now - 20000) + 60000) == UTC_SYNC_APPLIED);
  assert(r.utc.resync_pending == 0);
  printf("  ok: synced after three samples, outlier rejected, jump held then taken, held jump forgotten\n");
}

// A gateway whose first advertisements carry an unset clock (1970), then the
// real one: no time until the real one has held for three samples.
static void scenario_gateway_clock_set_late(void)
{
  rig_t r = { .now = 5000 };
  utc_sync_init(&r.utc);
  for (int i = 0; i < 2; i++) {
    feed(&r, 60000 + r.now);
    r.now += 10000;
  }
  assert(!r.utc.synced);
  for (int i = 0; i < 6 && !r.utc.synced; i++) {
    feed(&r, T0 + r.now);
    r.now += 10000;
  }
  assert(r.utc.synced);
  assert(utc_sync_now(&r.utc, r.now) > T0);
  printf("  ok: a gateway's unset clock is never taken for the time\n");
}

// The first advertisement 2 s late (it sat in a queue after the join), every
// later one on time. A filter that only rejected outliers would settle 1.5 s
// behind and reject every good sample from then on; the clock catches up
// within three.
static void scenario_late_first(void)
{
  rig_t r = { .now = 30000 };
  utc_sync_init(&r.utc);
  feed(&r, T0 + r.now - 2000);
  for (int i = 0; i < 12; i++) {   // two minutes of advertisements, 10 s apart
    r.now += 10000;
    feed(&r, T0 + r.now - (uint64_t)(i % 3) * 40);   // a few ms of queueing
  }
  int64_t err = (int64_t)utc_sync_now(&r.utc, r.now) - (int64_t)(T0 + r.now);
#ifdef UTC_SYNC_ORACLE
  utc_oracle_report("after the same two minutes", T0 + r.now);
#endif
  printf("  late first sample: %lld ms off after two minutes\n", (long long)err);
  assert(err > -200 && err < 200);
  printf("  ok: a late first advertisement is caught up, not kept\n");
}

// The gateway's clock stepped forward 2 s (an NTP correction): followed
// within three advertisements, not rejected as outliers.
static void scenario_step_forward(void)
{
  rig_t r = { .now = 30000 };
  utc_sync_init(&r.utc);
  for (int i = 0; i < 6; i++) {
    feed(&r, T0 + r.now);
    r.now += 10000;
  }
  for (int i = 0; i < 4; i++) {
    feed(&r, T0 + r.now + 2000);
    r.now += 10000;
  }
  int64_t err = (int64_t)utc_sync_now(&r.utc, r.now) - (int64_t)(T0 + r.now + 2000);
  printf("  step forward 2 s: %lld ms off after four advertisements\n", (long long)err);
  assert(err > -100 && err < 100);
  printf("  ok: a 2 s step of the gateway's clock is followed\n");
}

// The `utc` statistics: a burst queued during the join (19 s late) is not in
// min and max once the clock syncs; a resync starts them again; `utc clear`
// empties them and leaves the clock alone. This module's own reporting, so no
// oracle (an oracle may count from boot).
static void scenario_stats(void)
{
  utc_sync_t s;
  utc_sync_init(&s);
  uint64_t now = 40000;
  utc_sync_sample(&s, T0 + now, now);
  for (int i = 0; i < 3; i++) {   // the queued burst, back to back
    now += 300;
    utc_sync_sample(&s, T0 + now - 19000, now);
  }
  for (int i = 0; i < 6 && !s.synced; i++) {
    now += 10000;
    utc_sync_sample(&s, T0 + now - (uint64_t)(i % 2) * 30, now);
  }
  assert(s.synced);
  for (int i = 0; i < 4; i++) {
    now += 10000;
    utc_sync_sample(&s, T0 + now - (uint64_t)(i % 3) * 50, now);
  }
  printf("  after sync: min %ld, max %ld over %lu samples\n", (long)s.drift_min_ms,
         (long)s.drift_max_ms, (unsigned long)s.drift_count);
  assert(s.drift_count == 4);
  assert(s.drift_min_ms > -500 && s.drift_max_ms < 500);

  uint64_t before = utc_sync_now(&s, now);
  utc_sync_clear_stats(&s);
  assert(s.drift_count == 0 && s.received == 0 && s.outliers == 0 && s.resyncs == 0);
  assert(utc_sync_now(&s, now) == before && s.synced);
  now += 10000;
  utc_sync_sample(&s, T0 + now, now);
  assert(s.drift_count == 1 && s.received == 1);
  printf("  ok: min and max start at sync, not at the join's queued burst; utc clear keeps the clock\n");
}

// Advertisements queued during a rejoin arrive in a burst, 19 s late and a
// few hundred ms apart. A rule that counted three samples alone would move the
// clock 19 s, and back 20 s later; held to 15 s of the node's time, the burst
// is forgotten at the next good advertisement and the clock never moves.
static void scenario_queued_burst(void)
{
  utc_sync_t s;
  utc_sync_init(&s);
  uint64_t now = 50000;
  for (int i = 0; i < 6; i++) {
    utc_sync_sample(&s, T0 + now, now);
    now += 10000;
  }
  assert(s.synced);
  int64_t worst = 0;
  for (int i = 0; i < 12; i++) {
    if (i < 4) {
      now += 300;   // the burst
      utc_sync_sample(&s, T0 + now - 19000, now);
    } else {
      now += 10000;
      utc_sync_sample(&s, T0 + now, now);
    }
    int64_t err = (int64_t)utc_sync_now(&s, now) - (int64_t)(T0 + now);
    if (err < -worst || err > worst) {
      worst = err < 0 ? -err : err;
    }
  }
  printf("  queued burst: worst error %lld ms, resyncs %lu\n", (long long)worst, (unsigned long)s.resyncs);
  assert(worst < 500 && s.resyncs == 0);

  // A real jump of the gateway's clock, advertised every 10 s: still taken,
  // at the third sample, 20 s after the first.
  for (int i = 0; i < 3; i++) {
    now += 10000;
    utc_sync_sample(&s, T0 + now + 60000, now);
  }
  assert(s.resyncs == 1 && utc_sync_now(&s, now) == T0 + now + 60000);
  printf("  ok: a burst queued during a join never moves the clock; a real jump still does\n");
}

// Random advertisements: jitter, late ones, lost ones, and steps of the
// gateway's clock, against the oracle, when there is one, at every sample.
static void scenario_random(unsigned seed)
{
  srand(seed);
  rig_t r = { .now = 1000 + (uint64_t)(rand() % 100000) };
  utc_sync_init(&r.utc);
  int64_t step = 0;
  for (int i = 0; i < 3000; i++) {
    r.now += 8000 + (uint64_t)(rand() % 12000);
    int roll = rand() % 100;
    if (roll < 2) {
      step += (rand() % 2 ? 1 : -1) * (int64_t)(6000 + rand() % 120000);
    }
    int64_t late = roll < 10 ? rand() % 4000 : rand() % 300;
    feed(&r, (uint64_t)((int64_t)T0 + (int64_t)r.now + step - late));
  }
#ifdef UTC_SYNC_ORACLE
  printf("  ok: seed %u, 3000 samples agree with " UTC_ORACLE_NAME "\n", seed);
#else
  printf("  ok: seed %u, 3000 samples (no oracle to compare)\n", seed);
#endif
}

int main(int argc, char **argv)
{
  // One scenario a process: an oracle's statics may not reset.
  if (argc < 2) {
    fprintf(stderr, "usage: test_utc_sync rules|late|stats|latefirst|stepfwd|burst|random <seed>\n");
    return 2;
  }
  if (strcmp(argv[1], "rules") == 0) {
    scenario_rules();
  } else if (strcmp(argv[1], "late") == 0) {
    scenario_gateway_clock_set_late();
  } else if (strcmp(argv[1], "latefirst") == 0) {
    scenario_late_first();
  } else if (strcmp(argv[1], "stepfwd") == 0) {
    scenario_step_forward();
  } else if (strcmp(argv[1], "stats") == 0) {
    scenario_stats();
  } else if (strcmp(argv[1], "burst") == 0) {
    scenario_queued_burst();
  } else if (strcmp(argv[1], "random") == 0 && argc == 3) {
    scenario_random((unsigned)atoi(argv[2]));
  } else {
    return 2;
  }
  return 0;
}
