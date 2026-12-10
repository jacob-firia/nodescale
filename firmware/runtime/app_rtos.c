// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

// The NodeScale runtime on CMSIS-OS2 (app.h, app_port.h): AppMain is a task
// waiting on a message queue, and delayed and periodic events are RTOS
// timers, whose callbacks run in the timer service task and post to it. The
// radios' images use it, beside their stacks' own tasks.
#include <assert.h>
#include <stdbool.h>

#include "app.h"
#include "app_port.h"
#include "app_log.h"
#include "cmsis_os2.h"

static osMessageQueueId_t g_evtq;

// How long the loop waits for an event while a loop poll is set, in kernel
// ticks.
static uint32_t g_loop_poll_ticks = osWaitForever;

// Context for delayed one-shot events (static pool)
typedef struct {
  AppEventHandler_t func;
  void *arg;
  osTimerId_t timer_id;
  bool in_use;
} DelayedEventContext_t;

#define MAX_PENDING_DELAYED_EVENTS 16
static DelayedEventContext_t g_delayed_events[MAX_PENDING_DELAYED_EVENTS];

// Main application task "AppMain" - runs the main event loop
static void app_task(void *args)
{
  (void) args;

  app_start();

  // Main event loop
  while (1) {
    // Track queue depth
    uint32_t queue_count = osMessageQueueGetCount(g_evtq);

    AppEvent_t e;
    osStatus_t status = osMessageQueueGet(g_evtq, &e, NULL, g_loop_poll_ticks);

    app_loop_pass((status == osOK) ? &e : NULL, queue_count);
  }
}

void app_port_set_poll_period(uint32_t period_ms)
{
  if (period_ms == 0) {
    g_loop_poll_ticks = osWaitForever;
    return;
  }
  uint32_t ticks = (uint32_t)(((uint64_t)period_ms * osKernelGetTickFreq()) / 1000U);
  g_loop_poll_ticks = (ticks == 0) ? 1 : ticks;
}

void app_main_start(uint32_t stack_bytes)
{
  g_evtq = osMessageQueueNew(10, sizeof(AppEvent_t), NULL);
  assert(g_evtq != NULL);

  const osThreadAttr_t attr = {
    .name       = "AppMain",
    .attr_bits  = osThreadDetached,
    .stack_size = stack_bytes,
    .priority   = osPriorityAboveNormal,
  };
  osThreadId_t id = osThreadNew(app_task, NULL, &attr);
  assert(id != NULL);
  (void)id;  // assert() compiles out of release builds
}

bool post_event(const AppEvent_t *e)
{
  if (osMessageQueuePut(g_evtq, e, 0, 0) != osOK) {
    app_loop_dropped(1);
    return false;
  }
  return true;
}

// One-shot timer callback - executes in timer service task context
static void delayed_event_timer_callback(void *arg)
{
  DelayedEventContext_t *ctx = (DelayedEventContext_t *)arg;

  // Post the event to the main event loop
  post_event_handler(ctx->func, ctx->arg);

  // Clean up: delete the timer and free the slot
  osTimerDelete(ctx->timer_id);
  ctx->in_use = false;
}

void post_event_handler_delayed(AppEventHandler_t func, void *arg, uint32_t delay_ms)
{
  if (func == NULL || delay_ms == 0) {
    // If no delay, just post immediately
    if (func != NULL) {
      post_event_handler(func, arg);
    }
    return;
  }

  // Find a free slot in the static pool
  DelayedEventContext_t *ctx = NULL;
  for (int i = 0; i < MAX_PENDING_DELAYED_EVENTS; i++) {
    if (!g_delayed_events[i].in_use) {
      ctx = &g_delayed_events[i];
      ctx->in_use = true;
      break;
    }
  }

  if (ctx == NULL) {
    app_log_level(APP_LOG_LEVEL_ERROR, "ERROR: No free slots for delayed event\n");
    return;
  }

  ctx->func = func;
  ctx->arg = arg;
  ctx->timer_id = NULL;

  // Create a one-shot timer
  osTimerAttr_t timer_attr = {
    .name = "DelayedEvent",
    .attr_bits = 0,
    .cb_mem = NULL,
    .cb_size = 0
  };

  osTimerId_t timer_id = osTimerNew(delayed_event_timer_callback, osTimerOnce, ctx, &timer_attr);
  if (timer_id == NULL) {
    app_log_level(APP_LOG_LEVEL_ERROR, "ERROR: Failed to create delayed event timer\n");
    ctx->in_use = false;
    return;
  }

  ctx->timer_id = timer_id;

  // Start the one-shot timer
  if (osTimerStart(timer_id, delay_ms) != osOK) {
    app_log_level(APP_LOG_LEVEL_ERROR, "ERROR: Failed to start delayed event timer\n");
    osTimerDelete(timer_id);
    ctx->in_use = false;
    return;
  }
}

// Periodic timer callback - executes in timer service task context
static void periodic_timer_callback(void *arg)
{
  PeriodicEventHandler_t handler = (PeriodicEventHandler_t)arg;

  // Post the periodic event to the main event loop (AppMain task)
  post_event_handler(handler, NULL);
}

// Direct periodic timer callback - runs the handler in timer service task
// context, skipping the AppMain queue
static void direct_timer_callback(void *arg)
{
  PeriodicEventHandler_t handler = (PeriodicEventHandler_t)arg;

  handler(NULL);
}

static osTimerId_t start_periodic_timer(osTimerFunc_t callback, PeriodicEventHandler_t handler,
                                        uint32_t period_ms, const char *name)
{
  if (handler == NULL || period_ms == 0) {
    app_log_level(APP_LOG_LEVEL_ERROR, "ERROR: Invalid periodic event parameters\n");
    return NULL;
  }

  // Create the CMSIS-OS2 timer with the handler function as the argument
  osTimerAttr_t timer_attr = {
    .name = name,
    .attr_bits = 0,
    .cb_mem = NULL,
    .cb_size = 0
  };

  osTimerId_t timer_id = osTimerNew(callback, osTimerPeriodic, (void*)handler, &timer_attr);
  if (timer_id == NULL) {
    app_log_level(APP_LOG_LEVEL_ERROR, "ERROR: Failed to create periodic timer\n");
    return NULL;
  }

  // Start the timer
  if (osTimerStart(timer_id, period_ms) != osOK) {
    app_log_level(APP_LOG_LEVEL_ERROR, "ERROR: Failed to start periodic timer\n");
    osTimerDelete(timer_id);
    return NULL;
  }

  return timer_id;
}

app_timer_t register_periodic_event(PeriodicEventHandler_t handler, uint32_t period_ms)
{
  osTimerId_t timer_id = start_periodic_timer(periodic_timer_callback, handler,
                                              period_ms, "PeriodicTimer");
  if (timer_id != NULL) {
    app_log_level(APP_LOG_LEVEL_INFO, "Registered periodic event: handler=%p, period=%lu ms\n", (void*)handler, (unsigned long)period_ms);
  }

  return timer_id;
}

app_timer_t register_periodic_timer_direct(PeriodicEventHandler_t handler, uint32_t period_ms)
{
  osTimerId_t timer_id = start_periodic_timer(direct_timer_callback, handler,
                                              period_ms, "DirectTimer");
  if (timer_id != NULL) {
    app_log_level(APP_LOG_LEVEL_INFO, "Registered direct timer: handler=%p, period=%lu ms\n", (void*)handler, (unsigned long)period_ms);
  }

  return timer_id;
}

void app_timer_cancel(app_timer_t timer)
{
  if (timer != NULL) {
    (void)osTimerDelete((osTimerId_t)timer);
  }
}
