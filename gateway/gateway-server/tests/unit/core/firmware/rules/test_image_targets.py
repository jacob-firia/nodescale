# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""The image-target table the packs supply: what it refuses, and the orders it gives."""

from __future__ import annotations

import dataclasses

import pytest

from src.core.firmware.rules.image_targets import (
    ImageApply,
    ImageTarget,
    ImageTargetProperties,
    ImageTargets,
    firmware_versions,
)
from src.packs.demo.image_targets import WP2_IMAGE_TARGETS

pytestmark = pytest.mark.unit

SELF = ImageTarget(
    id="corea",
    label="Core A",
    apply=ImageApply.SELF,
    multicast_target=5,
    properties=ImageTargetProperties(
        goal="fwMainSet",
        current="fwMainCur",
        progress="fwMainPct",
        state="fwMainSta",
        error="fwMainErr",
        armed="fwMainArm",
        commit="fwMainCmt",
    ),
)
FED = ImageTarget(
    id="radiob",
    label="Radio B",
    apply=ImageApply.FED,
    multicast_target=6,
    properties=ImageTargetProperties(
        goal="fwCoprocSet", current="fwCoprocCur", progress="fwCoprocPct", state="fwCoprocSta", error="fwCoprocErr"
    ),
)


def _installed(*targets: ImageTarget) -> ImageTargets:
    table = ImageTargets()
    table.install(targets)
    return table


def test_the_order_is_the_packs_and_the_apply_order_puts_fed_chips_first() -> None:
    table = _installed(SELF, FED)
    assert table.ids() == ("corea", "radiob")
    assert [t.id for t in table.sequence()] == ["radiob", "corea"]
    assert table.self_target() == SELF
    assert table.applies_self("corea")
    assert table.applies_fed("radiob")
    assert not table.applies_self("radiob")
    assert not table.applies_self("app")


def test_two_packs_may_list_the_same_target() -> None:
    assert _installed(SELF, FED, SELF).ids() == ("corea", "radiob")


@pytest.mark.parametrize(
    ("targets", "fault"),
    [
        ((SELF, dataclasses.replace(SELF, label="Other")), "listed twice, differently"),
        ((dataclasses.replace(SELF, id="app"),), "not the core's 'app'"),
        ((dataclasses.replace(SELF, id="Core-A"),), "[a-z][a-z0-9]*"),
        ((dataclasses.replace(SELF, label=""),), "has no label"),
        ((SELF, dataclasses.replace(SELF, id="coreb", multicast_target=9)), "more than one self-applied"),
        ((SELF, dataclasses.replace(FED, multicast_target=5)), "share multicast byte 5"),
        ((dataclasses.replace(FED, multicast_target=3),), "the application bundle's"),
        ((dataclasses.replace(SELF, properties=dataclasses.replace(SELF.properties, commit=None)),), "no armed"),
        ((dataclasses.replace(FED, properties=dataclasses.replace(FED.properties, armed="fwMainArm")),), "is fed"),
        ((dataclasses.replace(FED, properties=dataclasses.replace(FED.properties, current="nope")),), "'nope'"),
    ],
)
def test_a_malformed_table_is_refused_and_the_installed_one_kept(targets: tuple[ImageTarget, ...], fault: str) -> None:
    table = _installed(FED)
    with pytest.raises(ValueError, match="image target") as caught:
        table.install(targets)
    assert fault in str(caught.value)
    assert table.ids() == ("radiob",)


def test_the_wp2_table_installs() -> None:
    table = _installed(*WP2_IMAGE_TARGETS)
    assert table.ids() == ("main", "coproc")
    assert [t.id for t in table.sequence()] == ["coproc", "main"]


def test_firmware_versions_reads_each_targets_current_property() -> None:
    # The process's table is the composed product's; its targets read the node set.
    from src.core.firmware.rules.image_targets import IMAGE_TARGETS

    ids = IMAGE_TARGETS.ids()
    data = {t.properties.current: 1.5 for t in IMAGE_TARGETS.all()}
    assert firmware_versions(data) == dict.fromkeys(ids, 1.5)
    assert firmware_versions(None) == dict.fromkeys(ids)
