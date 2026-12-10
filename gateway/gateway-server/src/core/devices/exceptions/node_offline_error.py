# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Node offline error."""

from .node_error import NodeError


class NodeOfflineError(NodeError):
    """Operation requires an online node but it is offline."""

    def __init__(self, node_id: str):
        self.node_id = node_id
        super().__init__(f"Node is offline: {node_id}")
