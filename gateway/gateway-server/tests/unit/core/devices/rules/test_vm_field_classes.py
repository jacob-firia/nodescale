# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""The change-class registry, its composition from packs, and the change-key strip."""

from __future__ import annotations

from typing import TYPE_CHECKING, ClassVar

import pytest

from src.core.devices.aggregate.view_model_cache import _stable_vm_key, time_volatile_fields
from src.core.devices.rules.vm_field_classes import (
    BASE_FIELD_CLASSES,
    VM_FIELD_CLASSES,
    ChangeClass,
    VmFieldClasses,
    strip,
)

if TYPE_CHECKING:
    from src.core.devices.rules.vm_field_classes import StripTree

pytestmark = pytest.mark.unit

S = ChangeClass.STABLE
V = ChangeClass.VOLATILE_AT_SOURCE
R = ChangeClass.REQUEST_TIME

# A pack's sub-model: one reading, a countdown of its own, and the shared fields again.
GAUGE = {**BASE_FIELD_CLASSES, "level": V, "drain.remainingSeconds": R, "drain.mode": S}


def test_the_core_alone_classifies_the_shared_fields_and_the_discriminator() -> None:
    registry = VmFieldClasses()

    assert dict(registry.field_classes) == {**BASE_FIELD_CLASSES, "kind": S}
    assert registry.sub_models == ()


def test_the_fields_the_core_takes_out_of_the_change_key_are_exactly_these() -> None:
    """A deliberate list: moving a shared field in or out of the key shows up here in review."""
    assert VmFieldClasses().paths_of(R) == {
        "lastSeen",
        "nextPollAt",
        "pollIntervalSec",
        "secondsSinceLastHeard",
        "expectedDownState.elapsedSeconds",
    }


def test_a_pack_s_sub_model_is_classified_under_its_name() -> None:
    registry = VmFieldClasses()
    registry.install([("gauge", GAUGE)])

    assert registry.sub_models == ("gauge",)
    assert registry.field_classes["gauge.level"] is V
    assert registry.field_classes["gauge.drain.remainingSeconds"] is R
    assert registry.field_classes["lastSeen"] is R


def test_the_strip_tree_holds_each_level_s_paths_in_both_spellings() -> None:
    registry = VmFieldClasses()
    registry.install([("gauge", GAUGE)])
    tree = registry.strip_tree

    assert tree["lastSeen"] is None
    assert tree["last_seen"] is None
    assert tree["drain"] == {"remainingSeconds": None, "remaining_seconds": None}
    assert "level" not in tree


def test_a_sub_model_two_packs_classify_is_refused_and_the_installed_classes_kept() -> None:
    registry = VmFieldClasses()
    registry.install([("gauge", GAUGE)])

    with pytest.raises(ValueError, match="sub-model 'dial' is classified twice"):
        registry.install([("dial", {"level": V}), ("dial", {"level": S})])
    assert registry.sub_models == ("gauge",)


def test_a_sub_model_named_like_a_core_field_is_refused() -> None:
    with pytest.raises(ValueError, match="sub-model 'lastSeen' is a field the core classifies"):
        VmFieldClasses().install([("lastSeen", {"level": V})])


def test_reset_returns_to_the_core_alone() -> None:
    registry = VmFieldClasses()
    registry.install([("gauge", GAUGE)])

    registry.reset()

    assert registry.sub_models == ()
    assert "drain" not in registry.strip_tree


class TestStrip:
    tree: ClassVar[StripTree] = {"lastSeen": None, "hold": {"remainingSeconds": None}, "links": {"[]": {"eta": None}}}

    def test_removes_nested_and_list_item_paths_and_keeps_the_rest(self) -> None:
        vm = {"lastSeen": "t", "name": "Row 1", "links": [{"label": "Open", "eta": 9}]}
        assert strip(vm, self.tree) == {"name": "Row 1", "links": [{"label": "Open"}]}

    def test_does_not_mutate_its_input(self) -> None:
        vm = {"hold": {"mode": "MANUAL", "remainingSeconds": 30}}
        strip(vm, self.tree)
        assert vm == {"hold": {"mode": "MANUAL", "remainingSeconds": 30}}

    def test_a_value_of_the_wrong_shape_is_left_alone(self) -> None:
        assert strip({"hold": None, "links": 7}, self.tree) == {"hold": None, "links": 7}


class TestTheChangeKey:
    """Fields that move with poll timing must not make a still device count as changed."""

    def test_the_names_the_cache_strips_at_each_level_are_the_core_s(self) -> None:
        VM_FIELD_CLASSES.reset()
        assert time_volatile_fields() == {
            "last_seen",
            "lastSeen",
            "seconds_since_last_heard",
            "secondsSinceLastHeard",
            "next_poll_at",
            "nextPollAt",
            "poll_interval_sec",
            "pollIntervalSec",
        }

    def test_the_measured_poll_cycle_is_out_of_the_key(self) -> None:
        assert _stable_vm_key({"pollIntervalSec": 5.0}) == _stable_vm_key({"pollIntervalSec": 5.3})

    def test_an_expected_down_chip_counting_up_is_out_of_the_key(self) -> None:
        def chip(elapsed: int) -> dict[str, object]:
            return {"expectedDownState": {"label": "Rebooting…", "elapsedSeconds": elapsed}}

        assert _stable_vm_key(chip(20)) == _stable_vm_key(chip(40))

    def test_a_sub_model_s_countdown_and_freshness_are_out_of_the_key(self) -> None:
        VM_FIELD_CLASSES.install([("gauge", GAUGE)])

        def vm(**gauge: object) -> dict[str, object]:
            return {"kind": "gauge", "gauge": {"level": 3, "drain": {"mode": "slow"}, **gauge}}

        early = vm(lastSeen="12:00:00", drain={"mode": "slow", "remainingSeconds": 30})
        later = vm(lastSeen="12:00:05", drain={"mode": "slow", "remainingSeconds": 25})
        assert _stable_vm_key(early) == _stable_vm_key(later)

    def test_a_sub_model_dumped_by_field_name_is_stripped_too(self) -> None:
        VM_FIELD_CLASSES.install([("gaugeBlock", GAUGE)])

        early = {"gauge_block": {"level": 3, "last_seen": "12:00:00"}}
        later = {"gauge_block": {"level": 3, "last_seen": "12:00:05"}}
        assert _stable_vm_key(early) == _stable_vm_key(later)

    def test_a_sub_model_s_real_change_is_still_a_change(self) -> None:
        VM_FIELD_CLASSES.install([("gauge", GAUGE)])

        assert _stable_vm_key({"gauge": {"level": 3}}) != _stable_vm_key({"gauge": {"level": 4}})
