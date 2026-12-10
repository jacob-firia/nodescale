# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Fake of ``nodescale.net``: the node's network, read-only. ``Node.net_down()`` and ``net_up()`` change it."""

#: The node this copy belongs to: the loader sets it once the module has run.
_node = None


def state():
    return _node.net_state


def kind():
    return _node.network


def registered():
    return _node.net_registered


def on_change(callback, /):
    if callback is not None and not callable(callback):
        raise TypeError("the callback must be callable or None")
    _node.net_callback = callback
