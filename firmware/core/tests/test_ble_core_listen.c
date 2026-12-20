// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

// The application's listen in firmware/node/ble_core.c (ble_core.h): what the
// core holds, replays and reports through ble_core_listening(), against the
// real file with the coprocessor link client, AppMain's queue, the RTOS, the
// console and the VM stubbed. One thread plays both sides: the test is the VM,
// and the semaphore's wait runs what the VM posted to AppMain.
//
// It checks that a listen is listening only once the coprocessor accepts it,
// from the call or from a session's replay; that a refusal, either way, drops
// it so no later session sends it again; that a listen made while the link is
// down returns OK and is not listening until a session's replay is accepted;
// and that one the coprocessor did not answer is kept, so the application's
// release still sends the stop.

#include <stdio.h>
#include <string.h>

#include "app.h"
#include "ble_core.h"
#include "cli.h"
#include "cmsis_os2.h"
#include "coproc_link_client.h"
#include "vm.h"

static int s_failures;

#define CHECK(cond)                                                     \
  do {                                                                  \
    if (!(cond)) {                                                      \
      printf("FAIL %s:%d: %s\n", __FILE__, __LINE__, #cond);            \
      s_failures++;                                                     \
    }                                                                   \
  } while (0)

// ----------------------------------------------------------- AppMain

#define QUEUE_MAX 8
static struct {
  AppEventHandler_t fn;
  void *arg;
} s_queue[QUEUE_MAX];
static int s_queued;

bool post_event_handler(AppEventHandler_t func, void *arg)
{
  if (s_queued == QUEUE_MAX) {
    return false;
  }
  s_queue[s_queued].fn = func;
  s_queue[s_queued].arg = arg;
  s_queued++;
  return true;
}

void post_event_handler_delayed(AppEventHandler_t func, void *arg, uint32_t delay_ms)
{
  (void)func;
  (void)arg;
  (void)delay_ms;
}

static void run_main(void)
{
  for (int i = 0; i < s_queued; i++) {
    s_queue[i].fn(s_queue[i].arg);
  }
  s_queued = 0;
}

uint64_t get_system_time_ms(void) { return 1000; }
uint64_t core_uptime_ms(void) { return 1000; }

// ----------------------------------------------------------- the RTOS

static int s_mutex;
static int s_sem;
static int s_released;

uint32_t osKernelGetTickCount(void) { return 1000; }
uint32_t osKernelGetTickFreq(void) { return 1000; }
osMutexId_t osMutexNew(const osMutexAttr_t *attr) { (void)attr; return &s_mutex; }
osStatus_t osMutexAcquire(osMutexId_t m, uint32_t timeout) { (void)m; (void)timeout; return osOK; }
osStatus_t osMutexRelease(osMutexId_t m) { (void)m; return osOK; }

osSemaphoreId_t osSemaphoreNew(uint32_t max_count, uint32_t initial_count, const osSemaphoreAttr_t *attr)
{
  (void)max_count;
  (void)initial_count;
  (void)attr;
  return &s_sem;
}

// The VM's wait: AppMain runs meanwhile; no answer by its end is a timeout.
osStatus_t osSemaphoreAcquire(osSemaphoreId_t sem, uint32_t timeout)
{
  (void)sem;
  (void)timeout;
  run_main();
  if (s_released == 0) {
    return osErrorTimeout;
  }
  s_released--;
  return osOK;
}

osStatus_t osSemaphoreRelease(osSemaphoreId_t sem)
{
  (void)sem;
  s_released++;
  return osOK;
}

// ----------------------------------------------- the coprocessor link client

static bool s_up;
static coproc_link_session_cb_t s_on_session;
// The coprocessor answers each request at once with s_answer, unless s_silent:
// then the request waits in s_cb for answer().
static int s_answer;
static bool s_silent;
static coproc_link_reply_cb_t s_cb;
static void *s_ctx;
static bool s_listen_req;
static int s_listens;              // ble_listen requests with UUIDs
static int s_stops;                // ble_listen requests without
static uint8_t s_buf[128];
static QCBOREncodeContext s_enc;

bool coproc_link_client_up(void) { return s_up; }
void coproc_link_client_on_event(const char *name, coproc_link_event_cb_t cb) { (void)name; (void)cb; }
void coproc_link_client_on_session(coproc_link_session_cb_t cb) { s_on_session = cb; }

QCBOREncodeContext *coproc_link_client_request(const char *name, coproc_link_reply_cb_t cb, void *ctx,
                                               uint32_t timeout_ms)
{
  (void)timeout_ms;
  s_listen_req = strcmp(name, COPROC_LINK_BLE_LISTEN) == 0;
  s_cb = cb;
  s_ctx = ctx;
  QCBOREncode_Init(&s_enc, (UsefulBuf){ s_buf, sizeof s_buf });
  return &s_enc;
}

static void answer(int status)
{
  coproc_link_reply_cb_t cb = s_cb;
  s_cb = NULL;
  if (cb != NULL) {
    cb(status, NULL, s_ctx);
  }
}

int coproc_link_client_send(void)
{
  UsefulBufC out;
  CHECK(QCBOREncode_Finish(&s_enc, &out) == QCBOR_SUCCESS);
  if (s_listen_req) {
    QCBORDecodeContext d;
    QCBORItem uuids;
    QCBORDecode_Init(&d, out, QCBOR_DECODE_MODE_NORMAL);
    QCBORDecode_GetNext(&d, &uuids);
    CHECK(uuids.uDataType == QCBOR_TYPE_ARRAY);
    if (uuids.val.uCount != 0) {
      s_listens++;
    } else {
      s_stops++;
    }
  }
  if (!s_silent) {
    answer(s_answer);
  }
  return 0;
}

void uart_send_packet(uart_hal_handle_t h, uint8_t *payload, size_t length)
{
  (void)h;
  (void)payload;
  (void)length;
}

// ---------------------------------------------------- the console and the VM

void cli_register(const char *name, cli_fn_t fn, const char *help)
{
  (void)name;
  (void)fn;
  (void)help;
}
uint32_t cli_defer(uint32_t timeout_ms) { (void)timeout_ms; return 1; }
void cli_reply(uint32_t seq, const char *text) { (void)seq; (void)text; }
void vm_post_ble(void) {}

// ------------------------------------------------------------------ tests

static const ble_listen_cfg_t BTHOME = { .uuids = { 0xFCD2 }, .n_uuids = 1, .duty_pct = 25, .window_ms = 1000 };
static const ble_listen_cfg_t OFF = { .n_uuids = 0 };

static void session(void)
{
  s_on_session(false);
  s_on_session(true);
}

// Each test starts with the link up, nothing held and the counts at zero.
static void reset(void)
{
  s_up = true;
  s_answer = COPROC_LINK_OK;
  s_silent = false;
  ble_core_release();
  run_main();
  s_listens = 0;
  s_stops = 0;
  s_released = 0;
}

static void test_accepted(void)
{
  reset();
  CHECK(!ble_core_listening());
  CHECK(ble_core_set_listen(&BTHOME) == COPROC_LINK_OK);
  CHECK(ble_core_listening());
  s_on_session(false);
  CHECK(!ble_core_listening());   // a new coprocessor session has not accepted it yet
  s_on_session(true);
  CHECK(s_listens == 2 && ble_core_listening());
  CHECK(ble_core_set_listen(&OFF) == COPROC_LINK_OK);
  CHECK(s_stops == 1 && !ble_core_listening());
  session();
  CHECK(s_listens == 2);
}

static void test_refused_with_the_link_up(void)
{
  reset();
  s_answer = COPROC_LINK_E_UNKNOWN;   // a coprocessor too old to know ble_listen
  CHECK(ble_core_set_listen(&BTHOME) == COPROC_LINK_E_UNKNOWN);
  CHECK(!ble_core_listening());
  session();
  session();
  CHECK(s_listens == 1);   // dropped: never sent again
  ble_core_release();
  run_main();
  CHECK(s_stops == 0);
}

static void test_held_then_refused(void)
{
  reset();
  s_up = false;
  CHECK(ble_core_set_listen(&BTHOME) == COPROC_LINK_OK);   // held for the next session
  CHECK(s_listens == 0 && !ble_core_listening());
  s_up = true;
  s_answer = COPROC_LINK_E_UNKNOWN;
  session();
  CHECK(s_listens == 1 && !ble_core_listening());
  session();
  session();
  CHECK(s_listens == 1);   // the refused replay is not sent again
}

static void test_held_then_accepted(void)
{
  reset();
  s_up = false;
  CHECK(ble_core_set_listen(&BTHOME) == COPROC_LINK_OK);
  CHECK(!ble_core_listening());
  s_up = true;
  session();
  CHECK(s_listens == 1 && ble_core_listening());
}

static void test_unanswered_is_kept_and_stopped(void)
{
  reset();
  s_silent = true;
  CHECK(ble_core_set_listen(&BTHOME) == COPROC_LINK_E_TIMEOUT);   // the VM gave up waiting
  CHECK(!ble_core_listening());
  answer(COPROC_LINK_E_TIMEOUT);   // and then the client did
  CHECK(!ble_core_listening());
  session();
  CHECK(s_listens == 2);   // still held: replayed
  answer(COPROC_LINK_E_TIMEOUT);
  CHECK(!ble_core_listening());
  s_silent = false;
  ble_core_release();
  run_main();
  CHECK(s_stops == 1);   // the coprocessor may be listening: stop it
  session();
  CHECK(s_listens == 2);
}

static void test_late_answer(void)
{
  reset();
  s_silent = true;
  CHECK(ble_core_set_listen(&BTHOME) == COPROC_LINK_E_TIMEOUT);
  answer(COPROC_LINK_OK);   // before the client's own timeout
  CHECK(ble_core_listening());
  s_released = 0;           // the answer's wake, which the VM no longer waits for
}

static void test_an_earlier_listens_answer_is_ignored(void)
{
  reset();
  s_up = false;
  CHECK(ble_core_set_listen(&BTHOME) == COPROC_LINK_OK);
  s_up = true;
  s_silent = true;
  session();                        // the replay waits for its answer
  coproc_link_reply_cb_t cb = s_cb;
  void *ctx = s_ctx;
  s_silent = false;
  CHECK(ble_core_set_listen(&BTHOME) == COPROC_LINK_OK);   // a new listen, accepted
  CHECK(ble_core_listening());
  cb(COPROC_LINK_E_UNKNOWN, NULL, ctx);   // the replay's refusal arrives late
  CHECK(ble_core_listening());
  session();
  CHECK(s_listens == 3);   // the new listen is still held
}

int main(void)
{
  ble_core_init();
  CHECK(s_on_session != NULL);

  test_accepted();
  test_refused_with_the_link_up();
  test_held_then_refused();
  test_held_then_accepted();
  test_unanswered_is_kept_and_stopped();
  test_late_answer();
  test_an_earlier_listens_answer_is_ignored();

  CHECK(s_queued == 0);
  if (s_failures != 0) {
    printf("test_ble_core_listen: %d failed\n", s_failures);
    return 1;
  }
  printf("test_ble_core_listen: ok\n");
  return 0;
}
