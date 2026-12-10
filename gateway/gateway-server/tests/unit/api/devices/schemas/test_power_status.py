# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""The core's power status: the generic battery reading, and nothing product-specific.

A product whose devices report more serves its own power status model, which
declares these fields and its own (``response_models["power_status"]``,
``power_status_fields``); composing it refuses a model that lacks one of
these, so a field moved or renamed here changes every product's.
"""

import pytest

from src.core.devices.schemas.base import NodeLiveStatus, PowerStatus

pytestmark = pytest.mark.unit


def test_power_status_is_the_generic_reading_in_order() -> None:
    assert list(PowerStatus.model_fields) == [
        "v_in",
        "i_in",
        "v_bat",
        "i_bat",
        "tmp_bat",
        "bat_soc",
        "input_power_watts",
        "battery_power_watts",
    ]


def test_every_power_status_field_is_optional() -> None:
    """A device fills what it reports; the rest stays empty."""
    status = PowerStatus()
    assert all(value is None for value in status.model_dump().values())


def test_the_node_status_nests_the_power_status() -> None:
    assert NodeLiveStatus.model_fields["power"].annotation == PowerStatus | None
