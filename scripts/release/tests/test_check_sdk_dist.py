# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Tests of check_sdk_dist.py's checks of a built sdist and wheel, on small fixture files."""

from __future__ import annotations

import io
import sys
import tarfile
import tempfile
import unittest
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from check_sdk_dist import WHEEL_NEEDS, check_files  # noqa: E402


def make(tmp: Path, sdist_v: str, meta_v: str, init_v: str, drop: str | None = None) -> tuple[Path, Path]:
    sdist = tmp / "nodescale_sdk-x.tar.gz"
    with tarfile.open(sdist, "w:gz") as t:
        data = f"Metadata-Version: 2.4\nName: nodescale-sdk\nVersion: {sdist_v}\n".encode()
        info = tarfile.TarInfo("nodescale_sdk-x/PKG-INFO")
        info.size = len(data)
        t.addfile(info, io.BytesIO(data))
    wheel = tmp / "nodescale_sdk-x-py3-none-any.whl"
    with zipfile.ZipFile(wheel, "w") as z:
        z.writestr("nodescale_sdk-x.dist-info/METADATA", f"Metadata-Version: 2.4\nName: nodescale-sdk\nVersion: {meta_v}\n")
        z.writestr("nodescale_sdk/__init__.py", f'__version__ = "{init_v}"\n')
        for n in WHEEL_NEEDS:
            if n != drop:
                z.writestr(n, "")
    return sdist, wheel


class CheckSdkDist(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_a_matching_build_passes(self) -> None:
        self.assertEqual(check_files(*make(self.tmp, "1.2.0", "1.2.0", "1.2.0"), "1.2.0"), [])

    def test_a_planted_wheel_version_fails(self) -> None:
        problems = check_files(*make(self.tmp, "1.2.0", "1.1.9", "1.2.0"), "1.2.0")
        self.assertEqual(len(problems), 1)
        self.assertIn("METADATA says 1.1.9, and VERSION is 1.2.0", problems[0])

    def test_a_planted_sdist_or_init_version_fails(self) -> None:
        problems = check_files(*make(self.tmp, "1.1.9", "1.2.0", "0.0.1"), "1.2.0")
        self.assertEqual(len(problems), 2)
        self.assertIn("PKG-INFO says 1.1.9", problems[0])
        self.assertIn("__init__.py says 0.0.1", problems[1])

    def test_a_wheel_without_the_bundle_tool_fails(self) -> None:
        problems = check_files(*make(self.tmp, "1.2.0", "1.2.0", "1.2.0", drop="nodescale_sdk/_fw/tools/bundle.py"), "1.2.0")
        self.assertEqual(problems, ["nodescale_sdk-x-py3-none-any.whl: carries no nodescale_sdk/_fw/tools/bundle.py"])


if __name__ == "__main__":
    unittest.main()
