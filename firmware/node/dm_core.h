// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/* dm_core — the core's side of the data model (TheoryOfOps.md 5.3 to 5.5).
 *
 * Starts the engine with the feature mask and NV values, reports gateway
 * writes to NV and to the application, and gives the bench the `dm` and
 * `features` commands. Runs in AppMain.
 */
#pragma once
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

// The console's reply while an application holds the data model (dm.batch()).
// A command that reads the data model takes the lock with data_model_lock(0)
// and gives this reply when it is held: AppMain never waits for the lock, so
// the gateway protocol and the watchdog feed keep running however long the
// batch.
#define DM_CORE_BUSY_REPLY "\r\nthe data model is busy (the application holds it); try again"

// Read the feature mask from NV, add @p core_sets (the sets the core reports
// whatever the stored mask says: thrdnet on a Thread node), initialise the
// compiled-in sets, restore their NV properties and register the commands.
// Call from AppMain before the VM starts.
void dm_core_init(uint32_t core_sets);

// Resolve the core sets an application needs (its bundle's "core") to their
// enable bits. False, with @p why, when this core has no set of a name.
bool dm_core_required_mask(const char *const *names, size_t n, uint32_t *mask, char *why, size_t why_size);

// Enable @p required (an application's core sets) on top of the operator's
// mask, and only them: the last application's are dropped. Data model lock
// held.
void dm_core_require(uint32_t required);

// The gateway wrote properties of the sets whose slots are in @p mask
// (data_model_take_written_mask()): persist the NV ones and tell the
// application. Call from AppMain with the data model's lock held.
void dm_core_props_written(uint32_t mask);

// The gateway wrote to the guarded groups in @p mask
// (data_model_take_guard_mask()): ask the application (nodescale.dm.validate).
// AppMain, the data model's lock held.
void dm_core_guards_pending(uint32_t mask);

// The application's verdict on @p generation of @p guard (0 accepts), from the
// VM task: applied on AppMain, which commits and notifies an accepted write.
void dm_core_guard_verdict(int guard, uint32_t generation, uint8_t code);
