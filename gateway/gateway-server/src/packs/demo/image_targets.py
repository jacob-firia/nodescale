# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""The reference board's firmware image targets: what the sensor's board takes over the mesh.

The main SoC (``main``) runs the node core: it downloads its image, holds it
armed and installs it on the commit. The coprocessor (``coproc``), which serves
Thread and BLE, is staged and fed by the main SoC. The ids,
multicast bytes and properties are on the wire and in the data model, and match
the board's firmware table (``ports/wp2/wp2_fg25_app/fw_targets.c``).
"""

from __future__ import annotations

from src.core.firmware.rules.image_targets import ImageApply, ImageTarget, ImageTargetProperties

# The images the in-memory firmware library holds for the board
# (``DEV_USE_MOCK_FIRMWARE``): (processor, version, size in bytes).
WP2_MOCK_FIRMWARE = (
    ("main", "1.0", 65536),
    ("main", "1.1", 66000),
    ("main", "2.0", 72000),
    ("coproc", "1.0", 65536),
    ("coproc", "1.5", 68000),
)

WP2_IMAGE_TARGETS = (
    ImageTarget(
        id="main",
        label="Main SoC",
        tag="Main",
        description="The main SoC's core.",
        apply=ImageApply.SELF,
        multicast_target=1,
        properties=ImageTargetProperties(
            goal="fwMainSet",
            current="fwMainCur",
            progress="fwMainPct",
            state="fwMainSta",
            error="fwMainErr",
            armed="fwMainArm",
            commit="fwMainCmt",
        ),
    ),
    ImageTarget(
        id="coproc",
        label="Coprocessor",
        tag="Coproc",
        description="The radio coprocessor.",
        apply=ImageApply.FED,
        multicast_target=2,
        properties=ImageTargetProperties(
            goal="fwCoprocSet",
            current="fwCoprocCur",
            progress="fwCoprocPct",
            state="fwCoprocSta",
            error="fwCoprocErr",
        ),
    ),
)
