# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Node not found exception."""

from .node_error import NodeError


class NodeNotFoundError(NodeError):
    """Node not found in database or registry."""

    def __init__(self, node_id: str):
        self.node_id = node_id
        super().__init__(f"Node not found: {node_id}")
