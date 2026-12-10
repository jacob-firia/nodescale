# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Tests of check_doc_refs.py on throwaway git repositories."""

from __future__ import annotations

import io
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import check_doc_refs  # noqa: E402
from check_doc_refs import check  # noqa: E402


class CheckDocRefs(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        subprocess.run(["git", "init", "-q"], cwd=self.root, check=True)
        self.add("docs/guide.md", "# Guide\n")
        self.add("firmware/core/ota/fw_slot.h", "// ours\n")
        self.add("gateway/gateway-server/src/mesh/gateway.py", "x = 1\n")

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def add(self, rel: str, text: str) -> None:
        p = self.root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text)
        subprocess.run(["git", "add", rel], cwd=self.root, check=True)

    def failing(self) -> list[tuple[str, str]]:
        return [(rel, ref) for rel, _, ref, _ in check(self.root)]

    def test_paths_that_are_here_pass(self) -> None:
        self.add("firmware/docs/notes.md", "\n".join([
            "See [the guide](../../docs/guide.md) and `docs/guide.md`.",
            "The slot is `firmware/core/ota/fw_slot.h`, or `ota/fw_slot.h` for short.",
            "The sweep is in `src/mesh/gateway.py:120-140` and `guide.md`.",
            "The mesh folder is `gateway/gateway-server/src/mesh/`.",
            "",
        ]))
        self.assertEqual(self.failing(), [])

    def test_a_missing_file_fails_in_prose_and_in_a_link(self) -> None:
        self.add("docs/a.md", "Read `docs/missing.md`, [this](missing.md) and `Other.md`.\n")
        self.assertEqual(sorted(self.failing()), [
            ("docs/a.md", "Other.md"),
            ("docs/a.md", "docs/missing.md"),
            ("docs/a.md", "missing.md"),
        ])

    def test_a_link_may_not_climb_above_the_root(self) -> None:
        self.add("docs/a.md", "[out](../../elsewhere/README.md)\n")
        self.assertEqual(self.failing(), [("docs/a.md", "../../elsewhere/README.md")])

    def test_placeholders_urls_build_output_and_code_blocks_are_not_paths(self) -> None:
        self.add("docs/a.md", "\n".join([
            "`ports/<board>/<Board>Hardware.md`, `shared/features_*.py`, `$DIR/x.py`,",
            "https://example.com/docs/x.md, `/etc/gateway/conf.toml`, `dist/main.js`,",
            "`apps/web/dist/index.html`, `x.c/.h`, `GPIO15/RXD0`, `@iot/ui/theme`.",
            "```bash",
            "python3 tools/made_by_this_block.py",
            "```",
            "",
        ]))
        self.assertEqual(self.failing(), [])

    def test_comments_and_docstrings_are_read_code_is_not(self) -> None:
        self.add("platform/x.py", "\n".join([
            '"""Module doc: see `docs/gone.md`."""',
            "# and firmware/core/gone.c",
            'PATH = "firmware/core/also_gone.c"  # but this string is code',
            "",
        ]))
        self.add("firmware/x.c", "\n".join([
            "/* the slot owner, firmware/core/ota/fw_slot.h,",
            " * and firmware/core/gone.h */",
            'const char *p = "firmware/core/code_not_prose.h"; // gone/too.c',
            "//#include \"commented/out.h\"",
            "",
        ]))
        self.add("deploy/x.sh", "#!/bin/sh\n# runs deploy/gone.sh\necho deploy/code.sh\n")
        self.assertEqual(sorted(self.failing()), [
            ("deploy/x.sh", "deploy/gone.sh"),
            ("firmware/x.c", "firmware/core/gone.h"),
            ("firmware/x.c", "gone/too.c"),
            ("platform/x.py", "docs/gone.md"),
            ("platform/x.py", "firmware/core/gone.c"),
        ])

    def test_a_third_party_path_passes_when_its_project_is_named(self) -> None:
        self.add("platform/ot.py", "\n".join([
            '"""Parses what OpenThread prints.',
            "",
            "The formats are in src/cli/cli.cpp.",
            '"""',
            *["x = 1"] * 7,
            "# no project named in this line or the six before: lib/thing.c",
            "# the SDK's firmware/sdk_file.c is still ours by its first folder",
            "",
        ]))
        self.assertEqual(sorted(self.failing()), [
            ("platform/ot.py", "firmware/sdk_file.c"), ("platform/ot.py", "lib/thing.c"),
        ])

    def test_the_baseline_passes_its_pairs_and_update_rewrites_it(self) -> None:
        self.add("docs/a.md", "`docs/missing.md`\n")
        self.add(check_doc_refs.BASELINE, "# known\n")
        out = io.StringIO()
        with redirect_stdout(out):
            self.assertEqual(check_doc_refs.main(["--root", str(self.root)]), 1)
        self.assertIn("FAIL docs/a.md:1: `docs/missing.md`", out.getvalue())
        with redirect_stdout(io.StringIO()):
            self.assertEqual(check_doc_refs.main(["--root", str(self.root), "--update"]), 0)
        text = (self.root / check_doc_refs.BASELINE).read_text()
        self.assertEqual(text, "# known\ndocs/a.md\tdocs/missing.md\n")
        with redirect_stdout(io.StringIO()):
            self.assertEqual(check_doc_refs.main(["--root", str(self.root)]), 0)


if __name__ == "__main__":
    unittest.main()
