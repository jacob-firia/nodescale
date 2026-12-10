// SPDX-License-Identifier: Apache-2.0
// Copyright Firia, Inc. and NodeScale contributors
//
// dk_fg25_app keeps packet trace off and names no trace pins. The .slcp
// turns the trace mode off; the sl_rail_util_pti_config.h that slc writes
// into config/ also carries the radio board's trace pins (DOUT on PD03,
// DFRAME on PD04), which RAIL's trace init then stores although the mode is
// off. The image is built without them, so this folder sits
// ahead of config/ on the include path (CMakeLists.txt): this header reads
// the generated one, then removes the four pin settings. The SDK's board
// header slc writes it from is pinned beside the include path.
#include_next "sl_rail_util_pti_config.h"

#undef SL_RAIL_UTIL_PTI_DOUT_PORT
#undef SL_RAIL_UTIL_PTI_DOUT_PIN
#undef SL_RAIL_UTIL_PTI_DFRAME_PORT
#undef SL_RAIL_UTIL_PTI_DFRAME_PIN
