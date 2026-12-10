# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Tests of check_secrets.py: the two lists agree, and a planted key fails the scan."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

RELEASE = Path(__file__).resolve().parents[1]
CORE = RELEASE.parents[1]
sys.path.insert(0, str(RELEASE))

import check_secrets  # noqa: E402

# Assembled at run time, so this file does not itself hold anything shaped like a key.
FAKE_AWS_KEY = "AK" + "IA" + "QZ7RT4VB2LXM3PNK"


class Tree(unittest.TestCase):
    """A small core-shaped folder (not a git checkout) with the real config files."""

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        (self.root / "scripts" / "release").mkdir(parents=True)
        for f in ("check_secrets.py", "dev-default-secrets.toml"):
            shutil.copy(RELEASE / f, self.root / "scripts" / "release" / f)
        for f in (".gitleaks.toml", ".gitleaksignore"):
            shutil.copy(CORE / f, self.root / f)
        (self.root / "src").mkdir()
        (self.root / "src" / "app.py").write_text("print('hello')\n")

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def run_check(self, *args: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [sys.executable, "-I", str(self.root / "scripts" / "release" / "check_secrets.py"), "--root", str(self.root), *args],
            capture_output=True, text=True,
        )

    def add_line(self, phrase: str, regex: str | None = None) -> None:
        """Document `phrase` as a dev-default line in both lists (its allowlist regex `regex`)."""
        dd = self.root / "scripts" / "release" / "dev-default-secrets.toml"
        dd.write_text(dd.read_text() + f'\n[[secret]]\npath = "src/notes.md"\nline = "{phrase}"\nreason = "planted"\n')
        toml = self.root / ".gitleaks.toml"
        text, entry = toml.read_text(), f"  '''{regex if regex is not None else phrase}''',\n"
        head = 'description = "documented dev-default lines (scripts/release/dev-default-secrets.toml)"\n'
        if head in text:  # the real config has the allowlist once an entry has a line: add to it
            at = text.index("regexes = [\n", text.index(head)) + len("regexes = [\n")
            toml.write_text(text[:at] + entry + text[at:])
        else:
            toml.write_text(text + f'\n[[allowlists]]\n{head}regexTarget = "line"\nregexes = [\n{entry}]\n')

    def test_the_real_lists_agree(self) -> None:
        self.assertEqual(check_secrets.parity(CORE), [])

    def test_an_entry_in_one_list_only_fails(self) -> None:
        toml = self.root / ".gitleaks.toml"
        toml.write_text(toml.read_text().replace("paths = [\n", "paths = [\n  '''(^|/)src/extra\\.pem$''',\n", 1))
        r = self.run_check("--parity-only")
        self.assertEqual(r.returncode, 1)
        self.assertIn("path 'src/extra.pem' is allowlisted in .gitleaks.toml but not in dev-default-secrets.toml", r.stdout)

        shutil.copy(CORE / ".gitleaks.toml", toml)
        dd = self.root / "scripts" / "release" / "dev-default-secrets.toml"
        dd.write_text(dd.read_text() + '\n[[secret]]\npath = "src/other.key"\nreason = "planted"\n')
        r = self.run_check("--parity-only")
        self.assertEqual(r.returncode, 1)
        self.assertIn("path 'src/other.key' is in dev-default-secrets.toml but not allowlisted", r.stdout)

    def test_a_line_entry_in_one_list_only_fails(self) -> None:
        dd = self.root / "scripts" / "release" / "dev-default-secrets.toml"
        dd.write_text(dd.read_text() + '\n[[secret]]\npath = "src/notes.md"\nline = "the demo token is"\nreason = "planted"\n')
        r = self.run_check("--parity-only")
        self.assertEqual(r.returncode, 1)
        self.assertIn("line 'the demo token is' is in dev-default-secrets.toml but not allowlisted", r.stdout)

    def test_a_line_entry_in_both_lists_passes(self) -> None:
        self.add_line("the demo token is")
        r = self.run_check("--parity-only")
        self.assertEqual(r.returncode, 0, r.stdout)

    def test_an_allowlisted_line_that_is_a_regex_fails(self) -> None:
        self.add_line("the demo token is", regex="the demo .*")
        r = self.run_check("--parity-only")
        self.assertEqual(r.returncode, 1)
        self.assertIn("is not an escaped phrase", r.stdout)

    def test_an_entry_without_a_reason_fails(self) -> None:
        dd = self.root / "scripts" / "release" / "dev-default-secrets.toml"
        dd.write_text(dd.read_text() + '\n[[secret]]\npath = "src/x"\nreason = ""\n')
        with self.assertRaises(ValueError):
            check_secrets.documented_paths(dd)

    @unittest.skipUnless(shutil.which("gitleaks"), "gitleaks is not installed")
    def test_a_planted_key_fails_and_the_clean_tree_passes(self) -> None:
        r = self.run_check()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        (self.root / "src" / "settings.py").write_text(f'AWS_ACCESS_KEY_ID = "{FAKE_AWS_KEY}"\n')
        r = self.run_check()
        self.assertEqual(r.returncode, 1)
        self.assertIn("src/settings.py", r.stdout)
        self.assertNotIn(FAKE_AWS_KEY, r.stdout, "findings must be redacted")

    @unittest.skipUnless(shutil.which("gitleaks"), "gitleaks is not installed")
    def test_a_dev_default_line_lets_through_only_that_line(self) -> None:
        self.add_line("the demo token is")
        doc = self.root / "src" / "notes.md"
        doc.write_text(f'the demo token is `{FAKE_AWS_KEY}`.\n')
        r = self.run_check()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        doc.write_text(doc.read_text() + f'backup_key = "{FAKE_AWS_KEY}"\n')
        r = self.run_check()
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn("src/notes.md", r.stdout)

    @unittest.skipUnless(shutil.which("gitleaks"), "gitleaks is not installed")
    def test_a_commit_range_scans_only_those_commits(self) -> None:
        env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
        env.update(GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@example.org", GIT_COMMITTER_NAME="t",
                   GIT_COMMITTER_EMAIL="t@example.org")
        git = lambda *a: subprocess.run(["git", *a], cwd=self.root, env=env, capture_output=True, text=True, check=True)
        git("init", "-q"); git("add", "-A"); git("commit", "-qm", "clean")
        (self.root / "src" / "settings.py").write_text(f'AWS_ACCESS_KEY_ID = "{FAKE_AWS_KEY}"\n')
        git("add", "-A"); git("commit", "-qm", "planted")
        (self.root / "src" / "later.py").write_text("x = 1\n")
        git("add", "-A"); git("commit", "-qm", "later")
        r = self.run_check("--commits", "HEAD~1..HEAD")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("in the changes of HEAD~1..HEAD", r.stdout)
        r = self.run_check("--commits", "HEAD~2..HEAD")
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn("src/settings.py", r.stdout)
        self.assertNotIn(FAKE_AWS_KEY, r.stdout)


if __name__ == "__main__":
    unittest.main()
