# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0
"""The release workflow's plan job: which runs are releases, dry runs or release candidates.

The test takes the plan step's own script out of .github/workflows/release.yml and runs it in
bash against a scratch tree (VERSION, deploy/keys/), with the variables GitHub Actions sets, so
it checks the script the workflow runs rather than a copy of it.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
WORKFLOW = ROOT / ".github/workflows/release.yml"


def plan_script() -> str:
    """The `run: |` block of the step with `id: plan`, dedented."""
    lines = WORKFLOW.read_text().splitlines()
    start = next(i for i, line in enumerate(lines) if line.strip() == "id: plan")
    run = next(i for i in range(start, len(lines)) if lines[i].strip() == "run: |")
    body: list[str] = []
    indent = None
    for line in lines[run + 1:]:
        if line.strip() == "":
            body.append("")
            continue
        width = len(line) - len(line.lstrip())
        if indent is None:
            indent = width
        if width < indent:
            break
        body.append(line[indent:])
    return "\n".join(body) + "\n"


def make_root_key(path: Path) -> None:
    key = subprocess.run(["openssl", "ecparam", "-name", "prime256v1", "-genkey", "-noout"],
                         check=True, capture_output=True).stdout
    pub = subprocess.run(["openssl", "ec", "-pubout"], input=key, check=True,
                         capture_output=True).stdout
    path.write_bytes(pub)


@unittest.skipUnless(shutil.which("bash") and shutil.which("openssl"), "needs bash and openssl")
class ReleasePlan(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.script = plan_script()
        cls.tmp = tempfile.TemporaryDirectory()
        cls.tree = Path(cls.tmp.name) / "tree"
        (cls.tree / "deploy/keys/root").mkdir(parents=True)
        (cls.tree / "VERSION").write_text("0.7.0\n")
        (cls.tree / "deploy/keys/threshold").write_text("2\n")
        for n in (1, 2):
            make_root_key(cls.tree / f"deploy/keys/root/r{n}.pub.pem")

    @classmethod
    def tearDownClass(cls) -> None:
        cls.tmp.cleanup()

    def plan(self, ref_type: str, ref_name: str, event: str = "push", dry_run: str = "") -> tuple[int, dict, str]:
        out = Path(self.tmp.name) / "github_output"
        out.write_text("")
        env = {"PATH": os.environ["PATH"], "EVENT": event, "INPUT_DRY_RUN": dry_run,
               "GITHUB_REF_TYPE": ref_type, "GITHUB_REF_NAME": ref_name, "GITHUB_OUTPUT": str(out)}
        run = subprocess.run(["bash", "-c", self.script], cwd=self.tree, env=env,
                             capture_output=True, text=True)
        outputs = dict(line.split("=", 1) for line in out.read_text().splitlines() if "=" in line)
        return run.returncode, outputs, run.stdout + run.stderr

    def assert_release(self, ref_name: str, prerelease: str) -> None:
        code, outputs, log = self.plan("tag", ref_name)
        self.assertEqual(code, 0, log)
        self.assertEqual(outputs.get("dry_run"), "false", log)
        self.assertEqual(outputs.get("prerelease"), prerelease, log)
        self.assertEqual(outputs.get("version"), "0.7.0", log)

    def test_the_version_tag_is_a_release(self) -> None:
        self.assert_release("v0.7.0", "false")

    def test_a_release_candidate_tag_is_a_prerelease(self) -> None:
        self.assert_release("v0.7.0-rc.1", "true")
        self.assert_release("v0.7.0-rc.12", "true")

    def test_other_tags_are_refused(self) -> None:
        for name in ("v0.7.1", "v0.7.0-rc.0", "v0.7.0-rc1", "v0.7.0-rc.", "v0.7.0-rc.1x",
                     "v0.7.1-rc.1", "v0.7.0-beta.1", "v0x7x0-rc.1", "0.7.0-rc.1", "v0.7.0.1"):
            with self.subTest(name=name):
                code, outputs, log = self.plan("tag", name)
                self.assertNotEqual(code, 0, log)
                self.assertIn("a release runs on the tag v0.7.0 or v0.7.0-rc.<n>", log)
                self.assertNotIn("dry_run", outputs)

    def test_a_branch_push_is_a_dry_run_not_a_candidate(self) -> None:
        code, outputs, log = self.plan("branch", "signing-test/x")
        self.assertEqual(code, 0, log)
        self.assertEqual((outputs.get("dry_run"), outputs.get("prerelease")), ("true", "false"), log)

    def test_a_manual_release_must_run_on_a_release_tag(self) -> None:
        code, _, log = self.plan("branch", "main", event="workflow_dispatch", dry_run="false")
        self.assertNotEqual(code, 0, log)
        code, outputs, log = self.plan("tag", "v0.7.0-rc.2", event="workflow_dispatch", dry_run="false")
        self.assertEqual(code, 0, log)
        self.assertEqual(outputs.get("prerelease"), "true", log)

    def test_a_candidate_needs_the_root_keys_as_a_release_does(self) -> None:
        keys = self.tree / "deploy/keys/root"
        moved = Path(self.tmp.name) / "r2.pub.pem"
        shutil.move(keys / "r2.pub.pem", moved)
        try:
            for name in ("v0.7.0", "v0.7.0-rc.1"):
                with self.subTest(name=name):
                    code, _, log = self.plan("tag", name)
                    self.assertNotEqual(code, 0, log)
                    self.assertIn("holds 1 root key(s)", log)
        finally:
            shutil.move(moved, keys / "r2.pub.pem")


if __name__ == "__main__":
    unittest.main()
