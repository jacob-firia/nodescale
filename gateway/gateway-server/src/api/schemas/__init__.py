# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Request-only Pydantic schemas for API input validation.

Response schemas live in src/api/schemas/<context>/.
Only models used exclusively as router body parameters live at this level.
"""

from .auth_requests import LoginRequest
from .cmd_requests import SendCommandRequest
from .commissioning_requests import BulkInstallParamsRequest
from .dev_requests import (
    MockNetFleetCommandRequest,
    MockNetNodeCommandRequest,
    MockNetToggleRequest,
)
from .firmware_requests import CreateRolloutRequest
from .node_requests import (
    CommissionNodeRequest,
    IdentifyRequest,
    NodeAcknowledgeAllRequest,
    NodeAcknowledgeRequest,
    NodeCommissionedRequest,
    NodeDetachedRequest,
    NodePropertiesUpdateRequest,
    NodeRenameRequest,
    RebootRequest,
)

__all__ = [
    "BulkInstallParamsRequest",
    "CommissionNodeRequest",
    "CreateRolloutRequest",
    "IdentifyRequest",
    "LoginRequest",
    "MockNetFleetCommandRequest",
    "MockNetNodeCommandRequest",
    "MockNetToggleRequest",
    "NodeAcknowledgeAllRequest",
    "NodeAcknowledgeRequest",
    "NodeCommissionedRequest",
    "NodeDetachedRequest",
    "NodePropertiesUpdateRequest",
    "NodeRenameRequest",
    "RebootRequest",
    "SendCommandRequest",
]
