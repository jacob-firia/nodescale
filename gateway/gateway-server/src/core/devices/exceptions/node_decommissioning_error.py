# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Node decommissioning error."""

from .node_error import NodeError


class NodeDecommissioningError(NodeError):
    """Error during node decommissioning."""

    def __init__(self, message: str):
        super().__init__(f"Decommissioning error: {message}")
