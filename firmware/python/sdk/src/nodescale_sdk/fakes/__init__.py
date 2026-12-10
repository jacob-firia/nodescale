# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Laptop fakes of the node's modules, one file each, named as the node names them.

They are not imported as this package's modules: ``nodescale_sdk.testing.Node`` loads a fresh
copy of each for every node, with ``_node`` (the node) set in it, and gives them to the
application in place of the node's own. Each offers only names the node's API stubs
(``firmware/python/stubs/``) have; a test holds them to it.
"""
