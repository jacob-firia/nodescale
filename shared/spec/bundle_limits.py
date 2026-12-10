# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""What an application bundle (``.fpk``) may hold: the one copy of its limits.

The node's parser (``firmware/core/ota/bundle.h``) sets these limits with fixed buffers. Three
programs check a bundle before the node ever sees it, and each reads its numbers from here:

- the bundle tool (``firmware/python/tools/bundle.py``), as it builds one;
- ``nodescale app check``, before a developer uploads one;
- the gateway (``src/core/firmware/``), when an owner uploads one.

The SDK's in-memory node (``nodescale app test``) holds an application to the same set limit.

The C header keeps its own ``#define`` values, because the node is built from C.
``firmware/python/tests/test_bundle_limits.py`` fails when they and this file disagree, or when
one of the three programs above holds a limit of its own.

This module needs only the standard library. The bundle tool reads it through
``firmware/python/tools/bundle_limits.py``, and the gateway through
``src/mesh/bundle_limits.py``. Both are links to this file.

A name's length here counts characters. The C buffers are one byte longer, for the NUL.
"""

from __future__ import annotations

import re

# ---- the format ---------------------------------------------------------------------------

MAGIC = b"FPK1"
#: The magic and the header's 32-bit length.
PREFIX_LEN = 8
#: The SHA-256 over everything before it. A bundle a gateway signed (``<app>-<version>.sfpk``)
#: follows it with a signature; an unsigned one ends with it.
HASH_LEN = 32
#: The header's ``sig`` for an ECDSA P-256 signature of the hash, ``r`` then ``s``; 0 or no
#: ``sig`` means unsigned.
SIG_P256 = 1
#: That signature's length after the hash.
SIG_LEN = 64
#: The CBOR header's largest size in bytes: 64 paths of 47 characters, and the rest.
HEADER_MAX = 4096
#: How many files one bundle can carry.
MAX_FILES = 64

# ---- names --------------------------------------------------------------------------------

#: A path inside the bundle: at most 47 characters (``BUNDLE_PATH_MAX`` is 48 with the NUL),
#: in segments of SEGMENT, never ``.`` or ``..``, and with no leading or trailing ``/``.
PATH_MAX = 47
SEGMENT = re.compile(r"^[A-Za-z0-9_.-]+$")
#: The application's name (``BUNDLE_APP_MAX`` 24). It contains no ``-``, so in
#: ``<app>-<version>.fpk`` the first ``-`` ends the name.
APP_NAME_MAX = 23
APP_NAME = re.compile(r"^[a-z0-9_]{1,23}$")
#: The version (``BUNDLE_VERSION_MAX`` 16).
VERSION_MAX = 15
VERSION = re.compile(r"^[A-Za-z0-9.+-]{1,15}$")
#: The pack whose feature-set keys the bundle's own sets use (``BUNDLE_PACK_MAX`` 24). When the
#: bundle names no pack, the header has no ``pack`` key, or an empty one.
PACK_MAX = 23
PACK = re.compile(r"^[a-z0-9_]{1,23}$")
#: The core sets the application asks for (``BUNDLE_CORE_MAX``), each a set's name
#: (``BUNDLE_SET_NAME_MAX`` 16).
CORE_MAX = 8
SET_NAME_MAX = 15
SET_NAME = re.compile(r"^[a-z0-9_]{1,15}$")

# ---- files --------------------------------------------------------------------------------

#: Every bundle carries this file; the node starts the application from it.
REQUIRED_FILE = "main.py"
#: The node writes this file itself, so no bundle may carry it.
RESERVED_FILES = ("bundle.json",)

# ---- the trial ----------------------------------------------------------------------------

#: How long, in seconds, a new application runs on trial before the node keeps it. The
#: header's ``trial`` key sets it, and a bundle without the key gets the default.
TRIAL_MIN_S = 5
TRIAL_MAX_S = 600
TRIAL_DEFAULT_S = 60

# ---- what the node holds ------------------------------------------------------------------

#: The image slot, in pages. The node stages a downloaded bundle from the slot's first page and
#: installs the application's image (its code and ``app.json`` as ROMFS, with the
#: ``bundle.json`` it makes) at the top, the image it replaces kept below as the rollback copy.
#: So twice the image and the staged bundle must fit: a bundle that does not is refused.
SLOT_PAGE = 8192
SLOT_PAGES = 80
#: The node's file system, LittleFS: the application's and the rollback copy's other files and
#: ``/data``.
FS_BYTES = 344 * 1024
#: The most the slot can stage: a larger bundle cannot install.
MAX_BUNDLE_BYTES = SLOT_PAGES * SLOT_PAGE
#: The largest ``.bin`` an application may carry. A board's firmware image is uploaded to the
#: gateway's library and fetched on its own, never kept twice in LittleFS.
BIN_MAX = 8 * 1024
#: The feature sets a node registers for one application.
MAX_LEARNED_SETS = 8
#: One set's SCHEMA blob: 64 properties with 15-character names come to about 2 KB.
MAX_SCHEMA_BYTES = 4096


def path_ok(path: str) -> bool:
    """The node's ``bundle_path_ok``: a path it will write a file at."""
    return (
        0 < len(path) <= PATH_MAX
        and not path.startswith("/")
        and all(SEGMENT.match(seg) and seg not in (".", "..") for seg in path.split("/"))
    )


def trial_ok(seconds: int) -> bool:
    return TRIAL_MIN_S <= seconds <= TRIAL_MAX_S
