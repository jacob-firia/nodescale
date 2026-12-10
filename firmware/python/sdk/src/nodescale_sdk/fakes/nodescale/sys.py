# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Fake of ``nodescale.sys``: the application's lifecycle, clock and identity, on the node's state."""

#: The node this copy belongs to: the loader sets it once the module has run.
_node = None

CRITICAL = 0
ERROR = 1
WARNING = 2
INFO = 3
DEBUG = 4


def ready():
    if _node.ready_at is None:
        _node.ready_at = _node.clock


def uptime_ms():
    return int(_node.clock * 1000)


def utc():
    return _node.utc_ms()


def reset_cause():
    return _node.reset_cause


def versions():
    return dict(_node.versions)


def unique_id():
    return bytes(_node.unique_id)


def restart_app():
    _node.exit()


def log(level, fmt, *args):
    if level not in (CRITICAL, ERROR, WARNING, INFO, DEBUG):
        raise ValueError("unknown log level %r" % (level,))
    text = fmt % args if args else fmt
    _node.log(level, "py: " + text)
