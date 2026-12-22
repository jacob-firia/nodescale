// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/* rejoin_net — the old network across an admitted node's ask to be admitted
 * again (core/thread_rejoin.h says when; this does the dataset's part).
 *
 * An ask never clears the network the node holds. It keeps a copy of
 * OpenThread's active dataset (NV_OLD_NET), then writes the same dataset back
 * with the broadcast PAN ID, which the joiner discovers on. The network key
 * stays as it was, so OpenThread keeps its key sequence and what it knows of
 * its neighbors' frame counters (a new key would start both over;
 * KeyManager::SetNetworkKey), and its own counters only ever go up. Putting
 * the copy back is the same write the other way. A reset at any step leaves
 * either the old dataset, the old dataset with the broadcast PAN, or a
 * commissioner's new one, and the copy beside the last two; rejoin_net_boot
 * sorts them out.
 *
 * Every function: the stack lock held, Thread off (no MLE role), so OpenThread
 * applies a dataset write at once. tests/test_rejoin_net.c resets it at each
 * write, inside each of OpenThread's, and at each step of the key repair.
 */

#ifndef REJOIN_NET_H
#define REJOIN_NET_H

#include <stdbool.h>

#include <openthread/instance.h>

#include "thread_rejoin_link.h"

// This image's NVM3 record for the copy (svc_net.c lists the others).
#define NV_OLD_NET 0x00003U

/* Keep the copy, then clear the PAN ID. False: nothing changed but, perhaps, a
 * copy of the same dataset kept. */
bool rejoin_net_leave(otInstance *ot);

/* The copy back as the active dataset, then the copy goes. False: no copy, or
 * OpenThread refused it (the copy then stays). */
bool rejoin_net_put_back(otInstance *ot);

/* The copy goes (the node is on the new network). */
void rejoin_net_drop(void);

/* At a start: what a reset in the middle of an ask left. */
thread_rejoin_left_t rejoin_net_boot(otInstance *ot);

/* Before OpenThread's instance starts, which reads the active dataset. A reset
 * inside OpenThread's own dataset write (it destroys the stored network key and
 * PSKc, imports each again, then saves the rest) can leave one key the dataset
 * holds stored and another not. OpenThread's read then imports them all, the
 * one still there fails as already present, and a build with asserts stops
 * there at every start; one without keeps the stored key and imports the other
 * as its record's cleared value. This imports the missing one the same way
 * first, so both builds read the same dataset: the stored key kept, the other
 * zeros (rejoin_net_boot puts the old network back from the copy when an ask
 * holds one, and takes a zero network key for a torn one). Keys all stored or
 * all gone, a key the dataset holds no TLV for, and the copy are left alone. */
void rejoin_net_repair_keys(void);

#endif /* REJOIN_NET_H */
