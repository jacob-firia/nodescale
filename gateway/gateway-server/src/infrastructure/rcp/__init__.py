# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""RCP (Radio Co-Processor) management.

Public surface — both adapters implement RCPManagerPort
(``src/core/gateway/ports.py``):

- ``RCPManager`` (systemd) — bare-metal deployment
- ``RCPManagerContainer`` (Docker socket proxy) — containerized deployment
- ``create_rcp_manager`` — auto-detecting factory used by the composition root
"""

from src.infrastructure.rcp.docker_rcp import RCPManagerContainer as RCPManagerContainer
from src.infrastructure.rcp.factory import create_rcp_manager as create_rcp_manager
from src.infrastructure.rcp.systemd_rcp import RCPManager as RCPManager
