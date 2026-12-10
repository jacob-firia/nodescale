// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/* dm_schema — reading a feature set's schema blob (dm_schema.h). */

#include "dm_schema.h"
#include "features.h"
#include <string.h>

#define PROP_FIXED_BYTES  7   // key, type, access, change detect, u16 array count, count index
#define PROP_INIT_BYTES   8

static uint32_t fnv1a(const uint8_t *p, size_t len)
{
  uint32_t h = 2166136261u;
  for (size_t i = 0; i < len; i++) {
    h ^= p[i];
    h *= 16777619u;
  }
  return h;
}

static bool is_array(uint8_t type)
{
  return type == PROP_TYPE_FLOAT_ARRAY || type == PROP_TYPE_UINT8_ARRAY
         || type == PROP_TYPE_UINT64_ARRAY || type == PROP_TYPE_BYTE_STRING || type == PROP_TYPE_TEXT;
}

// Read one property at cursor->pos without checking it against the others.
static bool read_prop(dm_schema_cursor_t *c, dm_schema_prop_t *p)
{
  if (c->len - c->pos < PROP_FIXED_BYTES + 1) {
    return false;
  }
  const uint8_t *b = c->blob + c->pos;
  p->key = b[0];
  p->type = b[1];
  p->access = b[2];
  p->change_detect = b[3];
  p->array_count = (uint16_t)(b[4] | (b[5] << 8));
  p->count_index = b[6];
  p->name_len = b[7];
  size_t need = PROP_FIXED_BYTES + 1 + p->name_len + PROP_INIT_BYTES;
  if (c->len - c->pos < need) {
    return false;
  }
  p->name = (const char *)b + PROP_FIXED_BYTES + 1;
  memcpy(p->init, b + PROP_FIXED_BYTES + 1 + p->name_len, PROP_INIT_BYTES);
  c->pos += need;
  c->index++;
  return true;
}

bool dm_schema_next(dm_schema_cursor_t *cursor, dm_schema_prop_t *prop)
{
  if (cursor->pos >= cursor->len) {
    return false;
  }
  return read_prop(cursor, prop);
}

static bool check_prop(const dm_schema_prop_t *p, const char **why)
{
  if (p->name_len == 0) {
    *why = "a property has no name";
  } else if (p->type > PROP_TYPE_TEXT) {
    *why = "a property has an unknown type";
  } else if ((p->access & ~(PROP_ACCESS_RW | PROP_ACCESS_NV | PROP_ACCESS_VOLATILE)) != 0) {
    *why = "a property has unknown access flags";
  } else if (p->change_detect > CHANGE_DEADBAND_1_0) {
    *why = "a property has an unknown change detection";
  } else if (is_array(p->type) && p->array_count == 0) {
    *why = "an array property has no length";
  } else if (!is_array(p->type) && (p->array_count != 0 || p->count_index != DM_SCHEMA_NO_COUNT)) {
    *why = "a scalar property has an array length";
  } else {
    return true;
  }
  return false;
}

bool dm_schema_open(const uint8_t *blob, size_t len, dm_schema_set_t *set,
                    dm_schema_cursor_t *cursor, const char **why)
{
  if (len < 5 || blob[0] != DM_SCHEMA_VERSION) {
    *why = "not a version 1 schema";
    return false;
  }
  set->set_key = blob[1];
  set->position = blob[2];
  set->prop_count = blob[3];
  set->name_len = blob[4];
  set->name = (const char *)blob + 5;
  set->hash = fnv1a(blob, len);
  if (len < 5u + set->name_len || set->name_len == 0) {
    *why = "the set's name is cut short";
    return false;
  }
  if (set->prop_count == 0 || set->prop_count > FEATURE_SET_MAX_PROPERTIES) {
    *why = "a set has 1 to 64 properties";
    return false;
  }
  if (set->position >= 32 && set->position != DM_SCHEMA_NO_POSITION) {
    *why = "the enable bit is outside the mask";
    return false;
  }

  dm_schema_cursor_t start = { .blob = blob, .len = len, .pos = 5u + set->name_len, .index = 0 };

  // Each property on its own, and its key against those before it (64 at
  // most, so the quadratic walk is cheap and needs no table).
  dm_schema_cursor_t c = start;
  dm_schema_prop_t p;
  while (c.pos < c.len) {
    uint8_t index = c.index;
    if (index >= set->prop_count || !read_prop(&c, &p)) {
      *why = "the property list does not match its count";
      return false;
    }
    if (!check_prop(&p, why)) {
      return false;
    }
    dm_schema_cursor_t prior = start;
    dm_schema_prop_t q;
    while (prior.index < index && read_prop(&prior, &q)) {
      if (q.key == p.key) {
        *why = "two properties share a key";
        return false;
      }
    }
  }
  if (c.index != set->prop_count) {
    *why = "the property list does not match its count";
    return false;
  }

  // Each array's count property: present, an unsigned integer, not itself an array.
  c = start;
  while (dm_schema_next(&c, &p)) {
    if (p.count_index == DM_SCHEMA_NO_COUNT) {
      continue;
    }
    if (p.count_index >= set->prop_count) {
      *why = "an array names a count property that is not there";
      return false;
    }
    dm_schema_cursor_t k = start;
    dm_schema_prop_t counter;
    do {
      (void)read_prop(&k, &counter);
    } while (k.index <= p.count_index);
    if (counter.type != PROP_TYPE_UINT8 && counter.type != PROP_TYPE_UINT16
        && counter.type != PROP_TYPE_UINT32) {
      *why = "an array's count property is not an unsigned integer";
      return false;
    }
  }

  *cursor = start;
  return true;
}
