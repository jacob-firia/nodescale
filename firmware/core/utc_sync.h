// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/* utc_sync — the node's UTC from the gateway's advertisements, held firmly.
 *
 * Each advertisement carries the gateway's clock. One sample is not a clock:
 * an advertisement can sit in a queue for seconds deep in a mesh, and a
 * gateway that has just booted may send a time it has not yet set. So:
 *
 * - The offset (gateway UTC less this node's uptime) is filtered by an EWMA
 *   with alpha 1/8.
 * - The clock is synced only after UTC_SYNC_MIN_SAMPLES consistent samples;
 *   until then utc_sync_now() is 0, which every caller reads as "no time".
 * - Once warmed up, a sample more than UTC_SYNC_OUTLIER_MS from the filtered
 *   offset is rejected.
 * - A sample more than UTC_SYNC_RESYNC_MS off is held back; after
 *   UTC_SYNC_RESYNC_COUNT of them in a row (the gateway's clock really did
 *   jump) the offset jumps to the newest. The clock stays synced across that.
 *   Those samples must also span UTC_SYNC_RESYNC_SPAN_MS of this node's
 *   uptime: advertisements queued during a join arrive in a burst, seconds
 *   late and a second or two apart, and a count alone would move the clock
 *   by the queueing delay and back. A gateway whose clock really moved keeps
 *   sending it, so holding until the samples span two advertisement periods
 *   costs a real jump only those seconds.
 * - An advertisement arrives late or on time, never early, so a sample ahead
 *   of the filtered offset by more than UTC_SYNC_OUTLIER_MS shows the filter
 *   is behind (a late first sample, or a late newest one at a resync, set it
 *   there; or the gateway's clock stepped forward under 5 s). Rejecting such
 *   samples as outliers would keep the error for as long as it lasts, hours
 *   at the crystal's drift; instead, after UTC_SYNC_RESYNC_COUNT of them in a
 *   row the offset catches up to the earliest of them. Samples behind the
 *   filter are rejected.
 *
 * Times are milliseconds of uptime.
 *
 * A pure header: every function is a function of its arguments and the state
 * it is given, so tests/test_utc_sync.c compiles it on the host with no stubs.
 * The caller keeps the state and its own lock.
 */

#ifndef UTC_SYNC_H
#define UTC_SYNC_H

#include <stdbool.h>
#include <stdint.h>

#define UTC_SYNC_EWMA_NUM     1
#define UTC_SYNC_EWMA_DENOM   8
#define UTC_SYNC_OUTLIER_MS   500
#define UTC_SYNC_RESYNC_MS    5000
#define UTC_SYNC_RESYNC_COUNT 3
#define UTC_SYNC_RESYNC_SPAN_MS 15000   // ...over at least this much of the node's time
#define UTC_SYNC_MIN_SAMPLES  3

typedef struct {
  int64_t offset_ms;       // filtered: utc_ms = uptime_ms + offset_ms
  uint32_t samples;        // samples in the filter since the first (or a resync)
  uint8_t resync_pending;  // large-drift samples in a row
  uint64_t held_since_ms;  // the node's uptime at the first of them
  bool synced;
  // For the `utc` command.
  uint32_t received;       // every sample
  uint32_t outliers;
  uint32_t resyncs;
  uint32_t catchups;        // the filter caught up to samples ahead of it
  uint8_t ahead_run;        // outliers ahead of the filter in a row
  int64_t ahead_max_ms;     // the earliest of them
  int32_t drift_last_ms;   // each sample's offset less the filtered one
  int32_t drift_min_ms;
  int32_t drift_max_ms;
  uint32_t drift_count;     // samples in min and max: since sync, a resync or a clear
} utc_sync_t;

/** What one sample did. */
typedef enum {
  UTC_SYNC_FIRST,     // the first sample: the offset starts there
  UTC_SYNC_APPLIED,   // filtered in
  UTC_SYNC_SYNCED,    // filtered in, and the clock is now synced
  UTC_SYNC_OUTLIER,   // rejected
  UTC_SYNC_HELD,      // a large drift, held back until it repeats
  UTC_SYNC_RESYNCED,  // the drift repeated: the offset jumped to it
  UTC_SYNC_CAUGHT_UP, // samples ahead of the filter repeated: it took the earliest
} utc_sync_event_t;

static inline void utc_sync_init(utc_sync_t *s)
{
  *s = (utc_sync_t){ 0 };
}

static inline int32_t utc_sync_clamp32(int64_t v)
{
  return v > INT32_MAX ? INT32_MAX : v < INT32_MIN ? INT32_MIN : (int32_t)v;
}

/** One advertisement's clock, @p gateway_utc_ms, heard at @p uptime_ms. */
static inline utc_sync_event_t utc_sync_sample(utc_sync_t *s, uint64_t gateway_utc_ms,
                                               uint64_t uptime_ms)
{
  int64_t offset = (int64_t)gateway_utc_ms - (int64_t)uptime_ms;
  s->received++;
  if (s->samples == 0) {
    s->offset_ms = offset;
    s->samples = 1;
    return UTC_SYNC_FIRST;
  }

  int64_t diff = offset - s->offset_ms;
  int32_t drift = utc_sync_clamp32(diff);
  if (s->drift_count == 0 || drift < s->drift_min_ms) {
    s->drift_min_ms = drift;
  }
  if (s->drift_count == 0 || drift > s->drift_max_ms) {
    s->drift_max_ms = drift;
  }
  s->drift_count++;
  s->drift_last_ms = drift;
  int64_t abs_diff = diff < 0 ? -diff : diff;

  if (abs_diff > UTC_SYNC_RESYNC_MS) {
    if (s->resync_pending++ == 0) {
      s->held_since_ms = uptime_ms;
    }
    if (s->resync_pending < UTC_SYNC_RESYNC_COUNT
        || uptime_ms - s->held_since_ms < UTC_SYNC_RESYNC_SPAN_MS) {
      if (s->resync_pending > UTC_SYNC_RESYNC_COUNT) {
        s->resync_pending = UTC_SYNC_RESYNC_COUNT;   // the count is met; the span is not yet
      }
      return UTC_SYNC_HELD;
    }
    s->offset_ms = offset;
    s->samples = 1;
    s->resync_pending = 0;
    s->ahead_run = 0;
    s->resyncs++;
    s->drift_count = 0;   // min and max start again from the new clock
    return UTC_SYNC_RESYNCED;   // synced stays as it was
  }
  s->resync_pending = 0;

  if (s->samples >= UTC_SYNC_MIN_SAMPLES && abs_diff > UTC_SYNC_OUTLIER_MS) {
    s->outliers++;
    if (diff > 0) {
      if (s->ahead_run == 0 || offset > s->ahead_max_ms) {
        s->ahead_max_ms = offset;
      }
      if (++s->ahead_run >= UTC_SYNC_RESYNC_COUNT) {
        s->offset_ms = s->ahead_max_ms;
        s->ahead_run = 0;
        s->catchups++;
        s->drift_count = 0;   // min and max start again from the caught-up clock
        return UTC_SYNC_CAUGHT_UP;
      }
    } else {
      s->ahead_run = 0;
    }
    return UTC_SYNC_OUTLIER;
  }
  s->ahead_run = 0;

  s->offset_ms = (UTC_SYNC_EWMA_NUM * offset + (UTC_SYNC_EWMA_DENOM - UTC_SYNC_EWMA_NUM) * s->offset_ms)
                 / UTC_SYNC_EWMA_DENOM;
  s->samples++;
  if (!s->synced && s->samples >= UTC_SYNC_MIN_SAMPLES) {
    s->synced = true;
    s->drift_count = 0;   // min and max from the synced clock, not the warm-up
    return UTC_SYNC_SYNCED;
  }
  return UTC_SYNC_APPLIED;
}

/** `utc clear`: the statistics start again; the clock and its filter are
 *  untouched. The min and max also start again at sync and at each resync,
 *  so a burst of advertisements queued during a join (seconds late) does not
 *  stay on show until the next boot. */
static inline void utc_sync_clear_stats(utc_sync_t *s)
{
  s->received = 0;
  s->outliers = 0;
  s->resyncs = 0;
  s->catchups = 0;
  s->drift_last_ms = 0;
  s->drift_count = 0;
}

/** UTC in ms since 1970 at @p uptime_ms; 0 until synced. */
static inline uint64_t utc_sync_now(const utc_sync_t *s, uint64_t uptime_ms)
{
  if (!s->synced) {
    return 0;
  }
  int64_t utc = (int64_t)uptime_ms + s->offset_ms;
  return utc > 0 ? (uint64_t)utc : 0;
}

#endif /* UTC_SYNC_H */
