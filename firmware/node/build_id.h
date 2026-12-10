// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/* build_id: what this image was built from, for `version` (sys_core.c).
 *
 * build_id_commit is the git commit (9 hex digits), with "-dirty" when the
 * tree had uncommitted changes, or "unknown" outside a git checkout;
 * build_id_time is when the build ran. Both are written at every build
 * (build_id.cmake), so two builds of one tree differ only in the time.
 */
#pragma once

extern const char build_id_commit[];
extern const char build_id_time[];
