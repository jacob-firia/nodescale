# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Node commissioning error."""

from .node_error import NodeError


class NodeCommissioningError(NodeError):
    """Error during node commissioning."""

    def __init__(self, message: str):
        super().__init__(f"Commissioning error: {message}")
