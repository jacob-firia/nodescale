// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

// Host test for the data model engine with runtime registration
// (TheoryOfOps.md 5.3 to 5.5).
//
//   make -C firmware/core/tests
//
// It runs the real engine (data_model.c, dm_schema.c) against the reference
// node's generated data model (node, pwr, thrdnet and app compiled in: the core
// pack's, and no application's) and registers the schema blobs the generator
// writes for applications (tests/host/schemas.py), so the generator and the
// engine are tested against each other. No set registered here is in the
// core's model: an application's blob is its identity (TheoryOfOps.md 5.3). Replies are
// read back with QCBOR, as the gateway would. Built twice: the second build
// has a pool too small for envsns, to test exhaustion.
#include <math.h>
#include <stdio.h>
#include <string.h>

#include "data_model.h"
#include "features.h"
#include "schemas.h"
#include "qcbor/qcbor_spiffy_decode.h"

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

static uint8_t g_reply[COAP_RPC_RESPONSE_BUFFER_SIZE];

// ------------------------------------------------------------------ helpers

// The written-mask bit of a present set: its slot.
static uint32_t slot_bit(const feature_set_t *fs)
{
  return 1UL << data_model_index(fs);
}

static const feature_set_t *reg(const uint8_t *blob, size_t len, bool take_over,
                                dm_reg_result_t *result, const char **why)
{
  const feature_set_t *fs = NULL;
  *why = NULL;
  if (data_model_register(blob, len, take_over, &fs, result, why) != 0) {
    return NULL;
  }
  return fs;
}

#define REG(blob, result, why) reg((blob), sizeof(blob), false, (result), (why))

static void *val(const feature_set_t *fs, int key)
{
  const prop_descriptor_t *p = data_model_find_prop(fs, key);
  return p ? data_model_value(fs, p) : NULL;
}

static UsefulBufC fget(void)
{
  rpc_reply_t r = data_model_build_fget_reply((UsefulBuf){ g_reply, sizeof g_reply });
  return r.code == RPC_CODE_CONTENT ? r.body : NULLUsefulBufC;
}

// A gateway poll: a get whose args acknowledge the last report, as the
// gateway's do once it decoded it, so only new changes are reported.
static UsefulBufC get(void)
{
  uint8_t buf[16];
  QCBOREncodeContext e;
  UsefulBufC args;
  QCBOREncode_Init(&e, (UsefulBuf){ buf, sizeof buf });
  QCBOREncode_OpenArray(&e);
  QCBOREncode_OpenMap(&e);
  QCBOREncode_CloseMap(&e);
  QCBOREncode_OpenMap(&e);
  QCBOREncode_CloseMap(&e);
  QCBOREncode_AddUInt64(&e, features_get_node()->reportSeq);
  QCBOREncode_CloseArray(&e);
  (void)QCBOREncode_Finish(&e, &args);
  QCBORDecodeContext d;
  QCBORDecode_Init(&d, args, QCBOR_DECODE_MODE_NORMAL);
  uint64_t targeted[DM_MAX_SETS];
  (void)data_model_process_args(&d, targeted);
  rpc_reply_t r = data_model_build_get_reply((UsefulBuf){ g_reply, sizeof g_reply }, targeted);
  return r.code == RPC_CODE_CONTENT ? r.body : NULLUsefulBufC;
}

// The set keys at the top of a report.
static size_t report_sets(UsefulBufC body, int64_t *keys, size_t max)
{
  QCBORDecodeContext d;
  QCBORItem item;
  size_t n = 0;
  QCBORDecode_Init(&d, body, QCBOR_DECODE_MODE_NORMAL);
  QCBORDecode_EnterMap(&d, &item);
  while (QCBORDecode_GetError(&d) == QCBOR_SUCCESS) {
    QCBORDecode_VGetNextConsume(&d, &item);
    if (QCBORDecode_GetError(&d) != QCBOR_SUCCESS) {
      break;
    }
    if (n < max) {
      keys[n] = item.label.int64;
    }
    n++;
  }
  return n;
}

static bool report_has_set(UsefulBufC body, int64_t key)
{
  int64_t keys[DM_MAX_SETS];
  size_t n = report_sets(body, keys, DM_MAX_SETS);
  for (size_t i = 0; i < n && i < DM_MAX_SETS; i++) {
    if (keys[i] == key) {
      return true;
    }
  }
  return false;
}

// One property of one set in a report, as a QCBOR item; false when absent.
static bool report_prop(UsefulBufC body, int64_t set, int64_t prop, QCBORItem *out)
{
  QCBORDecodeContext d;
  QCBORItem item;
  QCBORDecode_Init(&d, body, QCBOR_DECODE_MODE_NORMAL);
  QCBORDecode_EnterMap(&d, &item);
  QCBORDecode_EnterMapFromMapN(&d, set);
  QCBORDecode_GetItemInMapN(&d, prop, QCBOR_TYPE_ANY, out);
  return QCBORDecode_GetError(&d) == QCBOR_SUCCESS;
}

// Count of an array property's elements in a report.
static int report_array_len(UsefulBufC body, int64_t set, int64_t prop)
{
  QCBORItem item;
  if (!report_prop(body, set, prop, &item) || item.uDataType != QCBOR_TYPE_ARRAY) {
    return -1;
  }
  return item.val.uCount;
}

// A gateway get whose desired map writes one integer property.
static int gateway_write_int(int64_t set, int64_t prop, int64_t value)
{
  uint8_t buf[64];
  QCBOREncodeContext e;
  UsefulBufC args;
  QCBOREncode_Init(&e, (UsefulBuf){ buf, sizeof buf });
  QCBOREncode_OpenArray(&e);
  QCBOREncode_OpenMap(&e);
  QCBOREncode_OpenMapInMapN(&e, set);
  QCBOREncode_AddInt64ToMapN(&e, prop, value);
  QCBOREncode_CloseMap(&e);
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

static uint8_t feat_sets_count(void)
{
  uint8_t n = 0;
  for (size_t i = 0; i < NODE_MAX_FEATURE_SETS; i++) {
    n += features_get_node()->featSets[i] != 0;
  }
  return n;
}

static bool feat_sets_has(uint8_t key)
{
  for (size_t i = 0; i < NODE_MAX_FEATURE_SETS; i++) {
    if (features_get_node()->featSets[i] == key) {
      return true;
    }
  }
  return false;
}

// -------------------------------------------------------------------- tests

#ifndef DM_TEST_SMALL_POOL

static void test_boot_before_registration(void)
{
  CHECK(data_model_set_count() == FEATURE_SET_COUNT, "at boot only the compiled sets are present");
  CHECK(data_model_find(KEY_ENVSNS) == NULL, "envsns is not present until registered");
  CHECK(feat_sets_count() == 2 && feat_sets_has(FEATURE_KEY_NODE) && feat_sets_has(FEATURE_KEY_PWR),
        "featSets names node and pwr, the compiled sets enabled");

  UsefulBufC body = fget();
  CHECK(body.ptr != NULL, "the fget before registration encodes");
  CHECK(report_has_set(body, FEATURE_KEY_NODE) && report_has_set(body, FEATURE_KEY_PWR),
        "the fget reports the compiled sets");
  CHECK(!report_has_set(body, KEY_ENVSNS), "the fget leaves out an unregistered set");
  CHECK(!report_has_set(body, FEATURE_KEY_THRDNET), "a compiled set not enabled is not reported");

  CHECK(gateway_write_int(KEY_ENVSNS, 4, 30) == 0,
        "a desired value for an unregistered set is skipped without error");
  CHECK(data_model_take_written_mask() == 0, "and writes nothing");
}

static void test_register_new(void)
{
  dm_reg_result_t r;
  const char *why;
  const feature_set_t *fs = REG(ENVSNS_SCHEMA, &r, &why);
  CHECK(fs != NULL && r == DM_REG_NEW, "the generated envsns schema registers");
  if (fs == NULL) {
    printf("  why: %s\n", why);
    return;
  }
  CHECK(strcmp(fs->name, "envsns") == 0 && fs->cbor_key == KEY_ENVSNS,
        "its name and key are the blob's, though the core's model has no envsns");
  CHECK(fs->feature_bit == 0, "it takes no enable bit, whatever position its blob names");
  CHECK(data_model_app_owns(fs) && !data_model_is_compiled(fs), "the application owns it");
  CHECK(fs->prop_count == 14, "all fourteen properties are built");
  CHECK(isnan(*(float *)val(fs, 1)), "air_temp starts at its init value, NaN");
  CHECK(*(uint16_t *)val(fs, 4) == 10, "sample_interval starts at 10");
  CHECK(*(float *)val(fs, 6) == 60.0f, "temp_high starts at 60");
  CHECK(feat_sets_has(KEY_ENVSNS) && feat_sets_count() == 3, "featSets now names envsns");

  dm_stats_t st;
  data_model_stats(&st);
  CHECK(!st.snapshot_valid, "registration invalidates the snapshot");
  UsefulBufC body = get();
  QCBORItem item;
  CHECK(report_has_set(body, KEY_ENVSNS) && report_has_set(body, FEATURE_KEY_NODE),
        "so the next get is a full report, envsns included");
  CHECK(report_prop(body, KEY_ENVSNS, 4, &item) && item.val.int64 == 10,
        "with sample_interval at its init value");
  CHECK(!report_prop(body, KEY_ENVSNS, 23, &item) || item.val.int64 == 0,
        "alarms_ack reports as 0");
}

static void test_reregister_same_keeps_values(void)
{
  const feature_set_t *fs = data_model_find(KEY_ENVSNS);
  *(float *)val(fs, 1) = 21.5f;
  CHECK(gateway_write_int(KEY_ENVSNS, 4, 30) == 0, "the gateway writes sample_interval");
  CHECK(data_model_take_written_mask() == slot_bit(fs), "the write is reported against envsns's slot");
  (void)get();   // settle the snapshot

  dm_reg_result_t r;
  const char *why;
  dm_stats_t before, after;
  data_model_stats(&before);
  const feature_set_t *again = REG(ENVSNS_SCHEMA, &r, &why);
  data_model_stats(&after);
  CHECK(again == fs && r == DM_REG_SAME, "registering the same schema again (a VM restart) is SAME");
  CHECK(*(float *)val(fs, 1) == 21.5f && *(uint16_t *)val(fs, 4) == 30, "and keeps every value");
  CHECK(after.snapshot_valid && after.pool_used == before.pool_used,
        "and neither invalidates the snapshot nor takes pool");
  UsefulBufC body = get();
  CHECK(!report_has_set(body, KEY_ENVSNS), "so the gateway sees no gap and no change");
}

static void test_engine_rules(void)
{
  const feature_set_t *fs = data_model_find(KEY_ENVSNS);
  CHECK(gateway_write_int(KEY_ENVSNS, 1, 5) == 0, "a gateway write to a read-only property is ignored");
  CHECK(*(float *)val(fs, 1) == 21.5f, "and leaves it");
  CHECK(data_model_take_written_mask() == 0, "and counts as no write");

  *(float *)val(fs, 1) = 21.9f;
  CHECK(!report_has_set(get(), KEY_ENVSNS), "air_temp's 1.0 deadband holds a 0.4 change back");
  *(float *)val(fs, 1) = 23.0f;
  QCBORItem item;
  UsefulBufC body = get();
  // QCBOR widens a decoded single-precision float to a double.
  CHECK(report_prop(body, KEY_ENVSNS, 1, &item) && item.uDataType == QCBOR_TYPE_DOUBLE
        && item.val.dfnum == 23.0,
        "and reports a 1.5 change");
  CHECK(!report_prop(body, KEY_ENVSNS, 2, &item), "a get reports only what changed");
}

static void test_alarms(void)
{
  const feature_set_t *fs = data_model_find(KEY_ENVSNS);
  CHECK(data_model_alarm_set(fs, 0, true), "envsns has alarms");
  CHECK(*(uint8_t *)val(fs, 20) == ALARM_STATE_ALARM && *(uint64_t *)val(fs, 21) == 1,
        "raising alarm 0 sets it active and alarm to ALARM");
  CHECK(data_model_alarm_set(fs, 0, false), "clearing it");
  CHECK(*(uint64_t *)val(fs, 21) == 0 && *(uint64_t *)val(fs, 22) == 1
        && *(uint8_t *)val(fs, 20) == ALARM_STATE_RETURNED_TO_NORMAL,
        "leaves it returned to normal until acknowledged");
  CHECK(gateway_write_int(KEY_ENVSNS, 23, 1) == 0, "the gateway acknowledges it");
  CHECK(*(uint64_t *)val(fs, 22) == 0 && *(uint64_t *)val(fs, 23) == 0
        && *(uint8_t *)val(fs, 20) == ALARM_STATE_NO_ALARM,
        "the engine applies the ack: rtn and ack clear, alarm is none");
  (void)data_model_take_written_mask();
  CHECK(!data_model_alarm_set(fs, 64, true), "an alarm id past 63 is refused");
  CHECK(!data_model_alarm_set(data_model_find(FEATURE_KEY_THRDNET), 0, true),
        "a set without alarm properties refuses alarms");
}

static void test_tagctl_count_width(void)
{
  dm_reg_result_t r;
  const char *why;
  const feature_set_t *fs = REG(TAGCTL_SCHEMA, &r, &why);
  CHECK(fs != NULL && r == DM_REG_NEW, "tagctl, with arrays and count properties, registers");
  if (fs == NULL) {
    printf("  why: %s\n", why);
    return;
  }
  const prop_descriptor_t *rssi = data_model_find_prop(fs, 16);
  *(uint8_t *)val(fs, 8) = 2;
  ((float *)val(fs, 16))[0] = -60.0f;
  ((float *)val(fs, 16))[1] = -70.0f;
  CHECK(data_model_array_len(fs, rssi) == 2, "tag_rssi's length is tag_count");
  CHECK(data_model_alarm_set(fs, 1, true), "a tagctl alarm is raised");
  UsefulBufC body = fget();
  CHECK(report_array_len(body, KEY_TAGCTL, 16) == 2,
        "with an alarm up, tag_rssi still reports 2 elements: its uint8 count is read alone, "
        "not as a uint32 that takes in alarm");
  CHECK(report_array_len(body, KEY_TAGCTL, 19) == 2, "and so does tag_mac");
}

static void test_update_changes_schema(void)
{
  const feature_set_t *fs = data_model_find(KEY_ENVSNS);
  const feature_set_t *tag = data_model_find(KEY_TAGCTL);
  *(float *)val(fs, 6) = 45.0f;     // temp_high, kept by the update
  float tag_rssi0 = ((float *)val(tag, 16))[0];
  (void)get();

  dm_reg_result_t r;
  const char *why;
  dm_stats_t before, after;
  data_model_stats(&before);
  const feature_set_t *v2 = REG(ENVSNS_V2_SCHEMA, &r, &why);
  data_model_stats(&after);
  CHECK(v2 == fs && r == DM_REG_UPDATED, "a changed envsns registers as UPDATED, in the same slot");
  if (v2 == NULL) {
    printf("  why: %s\n", why);
    return;
  }
  CHECK(v2->prop_count == 14, "the new schema's properties are built");
  CHECK(data_model_find_prop(v2, 2) == NULL, "humidity, dropped, is gone");
  CHECK(*(float *)val(v2, 1) == 23.0f && *(float *)val(v2, 6) == 45.0f,
        "properties whose key and type did not change keep their values");
  CHECK(data_model_find_prop(v2, 4)->type == PROP_TYPE_UINT32 && *(uint32_t *)val(v2, 4) == 60,
        "sample_interval, whose type changed, starts at its new init value");
  CHECK(*(float *)val(v2, 11) == -1.5f, "the new dew_point starts at its init value");
  CHECK(!after.snapshot_valid, "the update invalidates the snapshot");
  CHECK(after.sets == before.sets, "and adds no set");
  CHECK(((float *)val(tag, 16))[0] == tag_rssi0 && *(uint8_t *)val(tag, 8) == 2,
        "tagctl, moved down the pool as the old envsns was freed, keeps its values");
  CHECK(strcmp(data_model_find_prop(tag, 16)->cbor_name, "tag_rssi") == 0,
        "and its names");

  UsefulBufC body = get();
  QCBORItem item;
  CHECK(report_prop(body, KEY_ENVSNS, 11, &item), "the next get is full and carries dew_point");
  CHECK(!report_prop(body, KEY_ENVSNS, 2, &item), "and not humidity");

  // Back and forth many times: the pool must not leak.
  for (int i = 0; i < 1000; i++) {
    (void)REG(ENVSNS_SCHEMA, &r, &why);
    (void)REG(ENVSNS_V2_SCHEMA, &r, &why);
  }
  dm_stats_t looped;
  data_model_stats(&looped);
  CHECK(r == DM_REG_UPDATED && looped.pool_used == after.pool_used,
        "2000 updates later the pool is exactly as full");
}

static void test_core_sets(void)
{
  dm_reg_result_t r;
  const char *why;
  const feature_set_t *fs = REG(PWR_SCHEMA, &r, &why);
  CHECK(fs == NULL && why != NULL, "registering pwr without take_over is refused: the core owns it");
  CHECK(!data_model_app_owns(data_model_find(FEATURE_KEY_PWR)), "the core still owns pwr");
  fs = reg(PWR_SCHEMA, sizeof PWR_SCHEMA, true, &r, &why);
  CHECK(fs == data_model_find(FEATURE_KEY_PWR) && r == DM_REG_TAKEN, "take_over hands pwr to the application");
  CHECK(data_model_app_owns(fs), "which then owns it");
  fs = reg(PWR_SCHEMA, sizeof PWR_SCHEMA, true, &r, &why);
  CHECK(fs != NULL && r == DM_REG_SAME, "taking it over again is SAME");
  fs = reg(ENVSNS_SCHEMA, sizeof ENVSNS_SCHEMA, true, &r, &why);
  CHECK(fs == NULL, "take_over of an application set is refused");
}

static void test_bad_blobs(void)
{
  dm_reg_result_t r;
  const char *why;
  uint8_t blob[sizeof ENVSNS_SCHEMA];

  memcpy(blob, ENVSNS_SCHEMA, sizeof blob);
  CHECK(reg(blob, sizeof blob - 3, false, &r, &why) == NULL && why != NULL, "a truncated blob is refused");
  blob[0] = 2;
  CHECK(reg(blob, sizeof blob, false, &r, &why) == NULL, "another schema version is refused");
  memcpy(blob, ENVSNS_SCHEMA, sizeof blob);
  blob[2] = 40;
  CHECK(reg(blob, sizeof blob, false, &r, &why) == NULL, "a position past the mask, and not none, is refused");
  CHECK(REG(CLASH_SCHEMA, &r, &why) == NULL && why != NULL,
        "a set of another key with a present set's name is refused");
  CHECK(REG(NO_NV_SCHEMA, &r, &why) == NULL && why != NULL && strstr(why, "NV") != NULL,
        "an NV property in a set whose key is past the NV layout is refused");
  memcpy(blob, ENVSNS_SCHEMA, sizeof blob);
  blob[5 + 6 + 1] = 99;   // the first property's type
  CHECK(reg(blob, sizeof blob, false, &r, &why) == NULL, "an unknown property type is refused");
  memcpy(blob, ENVSNS_SCHEMA, sizeof blob);
  blob[3] = 13;   // one property fewer than the blob holds
  CHECK(reg(blob, sizeof blob, false, &r, &why) == NULL, "a property count that does not match is refused");
  CHECK(data_model_find(KEY_ENVSNS)->prop_count == 14, "and none of them touched envsns");
}

// A gateway get whose desired map writes one text property.
static int gateway_write_text(int64_t set, int64_t prop, const char *value)
{
  uint8_t buf[128];
  QCBOREncodeContext e;
  UsefulBufC args;
  QCBOREncode_Init(&e, (UsefulBuf){ buf, sizeof buf });
  QCBOREncode_OpenArray(&e);
  QCBOREncode_OpenMap(&e);
  QCBOREncode_OpenMapInMapN(&e, set);
  QCBOREncode_AddSZStringToMapN(&e, prop, value);
  QCBOREncode_CloseMap(&e);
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

static bool report_text(UsefulBufC body, int64_t set, int64_t prop, const char *want)
{
  QCBORItem item;
  return report_prop(body, set, prop, &item) && item.uDataType == QCBOR_TYPE_TEXT_STRING &&
         item.val.string.len == strlen(want) && memcmp(item.val.string.ptr, want, strlen(want)) == 0;
}

// The app set's TEXT properties: a CBOR text string up to the NUL, written
// whole or not at all, reported when they change.
static void test_text(void)
{
  features_set_enabled_mask(features_get_enabled_mask() | FEATURE_APP_ENABLED);
  app_properties_t *a = features_get_app();
  CHECK(a->cur[0] == '\0' && a->set[0] == '\0', "TEXT properties start empty");
  UsefulBufC body = get();
  CHECK(report_text(body, FEATURE_KEY_APP, 2, ""), "an empty one is reported as an empty text string");

  CHECK(gateway_write_text(FEATURE_KEY_APP, 2, "envsensor@0.3.0") == 0, "the gateway writes app.set");
  CHECK(strcmp(a->set, "envsensor@0.3.0") == 0, "and it holds the string");
  CHECK(data_model_take_written_mask() == slot_bit(data_model_find(FEATURE_KEY_APP)),
        "the write is reported against app's slot");
  body = get();
  CHECK(report_text(body, FEATURE_KEY_APP, 2, "envsensor@0.3.0"), "the change is reported");
  CHECK(!report_prop(body, FEATURE_KEY_APP, 1, &(QCBORItem){ 0 }), "the unchanged cur is not");

  CHECK(gateway_write_text(FEATURE_KEY_APP, 2, "x") == 0 && strcmp(a->set, "x") == 0,
        "a shorter string leaves nothing of the longer behind");
  CHECK(memcmp(a->set, "x\0\0\0", 4) == 0, "the rest of the buffer is cleared");
  char longer[APP_ID_CHARS + 1];
  memset(longer, 'a', APP_ID_CHARS);
  longer[APP_ID_CHARS] = '\0';
  (void)data_model_take_written_mask();
  (void)gateway_write_text(FEATURE_KEY_APP, 2, longer);
  CHECK(strcmp(a->set, "x") == 0 && data_model_take_written_mask() == 0,
        "one the buffer cannot hold with its NUL is refused whole");
  longer[APP_ID_CHARS - 1] = '\0';
  CHECK(gateway_write_text(FEATURE_KEY_APP, 2, longer) == 0 && strlen(a->set) == APP_ID_CHARS - 1,
        "one that just fits is taken");
  CHECK(gateway_write_text(FEATURE_KEY_APP, 1, "nope") == 0 && a->cur[0] == '\0',
        "a read-only TEXT property is not written");

  (void)get();
  strcpy(a->cur, "envsensor@0.3.0");
  CHECK(report_text(get(), FEATURE_KEY_APP, 1, "envsensor@0.3.0"), "a change the node makes is reported");
  CHECK(!report_has_set(get(), FEATURE_KEY_APP), "and once acknowledged, not again");
  features_set_enabled_mask(features_get_enabled_mask() & ~FEATURE_APP_ENABLED);
}

// A set with a key no pack here uses, and no position, registers and reports.
static void test_unknown_key(void)
{
  dm_reg_result_t r;
  const char *why;
  const feature_set_t *fs = REG(FAR_SCHEMA, &r, &why);
  CHECK(fs != NULL && r == DM_REG_NEW && fs->cbor_key == KEY_FAR, "a set under key 200 registers");
  if (fs == NULL) {
    printf("  why: %s\n", why);
    return;
  }
  CHECK(feat_sets_has(KEY_FAR), "featSets names it");
  CHECK(report_has_set(fget(), KEY_FAR), "and the fget reports it");
  CHECK(gateway_write_int(KEY_FAR, 2, 250) == 0 && *(uint16_t *)val(fs, 2) == 250,
        "the gateway writes its setting");
  CHECK(data_model_take_written_mask() == slot_bit(fs), "against its slot");
}

// An application of another pack starts: the sets of the last one go, and
// its keys may mean other sets.
static void test_pack_change(void)
{
  dm_reg_result_t r;
  const char *why;
  (void)reg(PWR_SCHEMA, sizeof PWR_SCHEMA, true, &r, &why);
  data_model_clear_registered();
  CHECK(data_model_set_count() == FEATURE_SET_COUNT, "only the compiled sets remain");
  CHECK(data_model_find(KEY_ENVSNS) == NULL && data_model_find(KEY_TAGCTL) == NULL
        && data_model_find(KEY_FAR) == NULL, "the last pack's sets are gone");
  CHECK(!data_model_app_owns(data_model_find(FEATURE_KEY_PWR)), "pwr is the core's again");
  CHECK(!feat_sets_has(KEY_ENVSNS) && feat_sets_count() == 2, "featSets names the compiled sets");
  dm_stats_t st;
  data_model_stats(&st);
  CHECK(st.pool_used == 0 && !st.snapshot_valid, "the pool is empty, and the next get is a full report");

  const feature_set_t *fs = REG(PROBE_SCHEMA, &r, &why);
  CHECK(fs != NULL && r == DM_REG_NEW, "the new pack's set under envsns's key registers as new");
  if (fs == NULL) {
    printf("  why: %s\n", why);
    return;
  }
  CHECK(strcmp(fs->name, "probe") == 0 && fs->cbor_key == KEY_ENVSNS && fs->prop_count == 2,
        "with its own name and schema");
  CHECK(*(uint32_t *)val(fs, 1) == 7 && *(uint16_t *)val(fs, 2) == 100,
        "at its init values: nothing of envsns carried over");
  UsefulBufC body = get();
  QCBORItem item;
  CHECK(report_prop(body, KEY_ENVSNS, 1, &item) && item.val.int64 == 7, "and reports them");
  data_model_clear_registered();
}

#else  // DM_TEST_SMALL_POOL

static void test_pool_exhausted(void)
{
  dm_reg_result_t r;
  const char *why;
  const feature_set_t *fs = REG(ENVSNS_SCHEMA, &r, &why);
  CHECK(fs == NULL && why != NULL && strstr(why, "pool") != NULL,
        "a set that does not fit the pool fails cleanly, saying so");
  dm_stats_t st;
  data_model_stats(&st);
  CHECK(st.sets == FEATURE_SET_COUNT && st.pool_used == 0, "and leaves the table and pool as they were");
  CHECK(!feat_sets_has(KEY_ENVSNS), "and featSets without it");
}

#endif

int main(void)
{
  data_model_init();
#ifndef DM_TEST_SMALL_POOL
  test_boot_before_registration();
  test_register_new();
  test_reregister_same_keeps_values();
  test_engine_rules();
  test_alarms();
  test_tagctl_count_width();
  test_update_changes_schema();
  test_core_sets();
  test_bad_blobs();
  test_unknown_key();
  test_pack_change();
  test_text();
#else
  test_pool_exhausted();
#endif
  printf("%s: %d checks, %d failed\n",
#ifdef DM_TEST_SMALL_POOL
         "test_data_model (small pool)",
#else
         "test_data_model",
#endif
         g_ran, g_failed);
  return g_failed != 0;
}
