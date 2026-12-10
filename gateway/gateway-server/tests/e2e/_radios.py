# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""A harness gateway whose radios are configured by files, as a two-radio gateway's are.

The harness runs one mock mesh, built as a gateway without radio files builds
it; the ``xg2_radios`` fixture (in this directory's conftest) gives it radio
files to write instead, in a temporary directory, and stands in for the radio
services, which a test has none of. Request the fixture before ``harness``, so
it is in place when the app boots. This module holds the types it returns.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from pathlib import Path


@dataclass
class FakeRadioServices:
    """What a mesh change restarted."""

    restarted: list[str] = field(default_factory=list)
    gateway_restarts: int = 0

    async def restart(self, protocol: str) -> None:
        self.restarted.append(protocol)

    def restart_gateway(self) -> None:
        self.gateway_restarts += 1


@dataclass
class Xg2Radios:
    radio_dir: Path
    services: FakeRadioServices
