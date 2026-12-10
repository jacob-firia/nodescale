# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""What an operator may set on a radio's mesh, and what is refused before anything is written."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from src.core.gateway.use_cases.schemas.mesh_config_schemas import (
    MeshTuning,
    MeshTuningUpdate,
    ThreadSettingsUpdate,
    WisunSettings,
    WisunSettingsUpdate,
)

pytestmark = pytest.mark.unit


def test_tuning_defaults() -> None:
    assert MeshTuning().model_dump(by_alias=False) == {
        "polling_interval": 5,
        "advertisement_interval": 10,
        "offline_timeout": 30,
        "rpc_timeout": 10,
        "max_failed_polls": 3,
    }


@pytest.mark.parametrize(
    ("field", "low", "high"),
    [
        ("polling_interval", 1, 120),
        ("advertisement_interval", 5, 60),
        ("offline_timeout", 5, 600),
        ("rpc_timeout", 4, 30),
        ("max_failed_polls", 1, 10),
    ],
)
def test_tuning_bounds(field: str, low: int, high: int) -> None:
    for model in (MeshTuning, MeshTuningUpdate):
        assert getattr(model(**{field: low}), field) == low
        assert getattr(model(**{field: high}), field) == high
        for out in (low - 1, high + 1):
            with pytest.raises(ValidationError):
                model(**{field: out})


def test_a_tuning_update_leaves_out_what_it_does_not_change() -> None:
    assert MeshTuningUpdate(polling_interval=7).model_dump(by_alias=False, exclude_none=True) == {"polling_interval": 7}


def test_wisun_defaults_are_the_shipped_wsbrd_conf() -> None:
    wisun = WisunSettings(network_name="Lab-Net-1")
    assert (wisun.domain, wisun.size, wisun.chan_plan_id, wisun.phy_mode_id, wisun.enable_lfn) == (
        "NA",
        "MEDIUM",
        1,
        3,
        True,
    )
    assert wisun.tx_power is None


@pytest.mark.parametrize("name", ["", "x" * 33, "back\\slash", "line\nbreak", "naïve"])
def test_a_wisun_name_the_radio_file_cannot_carry_is_refused(name: str) -> None:
    with pytest.raises(ValidationError):
        WisunSettings(network_name=name)


@pytest.mark.parametrize("name", ["my site", "node#1", "a/b", "UNCONFIGURED", "x" * 33, ""])
def test_a_wisun_name_an_operator_sets_follows_the_node_rule(name: str) -> None:
    # A node splits its `wisun name` command on whitespace, so "my site" would
    # reach the nodes as "my". The rename routes refuse the same names.
    with pytest.raises(ValidationError, match="letters, numbers|at most|at least|pattern"):
        WisunSettingsUpdate(network_name=name)


@pytest.mark.parametrize("name", ["Lab-Net-1", "site_7.b", "x" * 32])
def test_a_wisun_name_inside_the_rule_is_taken(name: str) -> None:
    assert WisunSettingsUpdate(network_name=name).network_name == name


def test_a_wisun_name_read_from_a_radio_file_may_be_one_an_operator_could_not_set() -> None:
    # A radio file written by hand keeps its name visible, so the operator sees what the radio runs.
    assert WisunSettings(network_name="my site").network_name == "my site"


def test_a_thread_name_is_at_most_16_bytes() -> None:
    ThreadSettingsUpdate(network_name="x" * 16)
    with pytest.raises(ValidationError):
        ThreadSettingsUpdate(network_name="x" * 17)


@pytest.mark.parametrize("channels", [[], [10], [27], [15, 15]])
def test_thread_channels_are_2p4ghz_and_listed_once(channels: list[int]) -> None:
    with pytest.raises(ValidationError):
        ThreadSettingsUpdate(network_name="n", channels=channels)


@pytest.mark.parametrize("key", ["0" * 31, "0" * 33, "G" * 32, "A" * 32])
def test_a_thread_network_key_is_32_lowercase_hex_digits(key: str) -> None:
    with pytest.raises(ValidationError):
        ThreadSettingsUpdate(network_name="n", network_key=key)


def test_an_empty_thread_network_key_asks_for_the_default() -> None:
    assert ThreadSettingsUpdate(network_name="n", network_key="").network_key == ""
