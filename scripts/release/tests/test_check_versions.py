# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Tests of check_versions.py on small fixture trees."""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from check_versions import check  # noqa: E402

RELEASE = """
[python]
publish = ["gw", "sdk"]
never = ["shared"]
vendored = ["vendor/tool"]
version_files = ["sdk/src/pkg/__init__.py"]
[npm]
all_private = true
"""
TOWNCRIER = """
[tool.towncrier]
directory = "changelog.d"
[[tool.towncrier.type]]
directory = "added"
name = "Added"
[[tool.towncrier.type]]
directory = "fixed"
name = "Fixed"
"""


def pyproject(version: str) -> str:
    return f'[project]\nname = "x"\nversion = "{version}"\n'


class CheckVersions(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        files = {
            "VERSION": "0.6.2\n",
            "release.toml": RELEASE,
            "towncrier.toml": TOWNCRIER,
            "gw/pyproject.toml": pyproject("0.6.2"),
            "sdk/pyproject.toml": pyproject("0.6.2"),
            "sdk/src/pkg/__init__.py": '"""pkg."""\n\n__version__ = "0.6.2"\n',
            "shared/pyproject.toml": pyproject("0.1.0"),
            "vendor/tool/pyproject.toml": pyproject("1.4.0"),
            "web/package.json": json.dumps({"name": "@x/web", "version": "0.0.0", "private": True}),
            "web/node_modules/dep/package.json": json.dumps({"name": "dep"}),
            "changelog.d/README.md": "fragments\n",
            "changelog.d/+sdk-deploy.added.md": "Deploy.\n",
            "changelog.d/12.fixed.md": "Fix.\n",
        }
        for rel, text in files.items():
            p = self.root / rel
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(text)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def write(self, rel: str, text: str) -> None:
        p = self.root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text)

    def test_a_matching_tree_passes(self) -> None:
        self.assertEqual(check(self.root), [])

    def test_sdk_pyproject_mismatch_names_the_file_and_both_versions(self) -> None:
        self.write("sdk/pyproject.toml", pyproject("0.1.0"))
        self.assertEqual(check(self.root), ["sdk/pyproject.toml has version 0.1.0, and VERSION is 0.6.2"])

    def test_sdk_init_mismatch_fails(self) -> None:
        self.write("sdk/src/pkg/__init__.py", '__version__ = "0.6.1"\n')
        self.assertEqual(check(self.root), ["sdk/src/pkg/__init__.py has __version__ 0.6.1, and VERSION is 0.6.2"])

    def test_gateway_mismatch_fails(self) -> None:
        self.write("gw/pyproject.toml", pyproject("0.7.0"))
        self.assertEqual(check(self.root), ["gw/pyproject.toml has version 0.7.0, and VERSION is 0.6.2"])

    def test_an_unlisted_pyproject_fails(self) -> None:
        self.write("tools/new/pyproject.toml", pyproject("0.6.2"))
        self.assertEqual(
            check(self.root),
            ["tools/new/pyproject.toml is not listed in release.toml; add it to publish, never or vendored"],
        )

    def test_a_listed_project_without_pyproject_fails(self) -> None:
        (self.root / "shared/pyproject.toml").unlink()
        self.assertEqual(
            check(self.root), ["release.toml lists shared under never, and shared/pyproject.toml does not exist"]
        )

    def test_an_npm_package_without_private_fails(self) -> None:
        self.write("web/package.json", json.dumps({"name": "@x/web"}))
        self.assertEqual(check(self.root), ['web/package.json does not set "private": true'])

    def test_a_fragment_with_an_unknown_type_fails(self) -> None:
        self.write("changelog.d/+thing.feature.md", "x\n")
        problems = check(self.root)
        self.assertEqual(len(problems), 1)
        self.assertIn("changelog.d/+thing.feature.md is not a fragment", problems[0])
        self.assertIn("added, fixed", problems[0])

    def test_unpublished_and_vendored_versions_are_free(self) -> None:
        self.write("shared/pyproject.toml", pyproject("9.9.9"))
        self.write("vendor/tool/pyproject.toml", pyproject("2.0.0"))
        self.assertEqual(check(self.root), [])


if __name__ == "__main__":
    unittest.main()
