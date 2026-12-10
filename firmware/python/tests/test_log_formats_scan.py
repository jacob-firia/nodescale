# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""The log-format scan reads the core's own sources and nothing under a project's SDK folder.

    uv run --no-project --with pytest==8.4.2 python -m pytest -q firmware/python/tests/test_log_formats_scan.py

Each project compiles against its own `simplicity_sdk_<version>/` folder, often a tree of links
into the shared SDK. In a clone of this repository with no SDK installed those links point at
nothing, and `log_formats.py --check` (in make test) must still run: the scan skips every SDK
folder by name, versioned or not, so it never opens a file through one.
"""

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.normpath(os.path.join(HERE, "..", "..", "tools")))

import log_formats  # noqa: E402


def _write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)


def test_sdk_folders_are_skipped_even_when_their_links_dangle(tmp_path):
    root = tmp_path / "firmware"
    _write(str(root / "core" / "radio.c"), 'void f(void) { core_log(LOG_INFO, "joined %u", 1); }\n')
    sdk = root / "devtest" / "dk_app" / "simplicity_sdk_2026.6.1"
    _write(str(sdk / "inc" / "real.h"), 'core_log(LOG_INFO, "from the sdk %u", 2);\n')
    os.makedirs(sdk / "wisun" / "plugin")
    os.symlink(str(tmp_path / "no-sdk-here" / "event.h"), str(sdk / "wisun" / "plugin" / "event.h"))
    _write(str(root / "gecko_sdk_4.4.0" / "x.h"), 'core_log(LOG_INFO, "from gecko %u", 3);\n')

    found = log_formats.scan(str(root))

    assert set(found) == {"joined %u"}
    assert found["joined %u"] == os.path.join("core", "radio.c") + ":1"
