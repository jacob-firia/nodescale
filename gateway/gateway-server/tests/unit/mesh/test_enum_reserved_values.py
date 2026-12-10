# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""An enum can hold numbers for values defined elsewhere, and nothing here takes them.

When two lines of development each add values to one enum, a number the other
line already gave to a different value would be read as two different things by
a node and a gateway built from the two. A reservation makes the data model
refuse that before anything is built.
"""

from __future__ import annotations

import pytest

from src.mesh.feature_encoder import EnumDef, EnumValue
from src.mesh.features_desc import NODE_SET, get_registry


def test_a_value_on_a_reserved_number_is_refused() -> None:
    with pytest.raises(ValueError, match=r"x_t: reserved numbers used: X_NEW = 8 \(elsewhere\)"):
        EnumDef("x_t", [EnumValue("X_NONE", 0), EnumValue("X_NEW", 8)], reserved={8: "elsewhere"})


def test_values_around_a_reservation_are_accepted() -> None:
    enum = EnumDef("x_t", [EnumValue("X_NONE", 0), EnumValue("X_NEXT", 9)], reserved={8: "elsewhere"})
    assert [ev.value for ev in enum.values] == [0, 9]


def _enum(feature: str, name: str) -> EnumDef:
    return next(e for e in get_registry().features[feature].enums if e.name == name)


def test_the_signing_and_recovery_codes_hold_their_numbers() -> None:
    """The update and application error codes for signed images and self-recovery are
    defined on their numbers, with nothing left reserved for them."""
    ota = {ev.name: ev.value for ev in _enum(NODE_SET, "fw_ota_err_t").values}
    app = {ev.name: ev.value for ev in _enum("app", "app_err_t").values}
    assert (ota["FW_OTA_ERR_REVERTED"], ota["FW_OTA_ERR_REVERT_PENDING"], ota["FW_OTA_ERR_SIGNATURE"]) == (8, 9, 10)
    assert (app["APP_ERR_UNSIGNED"], app["APP_ERR_BAD_SIGNATURE"], app["APP_ERR_NO_SITE_KEY"]) == (14, 15, 16)
    assert not _enum(NODE_SET, "fw_ota_err_t").reserved
    assert not _enum("app", "app_err_t").reserved
