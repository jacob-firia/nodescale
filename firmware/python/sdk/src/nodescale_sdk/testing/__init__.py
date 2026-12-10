# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Test a node application on a laptop: ``Node`` runs it on fakes of the core's services.

    from nodescale_sdk.testing import Node

    node = Node("climate").start()      # main.py, until nodescale.sys.ready()
    node.run_for(60)                    # a minute of the application's tasks, virtual time
    node.write("climate", "sample_interval", 5)
    assert node.read("climate", "samples") > 0

The pytest plugin (``nodescale_sdk.testing.plugin``, loaded by ``nodescale app test``) gives a
test the ``node`` fixture for the application it sits in.
"""

from .node import AppCrashed, Node, TrialFailed

__all__ = ["AppCrashed", "Node", "TrialFailed"]
