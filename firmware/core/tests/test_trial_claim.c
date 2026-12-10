// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

// trial_claim() (firmware/node/trial_plan.h) across two real threads: the VM
// task's pass before its rename and the event loop's failure race for one
// trial, released together, many times over. Exactly one holds it each time,
// never both and never neither; and a failure that finds the pass's rename
// refused takes the trial over from it, as bundle_mgr.c's trial_failed()
// does once the VM answers. The host's threads stand in for the M33's tasks:
// the same compare-and-swap builtin, on another core's memory model, so the
// node's own preemption shows only on a board.

#include <assert.h>
#include <pthread.h>
#include <sched.h>
#include <stdio.h>
#include <unistd.h>

#include "trial_plan.h"

// Enough to see both sides win on a host with two cores; each wait yields,
// so a runner with one core (CI's can be) takes turns instead of spinning
// out its time slice every round.
#define ROUNDS 20000

static volatile uint8_t s_claim;
static volatile int s_round;          // the round both threads are released into
static volatile int s_done[2];        // the last round each finished
static volatile bool s_won[2];        // whether each held the claim that round

static void *side(void *arg)
{
  int me = (int)(long)arg;
  uint8_t who = me == 0 ? TRIAL_CLAIM_PASS : TRIAL_CLAIM_FAIL;
  for (int r = 1; r <= ROUNDS; r++) {
    while (__atomic_load_n(&s_round, __ATOMIC_ACQUIRE) < r) {
      sched_yield();
    }
    // A short wait of a varying length, different on each side, so neither
    // side is always the first to reach the claim once both are released.
    for (volatile int i = (r * (me ? 7 : 13)) % 64; i > 0; i--) {
    }
    s_won[me] = trial_claim(&s_claim, who, false);
    __atomic_store_n(&s_done[me], r, __ATOMIC_RELEASE);
  }
  return NULL;
}

int main(void)
{
  pthread_t t[2];
  for (long i = 0; i < 2; i++) {
    assert(pthread_create(&t[i], NULL, side, (void *)i) == 0);
  }
  int passes = 0, failures = 0;
  for (int r = 1; r <= ROUNDS; r++) {
    __atomic_store_n(&s_claim, TRIAL_CLAIM_NONE, __ATOMIC_SEQ_CST);
    __atomic_store_n(&s_round, r, __ATOMIC_RELEASE);
    while (__atomic_load_n(&s_done[0], __ATOMIC_ACQUIRE) < r || __atomic_load_n(&s_done[1], __ATOMIC_ACQUIRE) < r) {
      sched_yield();
    }
    assert(s_won[0] != s_won[1]);   // exactly one
    assert(s_claim == (s_won[0] ? TRIAL_CLAIM_PASS : TRIAL_CLAIM_FAIL));
    passes += s_won[0];
    failures += s_won[1];
  }
  for (int i = 0; i < 2; i++) {
    assert(pthread_join(t[i], NULL) == 0);
  }
  // Each side won some: the two did race. A host that runs them one after
  // the other cannot show it: one core online, or a container held to one
  // core's time while it reports more (a CI runner can be). Exactly one each
  // round, checked above, is what must hold everywhere; a host that never
  // let them race says so rather than failing.
  if (passes == 0 || failures == 0) {
    printf("test_trial_claim: note: one side won every round (%ld cores online); this host did not race them\n",
           sysconf(_SC_NPROCESSORS_ONLN));
  }

  // Each side asks again and keeps what it holds; the pass, once its rename
  // is refused, gives the trial to the failure, never the other way.
  uint8_t claim = TRIAL_CLAIM_NONE;
  assert(trial_claim(&claim, TRIAL_CLAIM_PASS, false) && trial_claim(&claim, TRIAL_CLAIM_PASS, false));
  assert(!trial_claim(&claim, TRIAL_CLAIM_FAIL, false));
  assert(trial_claim(&claim, TRIAL_CLAIM_FAIL, true));
  claim = TRIAL_CLAIM_NONE;
  assert(trial_claim(&claim, TRIAL_CLAIM_FAIL, false) && !trial_claim(&claim, TRIAL_CLAIM_PASS, true));
  printf("test_trial_claim: %d rounds, the pass won %d and the failure %d, one each time\n", ROUNDS, passes,
         failures);
  return 0;
}
