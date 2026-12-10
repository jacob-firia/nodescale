# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Fake of ``nodescale.nv``: the application's own NV records, kept by the node."""

#: The node this copy belongs to: the loader sets it once the module has run.
_node = None

KEYS = 256
MAX_SIZE = 254


def _key(key):
    if not isinstance(key, int):
        raise TypeError("a key is an int")
    if not 0 <= key < KEYS:
        raise ValueError("a key is 0 to 255")
    return key


def get(key):
    return _node.nv.get(_key(key))


def put(key, value):
    _key(key)
    if not isinstance(value, (bytes, bytearray, memoryview)):
        raise TypeError("a value is bytes")
    data = bytes(value)
    if not 1 <= len(data) <= MAX_SIZE:
        raise ValueError("a value is 1 to 254 bytes")
    _node.nv[key] = data


def delete(key):
    _node.nv.pop(_key(key), None)


def keys():
    return sorted(_node.nv)
