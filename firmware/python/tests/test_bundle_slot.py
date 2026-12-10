# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""The bundle build's slot guard (tools/bundle.py): a bundle whose image, kept
twice (the new one and a same-size predecessor as the rollback copy), plus its
staged self overflows the image slot fails to build and names the limit, so a
field refusal is never how an app's growth is found.

    python3 -m pytest -q firmware/python/tests/test_bundle_slot.py
"""

import json
import os
import re
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
PYTHON = os.path.normpath(os.path.join(HERE, ".."))
FIRMWARE = os.path.normpath(os.path.join(PYTHON, ".."))
sys.path.insert(0, os.path.join(PYTHON, "tools"))

import bundle  # noqa: E402


def layout(name):
    with open(os.path.join(FIRMWARE, "..", "ports", "wp2", "wp2_fg25_app", "flash_layout.h")) as f:
        text = f.read()
    m = re.search(r"#define\s+%s\s+\(([^)]*)\)" % name, text)
    return eval(m.group(1).replace("u", ""))


def test_the_guard_counts_the_slot_of_flash_layout():
    assert bundle.SLOT_PAGE == layout("LAYOUT_PAGE_SIZE")
    assert bundle.SLOT_PAGES * bundle.SLOT_PAGE == layout("LAYOUT_SLOT_SIZE")


def app(tmp_path, code, data=0):
    """An application of `code` bytes of source and `data` bytes of shipped
    data (which is staged but goes in LittleFS, not the image)."""
    d = tmp_path / "apps" / "big"
    d.mkdir(parents=True)
    (d / "app.json").write_text(json.dumps({"name": "big", "version": "1.0.0", "api": 11}))
    (d / "main.py").write_text("import blob\n")
    (d / "blob.py").write_text("B = %r\n" % ("x" * (code - 8)))
    if data:
        (d / "data.dat").write_bytes(b"\xa5" * data)
    return str(tmp_path / "apps")


PAGE = 8192


@pytest.mark.parametrize("code,data", [
    (26 * PAGE - 600, 0),        # 26 image pages, 26 staged: 78 of 80
    (23 * PAGE - 600, 10 * PAGE),  # 23 image pages, 33 staged with its data: 79
])
def test_an_app_that_leaves_room_for_its_predecessor_builds(tmp_path, code, data):
    bundle.build("big", source=True, out_dir=str(tmp_path), apps=app(tmp_path, code, data))


def test_a_board_image_does_not_ride_in_a_bundle(tmp_path):
    """A board's firmware image in a bundle costs LittleFS two copies (the
    running bundle's files and the rollback copy's), so a .bin over 8 KB in an
    application directory fails the build, and says where it goes instead."""
    d = tmp_path / "apps" / "big"
    d.mkdir(parents=True)
    (d / "app.json").write_text(json.dumps({"name": "big", "version": "1.0.0", "api": 11}))
    (d / "main.py").write_text("pass\n")
    (d / "small.bin").write_bytes(b"\0" * 8192)
    bundle.build("big", source=True, out_dir=str(tmp_path), apps=str(tmp_path / "apps"))
    (d / "board.bin").write_bytes(b"\0" * 8193)
    with pytest.raises(SystemExit, match=r"board\.bin is 8193 bytes: .*fetch it"):
        bundle.build("big", source=True, out_dir=str(tmp_path), apps=str(tmp_path / "apps"))
    (d / "board.bin").unlink()
    (d / "BOARD.BIN").write_bytes(b"\0" * 8193)      # whatever its case
    with pytest.raises(SystemExit, match=r"BOARD\.BIN is 8193 bytes"):
        bundle.build("big", source=True, out_dir=str(tmp_path), apps=str(tmp_path / "apps"))


@pytest.mark.parametrize("code,data,limit", [
    (26 * PAGE, 0, r"2 x 27 \+ 27 > 80"),          # one page more of code
    (23 * PAGE, 10 * PAGE, r"2 x 24 \+ 34 > 80"),  # one page more beside its data
])
def test_an_app_that_leaves_no_room_for_its_predecessor_does_not_build(tmp_path, code, data, limit):
    with pytest.raises(SystemExit, match=r"no room to keep a same-size predecessor .*" + limit):
        bundle.build("big", source=True, out_dir=str(tmp_path), apps=app(tmp_path, code, data))


def test_the_command_line_refuses_a_source_bundle_the_scan_still_builds(tmp_path):
    """The guard stays on every bundle meant for a node, --source ones too. A
    large application as .py source takes more of the slot than a node can
    hold beside a same-size predecessor; only the gateway's scan of its log
    formats builds it, unchecked (check_slot=False)."""
    import subprocess
    apps = app(tmp_path, 26 * PAGE)
    tool = os.path.join(PYTHON, "tools", "bundle.py")
    r = subprocess.run([sys.executable, tool, "build", "big", "--source", "--apps", apps, "--out", str(tmp_path)],
                       capture_output=True, text=True)
    assert r.returncode != 0 and "no room to keep a same-size predecessor" in r.stderr, (r.returncode, r.stderr)
    assert not list(tmp_path.glob("*.fpk"))
    out, header, blob = bundle.build("big", source=True, out_dir=str(tmp_path), apps=apps, check_slot=False)
    assert header["app"] == "big" and blob
