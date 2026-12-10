# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Query: every radio the gateway has, and the mesh each one runs."""

from __future__ import annotations

from typing import TYPE_CHECKING

from src.core.gateway.exceptions.gateway_exceptions import MeshNotFoundError
from src.core.gateway.use_cases.schemas.mesh_config_schemas import (
    MeshConfig,
    MeshConfigList,
    NodeWisunPhy,
    ProtocolOption,
    TxPowerGuide,
)

if TYPE_CHECKING:
    from src.core.gateway.ports import MeshTuningStorePort, RadioFilesPort, RadioFirmwarePort
    from src.mesh.border_router.radios import RadioProtocol, RadioProtocols


def _option(protocol: RadioProtocol) -> ProtocolOption:
    tx, phy = protocol.tx_power, protocol.node_wisun_phy
    return ProtocolOption(
        id=protocol.id,
        label=protocol.label,
        mesh=protocol.mesh,
        tx_power=TxPowerGuide(least=tx.least, default=tx.default, most=tx.most) if tx is not None else None,
        node_wisun_phy=(
            NodeWisunPhy(
                domain=phy.domain,
                chan_plan_id=phy.chan_plan_id,
                phy_mode_id=phy.phy_mode_id,
                size=phy.size,
            )
            if phy is not None
            else None
        ),
    )


def get_mesh(
    radio: str,
    *,
    files: RadioFilesPort,
    tuning: MeshTuningStorePort,
    protocols: RadioProtocols,
    firmware: RadioFirmwarePort | None = None,
) -> MeshConfig:
    """One radio and its mesh.

    Raises:
        MeshNotFoundError: The gateway has no radio ``radio``.
    """
    if radio not in files.radios():
        raise MeshNotFoundError(radio)
    radio_file = files.read(radio)
    supported = protocols.on(radio)
    return MeshConfig(
        radio=radio,
        protocols=[p.id for p in supported],
        protocol_options=[_option(p) for p in supported],
        protocol=radio_file.protocol,
        configurable=files.configurable,
        wisun=radio_file.wisun,
        thread=radio_file.thread,
        antenna=radio_file.antenna,
        tuning=tuning.get(radio),
        firmware=firmware.record(radio) if firmware is not None and firmware.managed else None,
    )


def list_meshes(
    *,
    files: RadioFilesPort,
    tuning: MeshTuningStorePort,
    protocols: RadioProtocols,
    firmware: RadioFirmwarePort | None = None,
) -> MeshConfigList:
    """Every radio, in radio order, a radio that is off included."""
    return MeshConfigList(
        meshes=[
            get_mesh(radio, files=files, tuning=tuning, protocols=protocols, firmware=firmware)
            for radio in files.radios()
        ]
    )
