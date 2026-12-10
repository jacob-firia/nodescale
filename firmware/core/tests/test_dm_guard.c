// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

// Host test for guarded groups: a gateway write the application approves
// before it takes effect (nodescale.dm.validate, TheoryOfOps.md 5.5).
//
//   make -C firmware/core/tests
//
// The real engine (data_model.c, dm_schema.c) against the reference node's
// generated data model, with calpt (tests/host/schemas.py) registered: a calibration
// point's four values (keys 2 to 5) as the guarded group, a setting
// outside it (limit, key 6). The application's side (the VM's callback) is the
// test itself: it reads the pending candidate and answers with a verdict, as
// modnodescale_dm.c does through AppMain. Writes arrive as the gateway's do, CBOR
// through data_model_process_args().
#include <math.h>
#include <stdio.h>
#include <string.h>

#include "data_model.h"
#include "features.h"
#include "schemas.h"
#include "qcbor/qcbor_spiffy_decode.h"

extern uint64_t core_host_uptime_ms;

static int g_failed = 0;
static int g_ran = 0;

#define CHECK(cond, name)                                        \
  do {                                                           \
    g_ran++;                                                     \
    if (!(cond)) {                                               \
      g_failed++;                                                \
      printf("FAIL %s:%d  %s\n", __FILE__, __LINE__, (name));    \
    }                                                            \
  } while (0)

enum { REF1 = 2, PA1 = 3, PB1 = 4, PC1 = 5, LIMIT = 6, LABEL = 7, CMD = 8, LEVEL = 1 };

// ------------------------------------------------------------------ helpers

static const feature_set_t *reg(const uint8_t *blob, size_t len)
{
  const feature_set_t *fs = NULL;
  dm_reg_result_t r;
  const char *why = NULL;
  if (data_model_register(blob, len, false, &fs, &r, &why) != 0) {
    printf("  register failed: %s\n", why);
    return NULL;
  }
  return fs;
}

static size_t idx(const feature_set_t *fs, int key)
{
  const prop_descriptor_t *p = data_model_find_prop(fs, key);
  return (size_t)(p - fs->props);
}

static uint64_t bit(const feature_set_t *fs, int key)
{
  return 1ULL << idx(fs, key);
}

static uint64_t point(const feature_set_t *fs)
{
  return bit(fs, REF1) | bit(fs, PA1) | bit(fs, PB1) | bit(fs, PC1);
}

static float fval(const feature_set_t *fs, int key)
{
  return *(const float *)data_model_value(fs, data_model_find_prop(fs, key));
}

static uint32_t slot_bit(const feature_set_t *fs)
{
  return 1UL << data_model_index(fs);
}

// One desired value of a poll.
typedef struct {
  int64_t set;
  int64_t prop;
  bool is_float;
  double f;
  int64_t i;
} w_t;

#define WF(s, p, v) { (s), (p), true, (v), 0 }
#define WI(s, p, v) { (s), (p), false, 0, (v) }

// A gateway get carrying @p n desired values, consecutive ones of a set in
// one map, as the gateway's are.
static int poll(const w_t *w, size_t n)
{
  uint8_t buf[256];
  QCBOREncodeContext e;
  UsefulBufC args;
  QCBOREncode_Init(&e, (UsefulBuf){ buf, sizeof buf });
  QCBOREncode_OpenArray(&e);
  QCBOREncode_OpenMap(&e);
  for (size_t k = 0; k < n; k++) {
    if (k == 0 || w[k].set != w[k - 1].set) {
      if (k != 0) {
        QCBOREncode_CloseMap(&e);
      }
      QCBOREncode_OpenMapInMapN(&e, w[k].set);
    }
    if (w[k].is_float) {
      QCBOREncode_AddFloatToMapN(&e, w[k].prop, (float)w[k].f);
    } else {
      QCBOREncode_AddInt64ToMapN(&e, w[k].prop, w[k].i);
    }
  }
  if (n != 0) {
    QCBOREncode_CloseMap(&e);
  }
  QCBOREncode_CloseMap(&e);
  QCBOREncode_CloseArray(&e);
  if (QCBOREncode_Finish(&e, &args) != QCBOR_SUCCESS) {
    return -2;
  }
  QCBORDecodeContext d;
  QCBORDecode_Init(&d, args, QCBOR_DECODE_MODE_NORMAL);
  uint64_t targeted[DM_MAX_SETS];
  return data_model_process_args(&d, targeted);
}

static int write_ref1(double v)
{
  w_t w[] = { WF(KEY_CALPT, REF1, v) };
  return poll(w, 1);
}

// app.wrRefused: the refused set's key, the code, a sequence number.
static uint32_t wr_refused(void)
{
  const feature_set_t *app = data_model_find(FEATURE_KEY_APP);
  for (size_t i = 0; i < app->prop_count; i++) {
    if (strcmp(app->props[i].cbor_name, "wrRefused") == 0) {
      return *(const uint32_t *)data_model_value(app, &app->props[i]);
    }
  }
  return 0xFFFFFFFFu;
}

#define WR_KEY(w)  ((w) >> 24)
#define WR_CODE(w) (((w) >> 16) & 0xFFu)
#define WR_SEQ(w)  ((w) & 0xFFFFu)

// The pending generation of @p g, or 0 when nothing is pending.
static uint32_t pending_gen(int g)
{
  const feature_set_t *fs;
  uint64_t props;
  uint32_t gen;
  return data_model_guard_pending(g, &fs, &props, &gen) ? gen : 0;
}

// Fresh state for each test: calpt registered alone, its point guarded.
static const feature_set_t *setup(int *g)
{
  data_model_clear_registered();
  (void)data_model_take_written_mask();
  (void)data_model_take_guard_mask();
  const feature_set_t *fs = reg(CALPT_SCHEMA, sizeof CALPT_SCHEMA);
  const char *why = NULL;
  *g = fs ? data_model_guard_add(fs, point(fs), &why) : -1;
  if (*g < 0 && why) {
    printf("  guard_add failed: %s\n", why);
  }
  return fs;
}

// -------------------------------------------------------------------- tests

static void test_add_rules(void)
{
  int g;
  const feature_set_t *fs = setup(&g);
  CHECK(fs != NULL && g >= 0, "a calibration point of RW_NV floats is guarded");
  if (fs == NULL || g < 0) {
    return;
  }
  const char *why;
  why = NULL;
  CHECK(data_model_guard_add(fs, point(fs), &why) == g, "the same group again is the same guard");
  why = NULL;
  CHECK(data_model_guard_add(fs, bit(fs, LEVEL), &why) < 0 && why, "a read-only property is refused");
  why = NULL;
  CHECK(data_model_guard_add(fs, bit(fs, CMD), &why) < 0 && why, "an RW command, not NV, is refused");
  why = NULL;
  CHECK(data_model_guard_add(fs, bit(fs, LABEL), &why) < 0 && why, "text is not a scalar: refused");
  why = NULL;
  CHECK(data_model_guard_add(fs, bit(fs, REF1) | bit(fs, LIMIT), &why) < 0 && why,
        "a property already in a guard is refused");
  why = NULL;
  CHECK(data_model_guard_add(fs, 0, &why) < 0 && why, "an empty group is refused");
  why = NULL;
  CHECK(data_model_guard_add(fs, 1ULL << fs->prop_count, &why) < 0 && why,
        "a bit past the set's properties is refused");
  why = NULL;
  CHECK(data_model_guard_add(data_model_find(FEATURE_KEY_NODE), 1, &why) < 0 && why,
        "a core set is refused");
  CHECK(data_model_guard_add(fs, bit(fs, LIMIT), &why) >= 0, "a second group of the set");
  dm_stats_t before;
  data_model_stats(&before);
  CHECK(before.pool_used > 0, "held values come from the pool");
}

static void test_staged_not_live(void)
{
  int g;
  const feature_set_t *fs = setup(&g);
  CHECK(write_ref1(10.0) == 0, "the poll decodes");
  CHECK(fval(fs, REF1) == 0.0f, "a write to the group is held, not live");
  CHECK((data_model_take_written_mask() & slot_bit(fs)) == 0, "and is not written yet");
  CHECK(data_model_take_guard_mask() == (1UL << g), "the application is to be asked");
  CHECK(pending_gen(g) != 0, "under a generation");
  const void *v = data_model_guard_value(g, idx(fs, REF1));
  CHECK(v != NULL && *(const float *)v == 10.0f, "the candidate holds the write");
  v = data_model_guard_value(g, idx(fs, PA1));
  CHECK(v != NULL && *(const float *)v == 0.0f, "and the live values of the rest of the group");
  CHECK(data_model_guard_value(g, idx(fs, LIMIT)) == NULL, "a property outside the group is not in it");
}

static void test_accept_commits(void)
{
  int g;
  const feature_set_t *fs = setup(&g);
  w_t w[] = { WF(KEY_CALPT, REF1, 12.5), WF(KEY_CALPT, PA1, 0.1),
              WF(KEY_CALPT, PB1, 0.2), WF(KEY_CALPT, PC1, 0.97) };
  (void)poll(w, 4);
  (void)data_model_take_guard_mask();
  uint32_t gen = pending_gen(g);
  CHECK(data_model_guard_verdict(g, gen, 0), "the application accepts");
  CHECK(fval(fs, REF1) == 12.5f && fval(fs, PA1) == 0.1f && fval(fs, PB1) == 0.2f
        && fval(fs, PC1) == 0.97f, "the whole group becomes live");
  CHECK(data_model_take_written_mask() == slot_bit(fs), "the set is written: NV commits, on_written runs");
  CHECK(pending_gen(g) == 0, "nothing is pending");
  CHECK(!data_model_guard_verdict(g, gen, 0), "a second verdict for it is dropped");
}

static void test_refuse_keeps_old_and_remembers(void)
{
  int g;
  const feature_set_t *fs = setup(&g);
  uint32_t before = wr_refused();
  (void)write_ref1(20.0);
  (void)data_model_take_guard_mask();
  CHECK(data_model_guard_verdict(g, pending_gen(g), 5), "the application refuses, code 5");
  CHECK(fval(fs, REF1) == 0.0f, "the old value stays");
  CHECK((data_model_take_written_mask() & slot_bit(fs)) == 0, "nothing is written");
  uint32_t w = wr_refused();
  CHECK(WR_KEY(w) == KEY_CALPT && WR_CODE(w) == 5 && WR_SEQ(w) == (uint16_t)(WR_SEQ(before) + 1),
        "app.wrRefused names the set and the code, its sequence moved on");

  // The gateway re-sends its desired value on the next poll.
  (void)write_ref1(20.0);
  CHECK(data_model_take_guard_mask() == 0 && pending_gen(g) == 0,
        "the same candidate is refused again without asking");
  CHECK(fval(fs, REF1) == 0.0f && wr_refused() == w, "nothing changes, app.wrRefused included");

  (void)write_ref1(21.0);
  CHECK(data_model_take_guard_mask() == (1UL << g), "a different candidate is asked about");
}

static void test_error_remembered(void)
{
  int g;
  const feature_set_t *fs = setup(&g);
  (void)write_ref1(22.0);
  (void)data_model_take_guard_mask();
  CHECK(data_model_guard_verdict(g, pending_gen(g), DM_REFUSED_ERROR), "the callback raised");
  (void)write_ref1(22.0);
  CHECK(data_model_take_guard_mask() == 0 && WR_CODE(wr_refused()) == DM_REFUSED_ERROR,
        "an error is remembered as a refusal is");
  CHECK(fval(fs, REF1) == 0.0f, "and nothing is applied");
}

static void test_busy_not_remembered(void)
{
  int g;
  const feature_set_t *fs = setup(&g);
  core_host_uptime_ms = 1000;
  (void)write_ref1(30.0);
  (void)data_model_take_guard_mask();
  uint32_t gen = pending_gen(g);
  core_host_uptime_ms = 1000 + DM_GUARD_ANSWER_MS - 1;
  data_model_guard_tick(core_host_uptime_ms);
  CHECK(pending_gen(g) == gen, "under 2 s it waits");
  core_host_uptime_ms = 1000 + DM_GUARD_ANSWER_MS;
  data_model_guard_tick(core_host_uptime_ms);
  CHECK(pending_gen(g) == 0 && WR_CODE(wr_refused()) == DM_REFUSED_BUSY,
        "at 2 s it is refused busy");
  CHECK(fval(fs, REF1) == 0.0f, "and nothing applied");
  CHECK(!data_model_guard_verdict(g, gen, 0), "a late answer is dropped");
  CHECK(fval(fs, REF1) == 0.0f, "still nothing applied");
  (void)write_ref1(30.0);
  CHECK(data_model_take_guard_mask() == (1UL << g), "busy is not remembered: the resend is asked");
}

static void test_no_app_not_remembered(void)
{
  int g;
  const feature_set_t *fs = setup(&g);
  (void)write_ref1(40.0);
  (void)data_model_take_guard_mask();
  data_model_guards_disarm();   // the application's soft restart
  CHECK(pending_gen(g) == 0 && WR_CODE(wr_refused()) == DM_REFUSED_NO_APP,
        "a pending candidate is refused when the application stops");
  (void)write_ref1(40.0);
  CHECK(data_model_take_guard_mask() == 0 && WR_CODE(wr_refused()) == DM_REFUSED_NO_APP,
        "with no application armed, a write is refused at once");
  CHECK(fval(fs, REF1) == 0.0f, "and never applied");
  const char *why;
  CHECK(data_model_guard_add(fs, point(fs), &why) == g, "the new application arms the same guard");
  (void)write_ref1(40.0);
  CHECK(data_model_take_guard_mask() == (1UL << g), "no-app is not remembered: the resend is asked");
}

static void test_outside_group_commits(void)
{
  int g;
  const feature_set_t *fs = setup(&g);
  w_t w[] = { WF(KEY_CALPT, REF1, 50.0), WI(KEY_CALPT, LIMIT, 7) };
  (void)poll(w, 2);
  CHECK(*(const uint16_t *)data_model_value(fs, data_model_find_prop(fs, LIMIT)) == 7,
        "a property outside every group applies at once");
  CHECK(data_model_take_written_mask() == slot_bit(fs), "and the set is written for it");
  CHECK(fval(fs, REF1) == 0.0f && data_model_take_guard_mask() == (1UL << g),
        "while the group's write in the same poll is held");
}

static void test_mixed_poll_other_set(void)
{
  int g;
  const feature_set_t *fs = setup(&g);
  const feature_set_t *probe = reg(PROBE_SCHEMA, sizeof PROBE_SCHEMA);
  CHECK(probe != NULL, "a second application set");
  if (probe == NULL) {
    return;
  }
  w_t w[] = { WI(KEY_ENVSNS, 2, 300), WF(KEY_CALPT, REF1, 60.0) };
  (void)poll(w, 2);
  CHECK(*(const uint16_t *)data_model_value(probe, data_model_find_prop(probe, 2)) == 300,
        "the other set's write commits at once");
  CHECK(data_model_take_written_mask() == slot_bit(probe), "only the other set is written");
  CHECK(fval(fs, REF1) == 0.0f && data_model_take_guard_mask() == (1UL << g), "the group's is held");
}

static void test_stale_verdict_dropped(void)
{
  int g;
  const feature_set_t *fs = setup(&g);
  (void)write_ref1(70.0);
  (void)data_model_take_guard_mask();
  uint32_t first = pending_gen(g);
  (void)write_ref1(71.0);
  uint32_t second = pending_gen(g);
  CHECK(second != 0 && second != first, "a new write while one waits replaces it");
  CHECK(data_model_take_guard_mask() == (1UL << g), "and is asked about");
  CHECK(!data_model_guard_verdict(g, first, 0), "the first's verdict is stale: dropped");
  CHECK(fval(fs, REF1) == 0.0f, "nothing applied by it");
  CHECK(data_model_guard_verdict(g, second, 0) && fval(fs, REF1) == 71.0f, "the second's applies");
}

static void test_resend_while_pending(void)
{
  int g;
  setup(&g);
  (void)write_ref1(80.0);
  (void)data_model_take_guard_mask();
  uint32_t gen = pending_gen(g);
  (void)write_ref1(80.0);   // the gateway's next poll, before the answer
  CHECK(pending_gen(g) == gen && data_model_take_guard_mask() == 0,
        "the same candidate again keeps the one waiting, not asked twice");
}

static void test_unchanged_applies_without_asking(void)
{
  int g;
  const feature_set_t *fs = setup(&g);
  (void)write_ref1(0.0);   // the live value: the echo after an accept
  CHECK(data_model_take_guard_mask() == 0 && pending_gen(g) == 0, "nothing to ask");
  CHECK(data_model_take_written_mask() == slot_bit(fs), "written, as an unguarded write is");

  (void)write_ref1(90.0);
  (void)data_model_take_guard_mask();
  (void)write_ref1(0.0);    // the gateway's desired value went back to the live one
  CHECK(pending_gen(g) == 0, "a write back to the live values drops the one waiting");
}

static void test_remove_and_rebuild(void)
{
  int g;
  const feature_set_t *fs = setup(&g);
  data_model_guard_remove(g);
  (void)write_ref1(95.0);
  CHECK(fval(fs, REF1) == 95.0f && data_model_take_guard_mask() == 0, "a removed guard: writes apply at once");

  fs = setup(&g);
  (void)write_ref1(96.0);
  (void)data_model_take_guard_mask();
  data_model_clear_registered();   // another pack's application
  CHECK(pending_gen(g) == 0 && data_model_guard_value(g, 0) == NULL, "the pack's guards are gone");
  dm_stats_t st;
  data_model_stats(&st);
  CHECK(st.pool_used == 0, "and their held values with the pool");
}

#ifndef DM_GUARD_SMALL_POOL

// A refusal is remembered only until the group moves on: an accepted write,
// or the application arming the guard again, makes the old value worth asking.
static void test_refusal_forgotten(void)
{
  int g;
  const feature_set_t *fs = setup(&g);
  (void)write_ref1(20.0);
  (void)data_model_take_guard_mask();
  (void)data_model_guard_verdict(g, pending_gen(g), 5);
  (void)write_ref1(25.0);
  (void)data_model_take_guard_mask();
  CHECK(data_model_guard_verdict(g, pending_gen(g), 0) && fval(fs, REF1) == 25.0f, "25 accepted");
  (void)write_ref1(20.0);
  CHECK(data_model_take_guard_mask() == (1UL << g), "after an accept, the once-refused 20 is asked again");

  (void)data_model_guard_verdict(g, pending_gen(g), 5);
  const char *why;
  CHECK(data_model_guard_add(fs, point(fs), &why) == g, "the application arms the guard again");
  (void)write_ref1(20.0);
  CHECK(data_model_take_guard_mask() == (1UL << g), "after re-arming, the once-refused 20 is asked again");
}

// register() drops the guards no application armed: an application that no
// longer validates the group gets plain writes; one that does arms it again.
static void test_register_drops_disarmed(void)
{
  int g;
  const feature_set_t *fs = setup(&g);
  (void)reg(CALPT_SCHEMA, sizeof CALPT_SCHEMA);   // the same application, registering again
  (void)write_ref1(1.0);
  CHECK(data_model_take_guard_mask() == (1UL << g) && fval(fs, REF1) == 0.0f,
        "an armed guard survives the set registered again");
  data_model_guards_disarm();                       // soft restart
  (void)write_ref1(2.0);
  CHECK(fval(fs, REF1) == 0.0f, "before the new application registers, writes are refused");
  (void)reg(CALPT_SCHEMA, sizeof CALPT_SCHEMA);   // a version that does not validate
  (void)write_ref1(3.0);
  CHECK(fval(fs, REF1) == 3.0f && data_model_take_guard_mask() == 0,
        "registered again without validate: the disarmed guard is gone, the write applies");
}

static void test_remove_frees_pool(void)
{
  int g;
  setup(&g);
  dm_stats_t before, after;
  data_model_stats(&before);
  data_model_guard_remove(g);
  data_model_stats(&after);
  CHECK(before.pool_used - after.pool_used == 3u * 4u * 8u, "a removed guard's held values return to the pool");
}

#endif

#ifdef DM_GUARD_SMALL_POOL

// A schema update that does not fit leaves the set as it was, guards included.
static void test_failed_update_keeps_guards(void)
{
  int g;
  const feature_set_t *fs = setup(&g);
  CHECK(fs != NULL && g >= 0, "calpt and its guard fit the small pool");
  if (fs == NULL || g < 0) {
    return;
  }
  const feature_set_t *out = NULL;
  dm_reg_result_t r;
  const char *why = NULL;
  CHECK(data_model_register(CALPT_V2_SCHEMA, sizeof CALPT_V2_SCHEMA, false, &out, &r, &why) != 0,
        "calpt's update does not fit");
  (void)write_ref1(4.0);
  CHECK(fval(fs, REF1) == 0.0f && data_model_take_guard_mask() == (1UL << g),
        "the guard still holds a write to the group");
}

#else

// An earlier set's new schema moves the pool under calpt and its guard: the
// held candidate moves with it, and a guard of the set rebuilt is dropped.
static void test_pool_moves(void)
{
  data_model_clear_registered();
  (void)data_model_take_written_mask();
  (void)data_model_take_guard_mask();
  CHECK(reg(ENVSNS_SCHEMA, sizeof ENVSNS_SCHEMA) != NULL, "envsns first, below calpt in the pool");
  const feature_set_t *fs = reg(CALPT_SCHEMA, sizeof CALPT_SCHEMA);
  const char *why;
  int g = fs ? data_model_guard_add(fs, point(fs), &why) : -1;
  CHECK(g >= 0, "calpt's point guarded");
  if (g < 0) {
    return;
  }
  w_t w[] = { WF(KEY_CALPT, REF1, 5.0), WF(KEY_CALPT, PC1, 0.98) };
  (void)poll(w, 2);
  (void)data_model_take_guard_mask();
  uint32_t gen = pending_gen(g);
  CHECK(reg(ENVSNS_V2_SCHEMA, sizeof ENVSNS_V2_SCHEMA) != NULL, "envsns updated: its region freed");
  fs = data_model_find(KEY_CALPT);
  const void *v = data_model_guard_value(g, idx(fs, REF1));
  CHECK(v != NULL && *(const float *)v == 5.0f && pending_gen(g) == gen,
        "the pending candidate moved with the pool");
  CHECK(data_model_guard_verdict(g, gen, 0) && fval(fs, REF1) == 5.0f && fval(fs, PC1) == 0.98f
        && fval(fs, PA1) == 0.0f, "and applies to calpt's moved values");

  // calpt's own rebuild drops its guard: the probe schema under envsns's key
  // stands in for a set rebuilt, guarded first.
  data_model_clear_registered();
  const feature_set_t *probe = reg(PROBE_SCHEMA, sizeof PROBE_SCHEMA);
  int pg = probe ? data_model_guard_add(probe, bit(probe, 2), &why) : -1;
  CHECK(pg >= 0, "probe's setting guarded");
  CHECK(reg(ENVSNS_SCHEMA, sizeof ENVSNS_SCHEMA) != NULL, "envsns's schema rebuilds the set under that key");
  w_t w2[] = { WI(KEY_ENVSNS, 4, 30) };   // envsns's sample_interval, RW_NV
  (void)poll(w2, 1);
  CHECK(data_model_take_guard_mask() == 0 && pending_gen(pg) == 0, "the rebuilt set's guard is gone");
  CHECK(data_model_take_written_mask() != 0, "and its writes apply at once");
}

#endif

int main(void)
{
  data_model_init();
#ifdef DM_GUARD_SMALL_POOL
  test_failed_update_keeps_guards();
  printf("test_dm_guard (small pool): %d checks, %d failed\n", g_ran, g_failed);
#else
  test_add_rules();
  test_staged_not_live();
  test_accept_commits();
  test_refuse_keeps_old_and_remembers();
  test_error_remembered();
  test_busy_not_remembered();
  test_no_app_not_remembered();
  test_outside_group_commits();
  test_mixed_poll_other_set();
  test_stale_verdict_dropped();
  test_resend_while_pending();
  test_unchanged_applies_without_asking();
  test_remove_and_rebuild();
  test_pool_moves();
  test_refusal_forgotten();
  test_register_drops_disarmed();
  test_remove_frees_pool();
  printf("test_dm_guard: %d checks, %d failed\n", g_ran, g_failed);
#endif
  return g_failed != 0;
}
