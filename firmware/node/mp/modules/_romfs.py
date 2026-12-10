# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

# The layout of a ROMFS image (MicroPython's extmod/vfs_rom.c), for _install.py
# to write a bundle's image into the image slot (TheoryOfOps.md 6.3).
#
# The image is laid out without holding the files: plan() takes each file's
# path, its length and a token for its bytes (whatever the caller reads them
# by: an offset in the slot, or the bytes themselves), and returns the image
# as a list of pieces, each either bytes of the image's own structure or a
# (token, length) for a file's bytes. The result is byte for byte what
# MicroPython's own builder (tools/mpremote/mpremote/romfs.py) makes of the
# same tree: entries in name order, each file's bytes as one verbatim record.
#
# Plain Python: the host tests run it under CPython.

_HEADER = b"\xd2\xcd\x31"   # the file system record's kind, 0x14a6b1


def in_image(path):
    """Whether a bundle's file goes in the application's image: code, app.json
    and bundle.json. Any other file (shipped data, another chip's firmware image) goes in
    LittleFS, in /apps/app.files/, and the safe hold (hold/) in /apps/hold/."""
    return not path.startswith("hold/") and (path.endswith(".py") or path.endswith(".mpy")
                                             or path in ("app.json", "bundle.json"))
_DATA = 2                    # verbatim data
_DIR = 4
_FILE = 5


def _uint(n):
    # Least significant group first, then reversed: MicroPython's bytearray
    # has no insert(), so the image's sizes of 128 and up failed on the node.
    out = [n & 0x7F]
    n >>= 7
    while n:
        out.append(0x80 | (n & 0x7F))
        n >>= 7
    out.reverse()
    return bytes(out)


def _record(kind, n):
    return _uint(kind) + _uint(n)


def _named(kind, name, pieces, n):
    # A directory or file record: the name, then its records.
    name = name.encode()
    head = _uint(len(name)) + name
    n += len(head)
    return [_record(kind, n), head] + pieces, len(_record(kind, n)) + n


def _entries(tree):
    pieces = []
    total = 0
    for name in sorted(tree):
        node = tree[name]
        if isinstance(node, dict):
            sub, n = _entries(node)
            p, n = _named(_DIR, name, sub, n)
        else:
            token, length = node
            data = _record(_DATA, length)
            p, n = _named(_FILE, name, [data, (token, length)], len(data) + length)
        pieces += p
        total += n
    return pieces, total


def plan(files):
    """The image of @p files, [(path, length, token)] with "/" between
    directories: (its size, its pieces)."""
    tree = {}
    for path, length, token in files:
        parts = path.split("/")
        at = tree
        for d in parts[:-1]:
            at = at.setdefault(d, {})
            if not isinstance(at, dict):
                raise ValueError(path + ": a file is in the way")
        if parts[-1] in at:
            raise ValueError(path + " is there twice")
        at[parts[-1]] = (token, length)
    pieces, n = _entries(tree)
    size = _uint(n)
    if (len(_HEADER) + len(size) + n) % 2:
        size = b"\x80" + size   # the image is a whole number of half-words
    return len(_HEADER) + len(size) + n, [_HEADER + size] + pieces
