# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""The device-side commissioned flag — the gateway's single declaration of it.

Every gateway write of commissioned state names the property through these
constants, so the whole gateway side moves by editing one file, and the
descriptor here has to match the one the firmware generates from.

The name, key, type and access below are chosen, not read off the device.
`node` because it is the always-on base
set and the flag applies to every device type, not just one pack's; RW_NV because
an administrative state has to survive a power cycle and be replayed to a
replacement device — plain RW would report success against firmware that never
stored it, which is a false green in exactly the case that matters.

`tests/unit/architecture/test_invariant_commissioned_property_contract.py`
asserts the shared schema still agrees with these values. If the two drift
apart, the test names the exact field that moved — instead of the gateway
quietly writing a property the device ignores.
"""

from src.mesh.feature_encoder import PropAccess, PropType
from src.mesh.features_desc import NODE_SET

#: Feature set carrying the flag.
COMMISSIONED_FEATURE_SET = NODE_SET

#: Property name within that feature set.
COMMISSIONED_PROPERTY = "commissioned"

#: CBOR integer key. Not 29: the shared schema gives 29 to `fwMainSta`, the head of the
#: contiguous 29-34 OTA block the firmware drives. Keys 7, 8 and 20 are free
#: but retired -- reusing one would make an old device's stale value decode as
#: this flag.
COMMISSIONED_CBOR_KEY = 35

#: Wire type.
COMMISSIONED_TYPE = PropType.BOOL

#: Access class. RW_NV, not RW — see the module docstring.
COMMISSIONED_ACCESS = PropAccess.RW_NV

#: Value a device reports before anyone has commissioned it. The default is
#: not-commissioned, so a freshly discovered node is never in service by
#: accident).
COMMISSIONED_DEFAULT = False
